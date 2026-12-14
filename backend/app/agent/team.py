"""Who is on the agent team and what each member may touch.

The coordinator routes and has no documents or tools, so it cannot answer or act. A specialist
reads only its own topic's documents and can only lead to its own tools. The checker sees claims
and their sources, never the student's message. Actions are decided by code (app/tools.py).
"""
from __future__ import annotations

from dataclasses import dataclass

from .. import domain
from ..tools import TOOLS

COORDINATOR, CHECKER, ACTION_DESK, EMAIL_WRITER = "Coordinator", "Checker", "Action desk", "Email writer"


@dataclass(frozen=True)
class Specialist:
    node: str  # name in the graph and the audit trail
    category: str  # the only documents it may read
    instructions: str  # added to the model's answer prompt

    @property
    def name(self) -> str:
        return f"{domain.CATEGORY_LABELS[self.category]} agent"

    @property
    def tools(self) -> tuple[str, ...]:
        return tuple(t.name for t in TOOLS.values() if self.category in t.categories)


SPECIALISTS = {
    s.category: s
    for s in [
        Specialist("it_agent", "it_wifi", "Give only the steps written for the student's device. Never invent settings or menu names."),
        Specialist("exams_agent", "exams", "Copy dates, times and halls exactly. Use only the student's own programme and semester."),
        Specialist("fees_agent", "fees", "Quote amounts and deadlines exactly. Never say a payment was received or a refund granted."),
        Specialist("hostel_agent", "hostel", "Never promise a repair time that the excerpts do not state, and never say a repair is done."),
        Specialist("leave_agent", "medical_leave", "Never say leave is approved or will be. Give no medical advice or diagnosis."),
    ]
}


def agent_name(category: str | None) -> str:
    return SPECIALISTS[category].name if category in SPECIALISTS else COORDINATOR
