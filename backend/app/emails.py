"""Emails the student asks the agent to write.

A model may draft the words. Code decides who receives them (one of the campus offices, never an
address anyone typed), adds the greeting and signature, and throws away a draft that adds facts.
"""
from __future__ import annotations

import re

from . import domain, knowledge, safety

# Rules, not a model, decide that a message asks for an email, so a bare "MAIL" or "warden ko mail likho" counts.
_MAIL = r"(?:e[- ]?mail|emial|e-?mial|mail)\b(?![- ]?(?:id|address|account|password|box|room)\b)"
_OFFICE_WORDS = (r"(?:hostel )?warden|hostel office|hostel(?=\s+(?:about|for|regarding)\b)|facilities|"
                 r"exam(?:ination)? (?:cell|office|department|section)|finance (?:office|team)|"
                 r"accounts(?: office| department| team| section|(?=\s+(?:about|for|regarding|asking|that)\b|\W*$))|"
                 r"(?:it )?help ?desk|it (?:team|office|department|cell)|academic office")
_PEOPLE = r"professor|prof|teacher|faculty|hod|dean|mentor|principal|registrar"
_POLITE = (r"(?:(?:please|pls|plz|kindly|hey|hi|can you|can u|could you|i want to|i wanna|i need to|need to|want to|"
           r"i have to|have to|help me(?: to)?)\s+)*")

_WRITE = re.compile(
    r"\b(?:(?:write|draft|compose|prepare|create|make|type|frame)\s+(?:me\s+)?|(?:send|shoot|drop)\s+)"
    r"(?:(?:a|an|the|another|one)\s+)?(?:(?:short|formal|polite|quick|new)\s+)?" + _MAIL +
    r"(?!\s+to\s+(?:me|myself)\b)", re.I)
# "email the warden about …", "mail to hostel office …", "write to the exam cell …"
_TO_OFFICE = re.compile(
    rf"^\W*{_POLITE}(?:{_MAIL}\s+(?:to\s+)?|write\s+to\s+)(?:the\s+|my\s+)?(?:{_OFFICE_WORDS}|{_PEOPLE})\b", re.I)
_LETTER = re.compile(
    r"\b(?:write|draft|compose)\s+(?:me\s+)?(?:(?:a|an)\s+)?(?:(?:short|formal|polite)\s+)?letter\s+to\s+"
    rf"(?:the\s+|my\s+)?(?:{_OFFICE_WORDS}|{_PEOPLE})\b", re.I)
# the whole message is "mail", "new email", "write mail please" …
_BARE = re.compile(
    rf"^\W*{_POLITE}(?:(?:write|send|draft|compose)\s+)?(?:(?:a|an)\s+)?(?:new\s+)?{_MAIL}"
    r"(?:\s+(?:please|pls|plz|someone|writer|writing))?\W*$", re.I)
_HINGLISH = re.compile(
    rf"\bko\s+(?:ek\s+)?{_MAIL}(?!\s+(?:aaya|aya|mila))|\b{_MAIL}\s+(?:likh\w*|bhej\w*|karn\w*|karo\b|kar\s?d\w*)", re.I)
_FOR_ME = re.compile(r"\b(?:mujhe|mujhko|mere ko|apne)\b", re.I)
# "I can't send email", "my mail is not going" and "did you send the mail" are about email itself
_ABOUT_EMAIL = re.compile(
    r"\b(?:can'?t|cannot|can not|unable to|not able to|failed to|how (?:do|can|to)(?: i| we| you)?)\b"
    r"[^.?!]{0,20}\b(?:send|write|create|make|compose|draft)\b"
    rf"|\b{_MAIL}(?:\s+to\s+(?:the\s+|my\s+)?\w+)?\s+(?:is\s+)?(?:not going|not sending|not getting sent|bouncing|nahi|nhi|nahin)\b"
    r"|^\W*(?:did|have|has|was)\s+(?:you|it|i|the|my)\b", re.I)

# ---- what a message typed under a draft means
_SEND_IT = re.compile(
    r"^\W*(?:(?:yes|ok|okay|please)\W+)*send(?:\s+it|\s+this|\s+(?:(?:the|this)\s+)?(?:e-?mail|mail))?(?: now| please)?\W*$", re.I)
_ACK = re.compile(r"^\W*(?:ok(?:ay)?|k|thanks?|thank you|good|great|nice|perfect|yes|fine|cool|looks? good)"
                  r"(?:\W+(?:thanks?|thank you|looks? good))?\W*$", re.I)
_CANCEL = re.compile(r"^\W*(?:no\W+)?(?:cancel|never ?mind|forget it|stop|discard|leave it|no thanks?|don'?t send)"
                     r"(?:\s+(?:it|this|that|the (?:e-?mail|mail)))?\W*$", re.I)
_THIS_DRAFT = re.compile(
    r"^\W*(?:(?:please|pls|can you|could you|also|and)\s+)*"
    r"(?:(?:make|rewrite|rephrase|reword|shorten|add|include|mention|say|translate|keep)\b"
    r"|(?:change|remove|delete|fix|improve|update)\s+(?:the|this|that|it)\b)"
    r"|\b(?:to|in)\s+(?:the|this|that)\s+(?:e-?mail|mail|draft|subject|body|message)\b", re.I)
_CHANGE = re.compile(r"\b(shorter|shorten|longer|formal|polite|politer|simpler|friendlier|softer|stronger|warmer|better|tone|"
                     r"grammar|rewrite|rephrase|reword|make it|add|include|remove|change|mention|also say|instead)\b", re.I)
_QUESTION = re.compile(r"\?\s*$|^\W*(?:what|how|when|where|why|who|which|is|are|am|do|does|did|can i|may i|should i)\b", re.I)
_ASKED_NICELY = re.compile(r"^\W*(?:(?:can|could|will|would)\s+(?:you|u)\b|please\b|pls\b)", re.I)

# ---- who the email is for, and whether it says what it is about
_OFFICES = {
    "it_wifi": r"\b(?:it )?help ?desk\b|\bit (?:team|office|department|cell)\b",
    "exams": r"\bexam(?:ination)? (?:cell|office|department|section)\b",
    "fees": r"\baccounts (?:office|department|team|section)\b|\b(?:to|email|mail) accounts\b|\bfinance (?:office|team)\b",
    "hostel": r"\bwarden\b|\bhostel office\b|\bfacilities\b",
    "medical_leave": r"\bacademic office\b",
}
# enough when the agent has just asked which office
_SHORT_ANSWERS = {
    "it_wifi": r"\bwi-?fi\b|\bhelp ?desk\b", "exams": r"\bexams?\b|\bexamination\b", "fees": r"\bfees?\b|\baccounts?\b",
    "hostel": r"\bhostel\b", "medical_leave": r"\bacademic\b|\bmedical\b|\bleave\b",
}
_WHO = re.compile(rf"\b(?:{_OFFICE_WORDS}|{_PEOPLE}|accounts)\b", re.I)
_FILLER = re.compile(
    r"\b(?:write|draft|compose|send|shoot|drop|make|create|prepare|type|frame|me|a|an|the|another|one|short|formal|polite|"
    r"quick|new|e|mail|email|emial|mial|letter|to|my|please|pls|plz|kindly|hey|hi|can|could|will|you|u|i|want|wanna|need|have|"
    r"help|for|ko|likho|likhna|likh|bhejo|bhejna|bhej|karna|karni|karo|kar|do|de|hai|ek|some|someone|about|regarding|and|of|"
    r"writer|writing)\b", re.I)
_OFFICE_ONLY = re.compile(r"\b(?:hostel|exams?|examination|fees?|accounts?|it|wi-?fi|medical|leave|academic|office|cell|"
                          r"department|team|section|help ?desk|facilities)\b", re.I)
_LEAD = re.compile(
    rf"^\W*{_POLITE}(?:(?:write|send|draft|compose)\s+)?(?:(?:a|an)\s+)?(?:{_MAIL}\s*)?(?:to\s+)?(?:(?:the|my)\s+)?"
    rf"(?:(?:{_OFFICE_WORDS}|{_PEOPLE})\b)?\s*(?:for\s+)?", re.I)
# "whether my leave is approved" asks; "my leave is approved" claims
_ASKS_IF = re.compile(
    r"\?\s*$|\b(?:whether|if|when|status of|hope|request(?:ing)?(?: that| to)?)\b[^.?!,;]*\b(?:approved|granted|sanctioned|accepted)\b"
    r"|\b(?:may|might|could|can|to) (?:be|get) (?:approved|granted|sanctioned|accepted)\b", re.I)
_TOPIC = re.compile(r"\b(about|regarding|asking for|asking about|saying that|saying|because|that)\b", re.I)


def wants_email(text: str) -> bool:
    """A request to write an email to someone else. "Email this to me" is not one."""
    if _ABOUT_EMAIL.search(text):
        return False
    if _HINGLISH.search(text):
        return not _FOR_ME.search(text)
    return any(pattern.search(text) for pattern in (_WRITE, _TO_OFFICE, _LETTER, _BARE))


def about_this_draft(text: str) -> bool:
    return bool(_THIS_DRAFT.search(text))


def wants_change(text: str) -> bool:
    return bool(_CHANGE.search(text))


def says_send(text: str) -> bool:
    return bool(_SEND_IT.search(text))


def only_acknowledges(text: str) -> bool:
    return bool(_ACK.search(text))


def says_cancel(text: str) -> bool:
    return bool(_CANCEL.search(text))


def asks_question(text: str) -> bool:
    return bool(_QUESTION.search(text)) and not _ASKED_NICELY.search(text)


def named_office(text: str) -> str | None:
    """The topic of the office the student named, which outranks the model's guess."""
    found = [(match.start(), category) for category, pattern in _OFFICES.items() if (match := re.search(pattern, text, re.I))]
    return min(found)[1] if found else None


def chosen_office(text: str) -> str | None:
    """The office picked in reply to "which office?", where "hostel" or "IT" is enough."""
    if named := named_office(text):
        return named
    if len(text.split()) > 4:
        return None
    if re.search(r"\bIT\b", text):
        return "it_wifi"
    return next((category for category, pattern in _SHORT_ANSWERS.items() if re.search(pattern, text, re.I)), None)


def _says_something(text: str) -> bool:
    return bool(re.search(r"[^\W\d_]{2,}", _FILLER.sub(" ", _WHO.sub(" ", text))))


def says_what_about(request: str) -> bool:
    """False for "mail" or "write to the warden": there is nothing to put in the email yet."""
    for department in knowledge.campus()["departments"]:
        request = re.sub(re.escape(department["name"]), " ", request, flags=re.I)
    return _says_something(request)


def is_office_answer(text: str) -> bool:
    """A reply that only picks an office, such as "Examination Cell" or "hostel"."""
    return chosen_office(text) is not None and not _says_something(_OFFICE_ONLY.sub(" ", text))


def template_draft(request: str, category: str) -> dict:
    """A plain draft made without a model, from the student's own words."""
    label = domain.CATEGORY_LABELS[category]
    lines = [line.strip() for line in request.split("\n") if line.strip()] or [""]
    parts = _TOPIC.split(lines[-1], maxsplit=1)
    topic = parts[2].strip(" .?!") if len(parts) == 3 else ""
    if topic:
        opening = "to let you know that" if parts[1].lower() in ("that", "saying", "saying that", "because") else "about"
        return {"subject": f"{label}: {topic[0].upper()}{topic[1:80]}",
                "body": f"I am writing {opening} {topic}. Please let me know what I should do next."}
    detail = (lines[-1] if len(lines) > 1 else _LEAD.sub("", lines[-1])).strip(" .?!,:")
    if detail and says_what_about(detail):
        detail = detail[0].upper() + detail[1:]
        return {"subject": f"{label}: {detail[:80]}", "body": f"I am writing to ask for your help. {detail}."}
    return {"subject": f"{label}: request for help", "body": "I am writing to ask for your help with [add the details here]."}


def plain_draft(category: str) -> dict:
    """Used when the request itself cannot be written down, so even the plain draft was refused."""
    return {"subject": f"{domain.CATEGORY_LABELS[category]}: status of my request",
            "body": "I am writing to ask about the status of my request. Please let me know what I should do next."}


def check_draft(draft: dict, source: str, category: str) -> dict | None:
    """The draft, cleaned, or None when it cannot be shown. `source` is everything it may take facts from."""
    subject = " ".join(str(draft.get("subject", "")).split())[:150]
    body = str(draft.get("body", "")).strip()
    # the greeting and signature are added by code, so drop any the model wrote anyway
    body = re.sub(r"^(?:dear|hi|hello|respected)\b[^\n]*\n+", "", body, flags=re.I)
    body = re.split(r"\n\s*(?:thank you|thanks|regards|sincerely|best regards|warm regards|yours \w+)[,.!]?\s*(?:\n|$)",
                    body, maxsplit=1, flags=re.I)[0].strip()
    if len(subject) < 3 or not 10 <= len(body) <= 1500:
        return None
    known = set(re.findall(r"\d+", source))
    if any(number not in known for number in re.findall(r"\d+", f"{subject} {body}")):
        return None
    # no email the agent writes may report a leave as approved, whichever office it goes to
    if category == "medical_leave" or re.search(r"\bleave\b", f"{subject} {body}", re.I):
        sentences = [subject, *re.split(r"(?<=[.!?])\s+", body)]
        if any(safety.claims_approval(sentence) and not _ASKS_IF.search(sentence) for sentence in sentences):
            return None
    return {"subject": safety.redact(subject), "body": safety.redact(body)}


def full_body(paragraphs: str, office: str, student: dict) -> str:
    return (f"Dear {office},\n\n{paragraphs}\n\nThank you,\n{student['name']}\nStudent ID: {student['id']}\n"
            f"{student['programme']}, semester {student['semester']}\n{student['hostel']}, room {student['room']}")


def paragraphs_of(body: str, student: dict) -> str:
    """A draft the student edited on screen, without the greeting and signature that code adds."""
    body = re.sub(r"^\s*dear\b[^\n]*\n+", "", body, flags=re.I)
    signature = rf"\n\s*(?:thank you,\s*\n\s*)?{re.escape(student['name'])}\s*\n\s*Student ID"
    return re.split(signature, body, maxsplit=1, flags=re.I)[0].strip()
