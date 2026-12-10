"""Plain questions: answered with the right source, never turned into an action. Also checks the data itself."""
import sys
from pathlib import Path

import pytest

from conftest import make_settings, reply_text
from app import knowledge

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import evaluate  # noqa: E402


@pytest.mark.parametrize("name", ["questions", "heldout"])
def test_question_sets(tmp_path, name):
    failures = evaluate.evaluate(make_settings(tmp_path), evaluate.load(name))
    assert not failures, [(row["q"], got) for row, got in failures]


def test_a_question_is_answered_and_email_is_optional(student):
    answer = student.say("What are the mess timings?")
    table = next(b for b in answer["reply"]["blocks"] if b["kind"] == "table")
    assert ["Dinner", "19:30 to 21:30"] in table["rows"]
    assert answer["prompt"]["type"] == "offer_email" and answer["result"] is None
    assert student.get("/api/requests") == []
    emailed = student.turn("email_request")
    assert emailed["result"]["reference"] == "DEMO-INFO-2026-0001"
    assert "19:30 to 21:30" in student.get("/api/demo/outbox")[0]["body"]
    assert student.turn("email_request")["result"] is None  # only once


@pytest.mark.parametrize("start, question, expected, prompt", [
    ("I need to apply for medical leave", "How many days of medical leave can I take?", "15 days", "leave_form"),
    ("My Windows laptop cannot connect to wifi in the Library", "What is the wifi network name?", "Aurelia-Student", "fix_feedback"),
])
def test_side_question_keeps_the_pending_step(student, start, question, expected, prompt):
    assert student.say(start)["prompt"]["type"] == prompt
    side = student.say(question)
    assert expected in reply_text(side) and side["prompt"]["type"] == prompt and side["result"] is None


def test_form_still_submits_after_a_side_question(student):
    student.say("I need to apply for medical leave")
    student.say("What should the medical certificate show?")
    done = student.turn("leave_form", form={"leave_from": "2026-12-01", "leave_to": "2026-12-03", "courses": ["CS501"],
                                            "demo_declaration": True, "attachment_id": "demo-certificate"})
    assert done["result"]["headline"] == "Application submitted"


def test_data_is_complete_and_consistent():
    chunks = knowledge.load_chunks()
    assert len(chunks) >= 100 and len({c.doc_id for c in chunks}) >= 20
    assert {c.category for c in chunks} == set(knowledge.departments_by_category())
    departments = {d["id"] for d in knowledge.campus()["departments"]}
    assert all(set(c.routes_to) <= departments for c in chunks)
    current = [c for c in chunks if "timetable" in c.tags and c.version == "2.0"]
    for student in knowledge.students().values():
        tags = {"timetable", student["programme"].split()[-1].lower(), f"sem{student['semester']}"}
        section = next(c for c in current if tags <= set(c.tags))
        assert all(course["code"] in section.text for course in student["courses"]), student["id"]
