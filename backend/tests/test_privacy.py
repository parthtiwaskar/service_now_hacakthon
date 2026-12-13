"""Private details are removed from a message before anything reads, stores or sends it."""
import json

import pytest
import yaml
from fastapi.testclient import TestClient

from conftest import Student, make_settings
from app import safety
from app.adapters.llm import MockLLM
from app.config import DATA_DIR
from app.main import create_app
from app.services import Services

# every value here is invented
PRIVATE = [
    ("My phone is 9000000000", "9000000000"),
    ("call me on +91-90000 00000.", "90000 00000"),
    ("number 900-000-0000", "900-000-0000"),
    ("I am reachable at +1 202 555 0100", "202 555 0100"),
    ("Aadhaar 0000 1111 2222", "0000 1111 2222"),
    ("aadhaar is 000011112222", "000011112222"),
    ("PAN ABCDE1234F", "ABCDE1234F"),
    ("passport K0000000", "K0000000"),
    ("card 4111 1111 1111 1111 was charged twice", "4111 1111 1111 1111"),
    ("account 000123456789012345", "000123456789012345"),
    ("write to someone.else@example.com please", "someone.else@example.com"),
    ("password Test@123", "Test@123"),
    ("my password is sunshine", "sunshine"),
    ("Password: Abc12345!", "Abc12345"),
    ("the wifi pwd=hunter2 fails", "hunter2"),
    ("OTP is 482913", "482913"),
    ("my pin 4821", "4821"),
]

ORDINARY = [
    "My password is not working",
    "How do I reset my password?",
    "The Wi-Fi password reset link never arrives",
    "The OTP is not coming",
    "The fan in room 201 of Hostel B is broken",
    "I want leave from 2027-01-11 to 2027-01-14",
    "Is the CS501 exam on 11/01/2027 at 10:00 in Hall 2?",
    "What is the status of DEMO-FAC-2026-0006?",
    "I am AIT-DEMO-008, semester 5",
    "I paid 125000 as tuition fee",
    "Which building has the library, block 3, floor 2?",
]


@pytest.mark.parametrize("text, secret", PRIVATE)
def test_private_details_are_removed(text, secret):
    cleaned = safety.redact(text)
    assert secret not in cleaned and "removed]" in cleaned


@pytest.mark.parametrize("text", ORDINARY)
def test_ordinary_messages_are_left_alone(text):
    assert safety.redact(text) == text


def test_no_evaluation_question_is_changed():
    for name in ("questions", "heldout"):
        rows = yaml.safe_load((DATA_DIR / "eval" / f"{name}.yaml").read_text(encoding="utf-8"))["questions"]
        assert [r["q"] for r in rows if safety.redact(r["q"]) != r["q"]] == []


def test_private_details_never_reach_the_model_the_database_or_an_email(tmp_path):
    class Listening(MockLLM):
        heard: list = []

        def understand(self, text, **kwargs):
            self.heard.append(text)
            return super().understand(text, **kwargs)

    services = Services(make_settings(tmp_path))
    services.deps.llm = model = Listening()
    student = Student(TestClient(create_app(services.settings, services)))
    done = student.say("The tap in room 214 of Hostel C is leaking, report it. My phone is 9000000000, "
                       "Aadhaar 0000 1111 2222, password Test@123")
    reference = done["result"]["reference"]

    kept = json.dumps([
        model.heard,
        done,
        student.get(f"/api/requests/{reference}"),
        student.get(f"/api/demo/outbox?reference={reference}"),
        services.store.get_conversation(student.cid),
    ])
    assert "leaking" in kept  # the report itself survived
    for secret in ("9000000000", "0000 1111 2222", "Test@123"):
        assert secret not in kept
