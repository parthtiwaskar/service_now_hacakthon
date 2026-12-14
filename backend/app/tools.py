"""Allowlisted actions and the policy gate.

The model may *propose* a tool call. This module decides whether it runs, and injects
identity, recipients, references, statuses and idempotency keys itself.
"""
from __future__ import annotations

import hashlib
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from pydantic import ValidationError

from . import domain, knowledge

log = logging.getLogger("triage.tools")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    categories: tuple[str, ...]
    args_model: type[domain.StrictModel]


TOOLS = {
    t.name: t
    for t in [
        Tool("create_it_request", "Submit a demo IT Helpdesk request after troubleshooting failed.", ("it_wifi",), domain.ITRequestArgs),
        Tool("record_troubleshooting_outcome", "Record that troubleshooting fixed the problem.", ("it_wifi",), domain.NoArgs),
        Tool("create_facilities_request", "Submit a demo hostel maintenance request.", ("hostel",), domain.FacilitiesArgs),
        Tool("submit_medical_leave", "Submit the validated demo medical leave application.", ("medical_leave",), domain.NoArgs),
        Tool("email_information", "Email the cited information to the student.", tuple(domain.CATEGORY_LABELS), domain.EmailInfoArgs),
        Tool("send_email", "Send the email the student checked to a campus office.", tuple(domain.CATEGORY_LABELS), domain.EmailDraft),
    ]
}


# which workflow carries each kind of message; anything else is a note to the student
WORKFLOW_BY_TEMPLATE = {"new_request": "request_action", "written": "request_action", "status": "status_followup"}
FOOTER = "\n\n--\nSynthetic demo message from the fictional Aurelia Institute of Technology. No real office received this."


class ToolRejected(Exception):
    pass


def allowed_tools(state: dict) -> list[str]:
    """Preconditions per category. Evaluated from server state only."""
    category = state.get("category")
    flags = state.get("flags", {})
    slots = state.get("slots", {})
    complete = all(slots.get(s) is not None for s in domain.REQUIRED_SLOTS.get(category, []))
    verified = bool(state.get("answer"))
    if state.get("intent") == "email":  # only the student's Send button leads here
        return ["send_email"] if category in domain.CATEGORY_LABELS and flags.get("email_confirmed") else []
    if state.get("intent") == "information":  # a question can only ever lead to an optional email
        return ["email_information"] if verified and flags.get("email_requested") else []
    if category == "it_wifi" and flags.get("troubleshooting_shown") and complete:
        if flags.get("fixed") is False:
            return ["create_it_request"]
        if flags.get("fixed") is True:
            return ["record_troubleshooting_outcome"]
    if category == "hostel" and complete and verified:
        return ["create_facilities_request"]
    if category == "medical_leave" and verified and flags.get("form_valid"):
        return ["submit_medical_leave"]
    if category == "exams" and verified:
        return ["email_information"]
    if category == "fees" and verified and flags.get("email_requested"):
        return ["email_information"]
    return []


def validate_call(state: dict, name: str, args: dict) -> domain.StrictModel:
    if name not in allowed_tools(state):
        raise ToolRejected(f"{name} is not allowed now")
    try:
        parsed = TOOLS[name].args_model.model_validate(args)
    except ValidationError as exc:
        raise ToolRejected(f"invalid arguments for {name}: {exc.error_count()} error(s)") from exc
    if name in ("create_it_request", "create_facilities_request"):
        # Arguments must match what the student actually provided.
        for key, value in parsed.model_dump().items():
            if key != "description" and str(state["slots"].get(key)) != str(value):
                raise ToolRejected(f"{key} does not match the collected details")
    if name == "email_information":
        known = {c["id"] for c in state.get("citations", [])}
        if not set(parsed.citation_ids) <= known:
            raise ToolRejected("unknown citation id")
    return parsed


def _key(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


class ToolRunner:
    def __init__(self, store, automation, settings):
        self.store = store
        self.automation = automation
        self.settings = settings
        # One worker keeps emails in order and never has two sends running at once.
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="email")

    def execute(self, state: dict, name: str, args: dict) -> dict:
        parsed = validate_call(state, name, args)
        category = state["category"]
        if name == "record_troubleshooting_outcome":
            return {"outcome": "troubleshooting_completed", "reference": None, "status": None, "delivery": None}

        student = knowledge.students()[state["student_id"]]
        department = knowledge.departments_by_category()[category]
        kind = "information" if name in ("email_information", "send_email") else domain.KIND_BY_CATEGORY[category]
        if name == "send_email":
            details = {"email_to": department["name"], "subject": parsed.subject}
        elif name == "submit_medical_leave":
            details = dict(state["leave"])
        elif name == "create_facilities_request":
            details = parsed.model_dump() | {"description": state["slots"]["description"]}
        elif name == "email_information":
            details = {"topic": parsed.topic, "citation_ids": parsed.citation_ids}
        else:
            details = parsed.model_dump()

        status = domain.STATUS_FLOW[kind][0]
        written = [parsed.body] if name == "send_email" else []
        request, _ = self.store.create_request(
            idempotency_key=_key(state["conversation_id"], state.get("issue_seq", 1), name, details, *written),
            reference_prefix="MAIL" if written else "INFO" if kind == "information" else domain.REFERENCE_PREFIX[category],
            year=self.settings.today().year,
            student_id=student["id"],
            conversation_id=state["conversation_id"],
            kind=kind,
            category=category,
            department_id=department["id"],
            status=status,
            details=details,
        )

        if name == "send_email":
            subject = f"[DEMO] {parsed.subject.removeprefix('[DEMO]').strip()}"
            self._store_message(request, "department", "written", student, subject, parsed.body + FOOTER)
        elif kind == "information":
            self._queue(request, "student", "information", student, state)
        else:
            self._queue(request, "department", "new_request", student, state)
            self._queue(request, "student", "receipt", student, state)
        delivery = self.dispatch(request)
        status = self.store.get_request(request["reference"], student["id"])["status"]
        outcome = "email_dispatched" if name == "send_email" else domain.OUTCOME_BY_KIND[kind]
        return {"outcome": outcome, "reference": request["reference"], "status": status, "delivery": delivery}

    # ---- email

    def _recipient(self, address: str) -> str:
        if self.settings.email_recipient_override:
            return self.settings.email_recipient_override
        allowed = {d.strip().lower() for d in self.settings.allowed_email_domains.split(",") if d.strip()}
        if address.rsplit("@", 1)[-1].lower() not in allowed:
            raise ToolRejected("recipient domain is not allowed")
        return address

    def _queue(self, request: dict, role: str, template: str, student: dict, state: dict | None, status: str = "") -> None:
        subject, body = render_email(request, template, student, state, status or request["status"], self.settings)
        self._store_message(request, role, template, student, subject, body, status)

    def _store_message(self, request: dict, role: str, template: str, student: dict, subject: str, body: str, status: str = "") -> None:
        key = _key(request["id"], role, template, status)
        department = knowledge.departments_by_category()[request["category"]]
        payload = {
            "event": {"new_request": "request.submitted", "status": "status.changed"}.get(template, "student.notification"),
            "idempotency_key": key,
            "reference": request["reference"],
            "category": request["category"],
            "recipient_role": role,
            # Department addresses are mapped inside n8n; only student or override addresses are sent.
            "recipient": self._recipient(student["email"]) if role == "student" else None,
            "override_recipient": self.settings.email_recipient_override or None,
            "department_name": department["name"],
            "subject": subject,
            "body": body,
            "simulated": True,
        }
        self.store.ensure_message(idempotency_key=key, request_id=request["id"], recipient_role=role, template=template, payload=payload)

    def dispatch(self, request: dict) -> str:
        """Send every unsent message for a request and return the combined delivery status.

        Messages are claimed here, so a second call cannot send them again. A slow provider is
        called from the worker and the status stays "sending" until it has finished.
        """
        claimed = [m for m in self.store.messages(request["id"]) if self.store.claim_message(m["id"])]
        if claimed and self.automation.background:
            self._worker.submit(self._deliver, request, claimed)
        else:
            self._deliver(request, claimed)
        return self.delivery(request)

    def _deliver(self, request: dict, messages: list[dict]) -> None:
        try:
            for message in messages:
                workflow = WORKFLOW_BY_TEMPLATE.get(message["template"], "student_notification")
                try:
                    result = self.automation.send(workflow, message["payload"])
                    self.store.finish_message(message["id"], result.status, result.execution_id)
                except Exception as exc:  # one failure must not leave the others stuck in "sending"
                    log.warning("email reference=%s workflow=%s error=%s", request["reference"], workflow, type(exc).__name__)
                    self.store.finish_message(message["id"], "failed", "")
            if request["kind"] == "information" and self.delivery(request) == "sent":
                self.store.set_status(request["id"], "prepared", "information_sent", "system")
        except Exception:  # nobody reads the worker's result, so say what went wrong here
            log.exception("email reference=%s could not be recorded", request["reference"])

    def delivery(self, request: dict) -> str:
        return combined_delivery(self.store.messages(request["id"]))

    def drain(self, timeout: float = 30) -> None:
        """Wait until every queued email has been attempted."""
        self._worker.submit(lambda: None).result(timeout)

    def notify_status(self, request: dict, status: str) -> str:
        student = knowledge.students()[request["student_id"]]
        self._queue(request, "student", "status", student, None, status)
        return self.dispatch(request)


def combined_delivery(messages: list[dict]) -> str:
    statuses = {m["delivery_status"] for m in messages}
    for status in ("sending", "failed", "pending", "captured", "sent"):
        if status in statuses:
            return status
    return "pending"


def render_email(request: dict, template: str, student: dict, state: dict | None, status: str, settings) -> tuple[str, str]:
    category = domain.CATEGORY_LABELS[request["category"]]
    reference = request["reference"]
    details = "\n".join(
        f"{domain.SLOT_LABELS.get(k, k)}: {', '.join(v) if isinstance(v, list) else domain.display_value(k, v)}"
        for k, v in request["details"].items()
        if k not in ("citation_ids", "topic") or request["kind"] != "information"
    )
    if template == "new_request":
        subject = f"[DEMO] New {domain.REQUEST_NOUNS[request['category']]} request {reference}"
        body = f"Student: {student['name']} ({student['id']})\n{details}"
    elif template == "receipt":
        subject = f"[DEMO] Received: {reference}"
        body = (f"Hello {student['name']},\nYour demo {domain.REQUEST_NOUNS[request['category']]} request was submitted.\nReference: {reference}\n"
                f"Status: {domain.STATUS_LABELS[status]}\n\nSubmitting does not mean the matter is resolved or decided.")
    elif template == "status":
        subject = f"[DEMO] Update on {reference}: {domain.STATUS_LABELS[status]}"
        body = f"Hello {student['name']},\nA simulated status change was recorded.\nReference: {reference}\nStatus: {domain.STATUS_LABELS[status]}"
    else:
        lines = []
        for block in (state or {}).get("answer_blocks", []):  # saved, so a later "email this" still has the text
            if block["kind"] == "text":
                lines.append(block["text"])
            elif block["kind"] == "steps":
                lines += [f"{i}. {item['text']}" for i, item in enumerate(block["items"], 1)]
            elif block["kind"] == "table":
                lines += [" | ".join(block["columns"])] + [" | ".join(row) for row in block["rows"]]
        sources = [
            f"- {c['title']} (v{c['version']}), section {c['section']}: "
            f"{settings.frontend_base_url}/policies/{c['doc_id']}/{c['version']}#section-{c['section']}"
            for c in (state or {}).get("citations", [])
        ]
        subject = f"[DEMO] {category} information {reference}"
        body = f"Hello {student['name']},\n\n" + "\n".join(lines) + "\n\nSources:\n" + "\n".join(sources)
    return subject, body + FOOTER
