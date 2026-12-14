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

# Private details the app never needs. They are removed from a message before anything reads it.
# Room numbers, dates, course codes, amounts and request references are left as they are.
_START, _END = r"(?<![\w-])", r"(?![\w-])"
# "my password is wrong" describes a problem; the word after "is" is not a password.
_ORDINARY = (r"(?:not|no|wrong|incorrect|invalid|expired|reset|working|rejected|refused|correct|right|same|being|still|now|too|"
             r"the|a|an|my|changed|locked|blocked|forgotten|lost|required|needed|missing|unknown|weak|strong|old|new|ok|okay|"
             r"fine|showing|saying|asking|getting|accepted)\b")
_PASSWORD = r"\b(password|passwd|passcode|pwd)"


def _number(pattern: str) -> re.Pattern:
    return re.compile(f"{_START}(?:{pattern}){_END}")


_PRIVATE = [  # order matters: the longer and more specific shapes go first
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}"), "[email removed]"),
    (re.compile(_PASSWORD + rf"(\s*[:=]\s*|\s+(?:is|was)\s+)(?!{_ORDINARY})\S+", re.I), r"\1\2[removed]"),
    (re.compile(_PASSWORD + r"(\s+)(?=\S*[\d@#$%^&*])\S+", re.I), r"\1\2[removed]"),
    (re.compile(r"\b(otp|pin|cvv)\b(\s*(?:code|number|is|was|[:=-])?\s*)\d{3,8}\b", re.I), r"\1\2[removed]"),
    (_number(r"(?:\d{4}[ -]){3}\d{1,7}|\d{4}[ -]\d{6}[ -]\d{5}|\d{13,19}"), "[card number removed]"),
    (_number(r"\d{4}[ -]?\d{4}[ -]?\d{4}"), "[ID number removed]"),  # Aadhaar
    (re.compile(_START + r"[A-Za-z]{5}\d{4}[A-Za-z]" + _END), "[ID number removed]"),  # PAN
    (_number(r"[A-PR-WY]\d{7}"), "[ID number removed]"),  # passport
    (_number(r"(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}|(?:\+?91[ -]?)?[6-9]\d{2}[ -]\d{3}[ -]\d{4}"), "[phone number removed]"),
    (_number(r"\+\d{1,3}[ -]?\d[\d -]{5,12}\d"), "[phone number removed]"),
    (_number(r"\d{9,}"), "[number removed]"),
]


def redact(text: str) -> str:
    """Replace phone numbers, ID and card numbers, email addresses, passwords and one-time codes."""
    for pattern, replacement in _PRIVATE:
        text = pattern.sub(replacement, text)
    return text


def is_urgent(text: str) -> bool:
    return any(re.search(p, text, re.I) for p in URGENT_PATTERNS)


def claims_approval(sentence: str) -> bool:
    return bool(_APPROVAL.search(sentence)) and not _NEGATION.search(sentence)


def is_blocked_claim(sentence: str, category: str) -> bool:
    """Reject statements that report an approval or offer a diagnosis."""
    if category != "medical_leave":
        return False
    if _DIAGNOSIS.search(sentence):
        return True
    return claims_approval(sentence)
