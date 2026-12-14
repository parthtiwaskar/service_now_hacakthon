"""FastAPI routes. The student is always taken from the signed session token."""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import time

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from . import domain, knowledge, safety
from .adapters.automation import WEBHOOKS
from .adapters.llm import LLMError
from .agent import present
from .agent.graph import markdown_table
from .config import Settings, get_settings
from .limits import TurnLimiter
from .services import Services
from .tools import WORKFLOW_BY_TEMPLATE, combined_delivery

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("triage.api")
SESSION_SECONDS = 12 * 3600


def sign_token(secret: str, student_id: str, expires: int) -> str:
    payload = f"{student_id}|{expires}"
    mac = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}|{mac}".encode()).decode()


def read_token(secret: str, token: str) -> str | None:
    try:
        student_id, expires, mac = base64.urlsafe_b64decode(token.encode()).decode().split("|")
        expected = sign_token(secret, student_id, int(expires))
    except (ValueError, UnicodeDecodeError):
        return None
    if not hmac.compare_digest(expected, token) or int(expires) < time.time():
        return None
    return student_id if student_id in knowledge.students() else None


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    settings = settings or get_settings()
    services = services or Services(settings)
    app = FastAPI(title="Student Support Demo API", version="0.1.0")
    app.state.services = services
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    store = services.store
    store.release_unfinished_messages()
    limiter = TurnLimiter(settings.rate_limit_per_minute, settings.rate_limit_per_day)

    def student(authorization: str = Header(default="")) -> dict:
        student_id = read_token(settings.session_secret, authorization.removeprefix("Bearer ").strip())
        if not student_id:
            raise HTTPException(401, "Choose a demo student to continue.")
        return knowledge.students()[student_id]

    def status_label(row: dict, status: str) -> str:
        if "email_to" in row["details"]:  # an email the student asked for, not "information"
            return {"prepared": "Email written", "information_sent": "Email sent"}[status]
        return domain.STATUS_LABELS[status]

    def profile(s: dict) -> dict:
        return {k: s[k] for k in ("id", "name", "email", "programme", "semester", "hostel", "room")}

    def request_view(row: dict) -> dict:
        messages = store.messages(row["id"])
        delivery = combined_delivery(messages) if messages else "none"
        return {
            "reference": row["reference"],
            "category": domain.CATEGORY_LABELS[row["category"]],
            "kind": row["kind"],
            "status": row["status"],
            "status_label": status_label(row, row["status"]),
            "delivery": delivery,
            "delivery_label": domain.DELIVERY_LABELS[delivery],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "simulated": True,
        }

    def owned(reference: str, s: dict) -> dict:
        row = store.get_request(reference, s["id"])
        if not row:
            raise HTTPException(404, "Request not found.")
        return row

    @app.get("/health")
    def health():
        return {"status": "ok", "mode": settings.app_mode, "providers": services.providers}

    @app.get("/api/personas")
    def personas():
        return [profile(s) for s in knowledge.students().values()]

    @app.post("/api/session")
    def session(body: dict):
        student_id = str(body.get("persona_id", ""))
        if student_id not in knowledge.students():
            raise HTTPException(404, "Unknown demo student.")
        token = sign_token(settings.session_secret, student_id, int(time.time()) + SESSION_SECONDS)
        return {"token": token, "student": profile(knowledge.students()[student_id])}

    @app.post("/api/conversations")
    def conversations(s: dict = Depends(student)):
        return {"conversation_id": store.create_conversation(s["id"])}

    @app.post("/api/conversations/{conversation_id}/turns")
    def turns(conversation_id: str, turn: domain.TurnRequest, request: Request, s: dict = Depends(student)):
        conversation = store.get_conversation(conversation_id)
        if not conversation or conversation["student_id"] != s["id"]:
            raise HTTPException(404, "Conversation not found.")
        if turn.type == "message" and not turn.text.strip():
            raise HTTPException(422, "Type a message first.")
        if turn.type == "fix_feedback" and turn.fixed is None:
            raise HTTPException(422, "Say whether the problem is fixed.")
        if turn.type == "send_email" and not turn.email:
            raise HTTPException(422, "The email is missing.")
        if turn.type == "leave_form":
            if not turn.form:
                raise HTTPException(422, "The application form is missing.")
            errors = turn.form.errors(s, settings.today())
            if errors:
                raise HTTPException(422, {"fields": errors})
        # An urgent message is answered by a fixed rule with no model call, so it is never held back.
        urgent = turn.type == "message" and safety.is_urgent(turn.text)
        refused = None if urgent else limiter.take(request.client.host if request.client else "unknown")
        if refused:
            seconds, message = refused
            raise HTTPException(429, message, headers={"Retry-After": str(seconds)})
        try:
            return services.run_turn(conversation, turn)
        except LLMError as exc:
            log.warning("llm unavailable: %s", exc)
            raise HTTPException(503, "The assistant is busy. Nothing was submitted. Please try again.") from exc
        except Exception as exc:
            log.exception("turn failed type=%s", type(exc).__name__)
            raise HTTPException(500, "Something went wrong. Check My requests before trying again.") from exc

    @app.get("/api/requests")
    def requests(s: dict = Depends(student)):
        return [request_view(r) for r in store.list_requests(s["id"])]

    @app.get("/api/requests/{reference}")
    def request_detail(reference: str, s: dict = Depends(student)):
        row = owned(reference, s)
        following = domain.next_status(row["kind"], row["status"])
        details = [
            {"label": domain.SLOT_LABELS.get(k, k.replace("_", " ").title()),
             "value": ", ".join(v) if isinstance(v, list) else domain.display_value(k, v)}
            for k, v in row["details"].items() if k != "citation_ids"
        ]
        timeline = [
            {"status": e["status"], "label": status_label(row, e["status"]), "at": e["created_at"],
             "simulated": e["actor"] == "simulator"}
            for e in store.events(row["id"])
        ]
        return request_view(row) | {"details": details, "timeline": timeline, "can_simulate": following is not None,
                                    "next_status_label": domain.STATUS_LABELS[following] if following else None}

    @app.post("/api/requests/{reference}/simulate-update")
    def simulate(reference: str, s: dict = Depends(student)):
        row = owned(reference, s)
        following = domain.next_status(row["kind"], row["status"])
        if not following:
            raise HTTPException(409, "There are no further simulated updates for this request.")
        if store.set_status(row["id"], row["status"], following, "simulator"):
            services.runner.notify_status(owned(reference, s), following)
        return request_detail(reference, s)

    @app.post("/api/requests/{reference}/retry-email")
    def retry_email(reference: str, s: dict = Depends(student)):
        services.runner.dispatch(owned(reference, s))
        return request_detail(reference, s)

    @app.get("/api/requests/{reference}/delivery")
    def delivery(reference: str, s: dict = Depends(student)):
        row = owned(reference, s)
        return present.delivery_update(row, services.runner.delivery(row))

    @app.get("/api/demo/outbox")
    def outbox(reference: str = "", s: dict = Depends(student)):
        if services.providers["automation"] != "mock":
            raise HTTPException(404, "The demo outbox exists only in mock mode.")
        rows = [owned(reference, s)] if reference else store.list_requests(s["id"])
        departments = {d["category"]: d for d in knowledge.campus()["departments"]}
        return [
            {"reference": r["reference"], "to": m["payload"]["recipient"] or departments[r["category"]]["inbox"],
             "subject": m["payload"]["subject"], "body": m["payload"]["body"], "created_at": m["created_at"]}
            for r in rows for m in store.messages(r["id"])
        ]

    @app.get("/api/emails")
    def emails(s: dict = Depends(student)):
        """Every email written for this student, who it was for and what carried it."""
        n8n = services.providers["automation"] == "n8n"
        departments = {d["category"]: d for d in knowledge.campus()["departments"]}
        result = []
        for m in store.student_messages(s["id"]):
            office = m["recipient_role"] == "department"
            sent = m["delivery_status"] == "sent"
            result.append({
                "reference": m["reference"],
                "to_name": departments[m["category"]]["name"] if office else s["name"],
                "to": departments[m["category"]]["inbox"] if office else s["email"],
                "subject": m["payload"]["subject"], "body": m["payload"]["body"],
                "asked_for": m["template"] == "written",
                "delivery": m["delivery_status"], "delivery_label": domain.DELIVERY_LABELS[m["delivery_status"]],
                "workflow": WEBHOOKS[WORKFLOW_BY_TEMPLATE.get(m["template"], "student_notification")] if n8n else "",
                "run": (m["provider_execution_id"] or "") if n8n and sent else "",
                "created_at": m["created_at"],
            })
        return result

    def current_chunks() -> list:
        today, chunks = settings.today(), knowledge.load_chunks()
        replaced = {c.supersedes for c in chunks if c.supersedes and c.active_on(today)}
        return [c for c in chunks if c.active_on(today) and f"{c.doc_id}@{c.version}" not in replaced]

    @app.get("/api/overview")
    def overview(s: dict = Depends(student)):
        """The student's upcoming exams, read from the current timetable."""
        tags = {"timetable", s["programme"].split()[-1].lower(), f"sem{s['semester']}"}
        section = next((c for c in current_chunks() if tags <= set(c.tags)), None)
        table = markdown_table(section.text) if section else None
        today = settings.today().isoformat()
        exams = [dict(zip(("date", "time", "course", "room"), row)) for row in (table[1] if table else []) if row[0] >= today]
        source = {"doc_id": section.doc_id, "version": section.version, "section": section.section} if section else None
        return {"today": today, "exams": exams, "source": source}

    @app.get("/api/policies")
    def library():
        documents: dict = {}
        for c in current_chunks():
            entry = documents.setdefault(c.doc_id, {
                "doc_id": c.doc_id, "version": c.version, "title": c.title, "category": c.category,
                "category_label": domain.CATEGORY_LABELS[c.category], "issuing_office": c.issuing_office, "sections": []})
            entry["sections"].append({"section": c.section, "title": c.section_title})
        return sorted(documents.values(), key=lambda d: (d["category"], d["title"]))

    @app.get("/api/policies/{doc_id}/{version}")
    def policy(doc_id: str, version: str):
        chunks = [c for c in knowledge.load_chunks() if c.doc_id == doc_id and c.version == version]
        if not chunks:
            raise HTTPException(404, "Document not found.")
        first = chunks[0]
        today = settings.today()
        replaced = any(c.supersedes == f"{doc_id}@{version}" and c.active_on(today) for c in knowledge.load_chunks())
        return {
            "doc_id": doc_id, "version": version, "title": first.title, "issuing_office": first.issuing_office,
            "effective_from": first.effective_from, "effective_to": first.effective_to,
            "current": first.active_on(today) and not replaced, "synthetic": True,
            "sections": [{"section": c.section, "title": c.section_title, "page": c.page, "text": c.text}
                         for c in sorted(chunks, key=lambda c: int(c.section))],
        }

    return app
