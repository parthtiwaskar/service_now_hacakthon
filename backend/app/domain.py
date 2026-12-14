"""Business vocabulary: categories, slots, statuses and validated inputs.

Everything here is deterministic. The model cannot add values to these lists.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import knowledge, safety

CATEGORY_LABELS = {
    "it_wifi": "IT and Wi-Fi",
    "exams": "Examinations",
    "fees": "Fees",
    "hostel": "Hostel",
    "medical_leave": "Medical leave",
}
# What each topic covers, so the coordinator's model routes to the right agent.
TOPIC_SCOPES = {
    "it_wifi": "Wi-Fi, internet, campus passwords and email accounts, computer labs, printing, software, device rules",
    "exams": "exam timetables and rules, hall tickets, results, grades and CGPA, revaluation, internal marks, attendance and duty leave for events",
    "fees": "tuition, hostel and mess charges, payments, receipts, late fees, refunds, scholarships, bonafide or proof-of-student certificates, loan papers",
    "hostel": "hostel repairs and cleaning, mess timings and menu, gate timings, visitors, laundry, warden, room keys and lockouts, room rules",
    "medical_leave": "leave for illness or injury, medical certificates, the health centre, counselling, ambulance",
}
DEVICES = {"windows": "Windows laptop", "mac": "Mac", "android": "Android phone", "ios": "iPhone or iPad", "linux": "Linux laptop"}
SYMPTOMS = {
    "cannot_connect": "Cannot connect",
    "no_internet": "Connected but no internet",
    "slow": "Very slow",
    "keeps_dropping": "Keeps disconnecting",
}
ISSUE_TYPES = {
    "plumbing": "Plumbing or water",
    "electrical": "Electrical",
    "furniture": "Furniture, door or window",
    "cleaning": "Cleaning or pests",
    "other": "Other",
}
FEE_TOPICS = {"payment_pending": "Payment not showing", "receipt": "Fee receipt", "late_fee": "Late fee", "refund": "Refund", "other": "Other fee question"}

# Used in request emails: "New <noun> request".
REQUEST_NOUNS = {"it_wifi": "Wi-Fi", "exams": "examination", "fees": "fee", "hostel": "hostel maintenance", "medical_leave": "medical leave"}
INTENTS = ("information", "action")  # a question to answer, or something to do

REQUIRED_SLOTS = {
    "it_wifi": ["device", "location", "symptom"],
    "exams": ["programme", "semester"],
    "fees": ["topic"],
    "hostel": ["building", "room", "issue_type", "description"],
    "medical_leave": [],  # collected by the application form
}
SLOT_LABELS = {
    "device": "Device",
    "location": "Location",
    "symptom": "What happens",
    "programme": "Programme",
    "semester": "Semester",
    "topic": "Topic",
    "building": "Building",
    "room": "Room",
    "issue_type": "Issue type",
    "description": "Description",
    "leave_from": "First day",
    "leave_to": "Last day",
    "courses": "Courses",
    "attachment": "Attachment",
    "email_to": "To",
    "subject": "Subject",
}

STATUS_FLOW = {
    "ticket": ["submitted", "acknowledged", "in_progress", "completed_simulated"],
    "application": ["leave_submitted", "pending_review"],  # deliberately no approved/rejected
    "information": ["prepared", "information_sent"],
}
STATUS_LABELS = {
    "submitted": "Submitted",
    "acknowledged": "Acknowledged (simulated)",
    "in_progress": "In progress (simulated)",
    "completed_simulated": "Marked complete (simulated)",
    "leave_submitted": "Submitted",
    "pending_review": "Pending review",
    "prepared": "Prepared",
    "information_sent": "Information emailed",
}
KIND_BY_CATEGORY = {"it_wifi": "ticket", "hostel": "ticket", "medical_leave": "application", "exams": "information", "fees": "information"}
REFERENCE_PREFIX = {"it_wifi": "IT", "hostel": "FAC", "medical_leave": "ML", "exams": "INFO", "fees": "INFO"}
OUTCOME_BY_KIND = {"ticket": "request_submitted", "application": "application_submitted", "information": "information_prepared"}
DELIVERY_LABELS = {
    "pending": "Email not sent yet",
    "sending": "Sending email",
    "sent": "Email sent",
    "captured": "Captured in the demo outbox. No real email was sent",
    "failed": "Email could not be sent",
    "none": "No email for this sample request",
}


def next_status(kind: str, current: str) -> str | None:
    """Statuses a student can advance with the demo simulator."""
    if kind == "information":
        return None
    flow = STATUS_FLOW[kind]
    index = flow.index(current)
    return flow[index + 1] if index + 1 < len(flow) else None


def clean_slot(name: str, value: object) -> str | int | None:
    """Return the validated value, or None when it is not acceptable."""
    if value is None:
        return None
    if name == "semester":
        try:
            number = int(value)
        except (TypeError, ValueError):
            return None
        return number if 1 <= number <= 8 else None
    text = " ".join(str(value).split())
    if not text:
        return None
    choices = {"device": DEVICES, "symptom": SYMPTOMS, "issue_type": ISSUE_TYPES, "topic": FEE_TOPICS}
    if name in choices:
        return text if text in choices[name] else None
    if name == "location":
        return text if text in knowledge.campus()["buildings"] else None
    if name == "building":
        return text if text in knowledge.hostel_buildings() else None
    if name == "room":
        return text.upper() if re.fullmatch(r"[A-Za-z]?-?\d{2,4}", text) else None
    if name == "description":
        return text[:200] if len(text) >= 3 else None
    if name == "programme":
        return text[:60]
    return None


def display_value(name: str, value: object) -> str:
    choices = {"device": DEVICES, "symptom": SYMPTOMS, "issue_type": ISSUE_TYPES, "topic": FEE_TOPICS}
    return choices.get(name, {}).get(str(value), str(value))


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ITRequestArgs(StrictModel):
    device: str
    location: str
    symptom: str

    @field_validator("device", "location", "symptom")
    @classmethod
    def _valid(cls, value: str, info):
        cleaned = clean_slot(info.field_name, value)
        if cleaned is None:
            raise ValueError("not an allowed value")
        return cleaned


class FacilitiesArgs(StrictModel):
    building: str
    room: str
    issue_type: str
    description: str = Field(max_length=200)

    @field_validator("building", "room", "issue_type", "description")
    @classmethod
    def _valid(cls, value: str, info):
        cleaned = clean_slot(info.field_name, value)
        if cleaned is None:
            raise ValueError("not an allowed value")
        return cleaned


class EmailInfoArgs(StrictModel):
    topic: str = Field(min_length=1, max_length=80)
    citation_ids: list[str] = Field(min_length=1, max_length=10)


class NoArgs(StrictModel):
    pass


class EmailDraft(StrictModel):
    """An email as the student sends it. The recipient is not part of it: code picks that."""

    subject: str = Field(min_length=3, max_length=150)
    body: str = Field(min_length=10, max_length=2000)

    @field_validator("subject", "body")
    @classmethod
    def _cleaned(cls, value: str, info):
        cleaned = safety.redact(value).strip()
        # one line for the subject, so nothing can be smuggled into the mail headers
        return " ".join(cleaned.split()) if info.field_name == "subject" else cleaned


class LeaveForm(StrictModel):
    leave_from: date
    leave_to: date
    courses: list[str] = Field(min_length=1, max_length=10)
    demo_declaration: bool
    attachment_id: str = ""

    def errors(self, student: dict, today: date) -> dict[str, str]:
        rules = knowledge.campus()["medical_leave"]
        errors: dict[str, str] = {}
        if self.leave_to < self.leave_from:
            errors["leave_to"] = "The last day cannot be before the first day."
        elif (self.leave_to - self.leave_from).days + 1 > rules["max_days"]:
            errors["leave_to"] = f"One application can cover at most {rules['max_days']} days."
        if self.leave_from < today - timedelta(days=rules["apply_within_days"]):
            errors["leave_from"] = f"Apply within {rules['apply_within_days']} days of the first day of leave."
        elif self.leave_from > today + timedelta(days=90):
            errors["leave_from"] = "The first day is too far in the future."
        known = {c["code"] for c in student["courses"]}
        if not set(self.courses) <= known:
            errors["courses"] = "Choose only courses on your demo profile."
        if not self.demo_declaration:
            errors["demo_declaration"] = "Confirm that you are using demo data only."
        if self.attachment_id != rules["attachment"]["id"]:
            errors["attachment_id"] = "Attach the fictional placeholder certificate."
        return errors


class TurnRequest(StrictModel):
    type: Literal["message", "fix_feedback", "leave_form", "email_request", "send_email"]
    client_turn_id: str = Field(min_length=8, max_length=64)
    text: str = Field(default="", max_length=1000)
    fixed: bool | None = None
    form: LeaveForm | None = None
    email: EmailDraft | None = None

    @field_validator("text")
    @classmethod
    def _without_private_details(cls, value: str) -> str:
        # Here, so the model, the database, the emails and the logs only ever get the cleaned text.
        return safety.redact(value)
