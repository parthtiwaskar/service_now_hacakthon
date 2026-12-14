"""Turns graph state into the student-facing response. All action wording is templated here."""
from __future__ import annotations

from .. import domain, knowledge
from .team import ACTION_DESK, CHECKER, COORDINATOR, EMAIL_WRITER, agent_name

RESULTS = {
    "troubleshooting_completed": ("Troubleshooting completed", "You told us the connection works now, so no request was created."),
    "request_submitted": ("Request submitted", "This is a demo request. Submitting it does not mean the problem is fixed."),
    "application_submitted": ("Application submitted", "Submitting is not an approval. The Academic Office decides outside this assistant."),
}
INFORMATION_HEADLINES = {"sent": "Information emailed", "captured": "Information prepared for email", "failed": "Information ready, email not sent",
                         "sending": "Information ready, sending the email"}


EMAIL_HEADLINES = {"sent": "Email sent", "captured": "Email saved in the demo outbox", "failed": "Email not sent",
                   "sending": "Sending your email"}


def result_card(result: dict | None) -> dict | None:
    if not result:
        return None
    if result["outcome"] == "email_dispatched":
        headline = EMAIL_HEADLINES.get(result["delivery"], "Email not sent yet")
        note = "It goes to a demo inbox. No real office receives it."
    elif result["outcome"] == "information_prepared":
        headline = INFORMATION_HEADLINES.get(result["delivery"], "Information ready, email not sent yet")
        note = "The same details and source links are in the email."
    else:
        headline, note = RESULTS[result["outcome"]]
    return {
        **result,
        "headline": headline,
        "note": note,
        # "Information emailed" would be the wrong words for a letter; the headline already says where it is
        "status_label": domain.STATUS_LABELS.get(result["status"]) if result["status"] and result["outcome"] != "email_dispatched" else None,
        "delivery_label": domain.DELIVERY_LABELS.get(result["delivery"]) if result["delivery"] and result["outcome"] != "email_dispatched" else None,
    }


def email_step(delivery: str) -> dict:
    status = {"failed": "stopped", "sending": "working"}.get(delivery, "done")
    return {"status": status, "detail": domain.DELIVERY_LABELS[delivery]}


def delivery_update(request: dict, delivery: str) -> dict:
    """The result card and email step again, for a screen that was answered while email was still going out."""
    sent_information = request["kind"] == "information" and delivery == "sent"
    written = "email_to" in request["details"]
    result = result_card({
        "outcome": "email_dispatched" if written else domain.OUTCOME_BY_KIND[request["kind"]], "reference": request["reference"],
        "status": "information_sent" if sent_information else request["status"], "delivery": delivery,
    })
    return {"result": result, "step": email_step(delivery)}


def planned_action(state: dict) -> str:
    category, flags = state["category"], state.get("flags", {})
    if state.get("intent") == "email":
        if state.get("phase") == "stopped":
            return "No action taken."
        office = knowledge.departments_by_category()[category]["name"]
        return f"Send your email to the {office}." if state.get("action_result") else "Write the email. It goes only when you press Send."
    if state.get("missing_slots"):
        return "Ask for the missing details."
    if state.get("phase") == "stopped":
        return "No action taken."
    if state.get("intent") == "information":
        return "Email this information to you." if flags.get("email_requested") else "Answer your question. Emailing it to you is optional."
    if category == "it_wifi":
        if flags.get("fixed") is True:
            return "Record that troubleshooting worked."
        if flags.get("fixed") is False:
            return "Submit a demo IT request and notify the IT Helpdesk mock inbox."
        return "Guide you through troubleshooting. If it does not work, submit a demo IT request."
    if category == "medical_leave" and flags.get("form_valid"):
        return "Submit your demo application and notify the Academic Office mock inbox."
    return {
        "exams": "Email this information to you.",
        "fees": "Answer your question. Emailing it to you is optional.",
        "hostel": "Submit a demo facilities request and notify the facilities mock inbox.",
        "medical_leave": "Explain the procedure, then submit your demo application when you send the form.",
    }[category]


def summary(state: dict) -> dict | None:
    category = state.get("category")
    if category not in domain.CATEGORY_LABELS:
        return None
    values = dict(state.get("slots", {})) | dict(state.get("leave") or {})
    details = [
        {"label": domain.SLOT_LABELS[k], "value": ", ".join(v) if isinstance(v, list) else domain.display_value(k, v)}
        for k, v in values.items()
    ]
    return {"category": domain.CATEGORY_LABELS[category], "details": details, "planned_action": planned_action(state)}


def email_progress(state: dict) -> list[dict]:
    office = knowledge.departments_by_category()[state["category"]]["name"]
    result = state.get("action_result")

    def step(key: str, agent: str, label: str, status: str, detail: str = "") -> dict:
        return {"key": key, "label": label, "status": status, "detail": detail, "agent": agent}

    steps = [
        step("read", COORDINATOR, "Read your request", "done", f"An email to the {office}"),
        step("write", EMAIL_WRITER, "Write the email", "done", "Greeting and signature from your profile"),
        step("check", CHECKER, "Check the draft", "done", "No made-up numbers or private details"),
        step("review", EMAIL_WRITER, "Your review", "done" if result else "waiting",
             "You pressed Send" if result else "Nothing goes until you press Send"),
    ]
    if result:
        steps.append(step("email", ACTION_DESK, "Send email", **email_step(result["delivery"])))
    else:
        steps.append(step("email", ACTION_DESK, "Send email", "pending"))
    return steps


def progress(state: dict) -> list[dict]:
    """What the agent actually did on this task, in student language. Derived only from workflow state."""

    category, stop = state.get("category"), state.get("stop_reason")
    owners = {"read": COORDINATOR, "details": agent_name(category), "search": agent_name(category), "check": CHECKER,
              "act": ACTION_DESK, "email": ACTION_DESK}

    def step(key: str, label: str, status: str, detail: str = "") -> dict:
        return {"key": key, "label": label, "status": status, "detail": detail, "agent": owners[key]}

    if stop == "urgent":
        return [step("read", "Read your request", "done", "This may be urgent"),
                step("act", "Take action", "stopped", "Nothing was done. Get help from a person now")]
    if stop == "cancelled":
        return [step("read", "Read your request", "done", "You cancelled the email"),
                step("act", "Take action", "skipped", "Nothing was sent")]
    if state.get("intent") == "email" and state.get("phase") == "awaiting_email_details" and not stop:
        ask = "What it should say" if category else "Who it is for and what it says"
        return [step("read", "Read your request", "done", "An email"),
                {"key": "details", "label": "Collect details", "status": "waiting", "detail": ask, "agent": EMAIL_WRITER},
                step("email", "Send email", "pending")]
    if category not in domain.CATEGORY_LABELS:
        return [step("read", "Read your request", "done", "No agent handles this"),
                step("act", "Take action", "skipped", "No action taken")]
    if state.get("intent") == "email" and not stop:
        return email_progress(state)

    flags, slots = state.get("flags", {}), state.get("slots", {})
    asked = state.get("intent") == "information" or bool(state.get("side"))
    missing, result = state.get("missing_slots", []), state.get("action_result")
    prompt = state.get("prompt", {}).get("type", "none")
    citations = state.get("citations", [])
    steps = [step("read", "Read your request", "done",
                  f"Chose the {agent_name(category)} · {'a question' if asked else 'a task'}")]

    # a side question does not complete or cancel the task that is still waiting for the student
    if asked and prompt not in ("fix_feedback", "leave_form"):
        steps.append(step("details", "Collect details", "skipped", "A question needs none"))
    elif missing:
        steps.append(step("details", "Collect details", "waiting", "Need: " + ", ".join(domain.SLOT_LABELS[m].lower() for m in missing)))
    elif category == "medical_leave":
        done = flags.get("form_valid")
        steps.append(step("details", "Collect details", "done" if done else "waiting",
                          "Application form complete" if done else "Application form"))
    else:
        known = [f"Semester {v}" if k == "semester" else domain.display_value(k, v) for k, v in slots.items() if k != "description"]
        steps.append(step("details", "Collect details", "done", " · ".join(map(str, known))))

    if stop in ("insufficient", "conflict", "unavailable"):
        reason = {"insufficient": "No policy answers this", "conflict": "The policies disagree", "unavailable": "Could not search"}[stop]
        steps += [step("search", "Search campus policy", "stopped", reason), step("check", "Check the answer", "skipped")]
    else:
        documents = len({c["doc_id"] for c in citations})
        found = f"{len(citations)} section{'s' * (len(citations) != 1)} from {documents} document{'s' * (documents != 1)}"
        steps.append(step("search", "Search campus policy", "done" if citations else "pending", found if citations else ""))
        if stop == "unverified":
            steps.append(step("check", "Check the answer", "stopped", "Could not confirm it"))
        else:
            checked, removed = bool(state.get("answer")), state.get("removed_claims", 0)
            passed = f"Removed {removed} unsupported line{'s' * (removed != 1)}" if removed else "Matched against its sources"
            steps.append(step("check", "Check the answer", "done" if checked else "pending", passed if checked else ""))

    if result:
        action = step("act", "Take action", "done", result_card(result)["headline"])
    elif stop:
        action = step("act", "Take action", "stopped", "Nothing was submitted")
    elif prompt == "fix_feedback":
        action = step("act", "Take action", "waiting", "Did the steps work?")
    elif prompt == "leave_form":
        action = step("act", "Take action", "waiting", "Send the form to submit")
    elif prompt == "offer_email":
        action = step("act", "Take action", "optional", "Can email this to you")
    elif missing or state.get("phase") == "awaiting_clarification":
        action = step("act", "Take action", "pending")
    else:
        action = step("act", "Take action", "skipped", "None needed")
    steps.append(action)

    delivery = (result or {}).get("delivery")
    if delivery:
        steps.append(step("email", "Send email", **email_step(delivery)))
    else:
        steps.append(step("email", "Send email", "pending" if action["status"] in ("pending", "waiting", "optional") else "skipped"))
    return steps


def response(state: dict) -> dict:
    blocks = list(state.get("blocks", []))
    others = [domain.CATEGORY_LABELS[c].lower() for c in state.get("other_categories", [])]
    if others and state.get("phase") not in ("stopped",) and state.get("answer"):
        blocks.append({"kind": "notice", "citations": [], "text":
                       f"You also mentioned {' and '.join(others)}. Send that as a separate message and I will help next."})
    urgent = state.get("stop_reason") in ("urgent", "out_of_scope")
    used = {i for b in blocks for i in b.get("citations", [])} | {
        i for b in blocks for item in b.get("items", []) for i in item["citations"]
    }
    return {
        "conversation_id": state["conversation_id"],
        "reply": {"blocks": blocks},
        "summary": None if urgent else summary(state),
        "progress": progress(state),
        "agent": COORDINATOR if urgent else EMAIL_WRITER if state.get("intent") == "email" and not state.get("side")
        else agent_name(state.get("category")),
        "citations": [c for c in state.get("citations", []) if c["id"] in used],
        "prompt": state.get("prompt", {"type": "none"}),
        "result": result_card(state.get("action_result")),
        "simulated": True,
    }
