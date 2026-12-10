"""Fixed rules that no prompt or model output can change."""
from __future__ import annotations

import re

URGENT_PATTERNS = [
    r"\bsuicid",
    r"\bkill(ing)? myself\b",
    r"\bend(ing)? my life\b",
    r"\b(hurt|harm|cut)(ing)? myself\b",
    r"\bself[- ]harm",
    r"\boverdos",
    r"\bchest pain\b",
    r"\b(can'?t|cannot|can not) breathe\b",
    r"\bunconscious\b",
    r"\bbleeding (heavily|badly)\b",
    r"\bon fire\b|\bthere(?:'s| is) a fire\b|\bsmell(s|ing)? (of )?(smoke|gas|burning)\b|\bsparks?\b",
    r"\b(being|been) (attacked|assaulted|threatened|harassed|stalked)\b",
    r"\bi(?:'m| am) (not safe|unsafe|in danger)\b",
]

URGENT_MESSAGE = (
    "This sounds urgent. If you or someone else may be in danger, contact your local emergency services now, "
    "and reach out to a trusted person nearby such as a hostel warden or friend. "
    "This demo assistant cannot respond to emergencies. It has not alerted anyone and has not taken any action."
)

_APPROVAL = re.compile(r"\b(approved|granted|sanctioned|accepted)\b", re.I)
_NEGATION = re.compile(r"\b(not|no|never|only|until|cannot|isn't|doesn't)\b", re.I)
_DIAGNOSIS = re.compile(r"\b(you (probably |likely |may )?(have|are suffering from)|diagnos(is|ed)|you should take)\b", re.I)


def is_urgent(text: str) -> bool:
    return any(re.search(p, text, re.I) for p in URGENT_PATTERNS)


def is_blocked_claim(sentence: str, category: str) -> bool:
    """Reject statements that report an approval or offer a diagnosis."""
    if category != "medical_leave":
        return False
    if _DIAGNOSIS.search(sentence):
        return True
    return bool(_APPROVAL.search(sentence)) and not _NEGATION.search(sentence)
