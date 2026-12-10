"""Turns graph state into the student-facing response. All action wording is templated here."""
from __future__ import annotations

from .. import domain

RESULTS = {
    "troubleshooting_completed": ("Troubleshooting completed", "You told us the connection works now, so no request was created."),
    "request_submitted": ("Request submitted", "This is a demo request. Submitting it does not mean the problem is fixed."),
    "application_submitted": ("Application submitted", "Submitting is not an approval. The Academic Office decides outside this assistant."),
}
INFORMATION_HEADLINES = {"sent": "Information emailed", "captured": "Information prepared for email", "failed": "Information ready, email not sent"}


def result_card(result: dict | None) -> dict | None:
    if not result:
        return None
    if result["outcome"] == "information_prepared":
        headline = INFORMATION_HEADLINES.get(result["delivery"], "Information ready, email not sent yet")
        note = "The same details and source links are in the email."
    else:
        headline, note = RESULTS[result["outcome"]]
    return {
        **result,
        "headline": headline,
        "note": note,
        "status_label": domain.STATUS_LABELS.get(result["status"]) if result["status"] else None,
        "delivery_label": domain.DELIVERY_LABELS.get(result["delivery"]) if result["delivery"] else None,
    }


def planned_action(state: dict) -> str:
    category, flags = state["category"], state.get("flags", {})
    if state.get("missing_slots"):
        return "Ask for the missing details."
    if state.get("phase") == "stopped":
        return "No action taken."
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
        "citations": [c for c in state.get("citations", []) if c["id"] in used],
        "prompt": state.get("prompt", {"type": "none"}),
        "result": result_card(state.get("action_result")),
        "simulated": True,
    }
