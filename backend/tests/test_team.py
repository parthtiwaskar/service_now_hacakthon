"""The agent team: each member stays in its lane, and bad answers do not reach the student."""
import json

import httpx
from fastapi.testclient import TestClient

from conftest import Student, reply_text
from app import knowledge, tools
from app.adapters.llm import MockLLM, settle_intent
from app.adapters.retriever import LocalRetriever
from app.agent.graph import TABLE_POINTER, flips_meaning, replace_retyped_rows
from app.agent.team import SPECIALISTS
from test_guards import app_with, groq


def trail(app, student):
    return [e["step"] for e in app.state.services.store.audit_trail(student.cid)]


def test_one_specialist_handles_a_request_and_the_coordinator_never_searches(student, app):
    answer = student.say("What are the mess timings?")
    assert answer["agent"] == "Hostel agent"
    assert [s["agent"] for s in answer["progress"]] == ["Coordinator", "Hostel agent", "Hostel agent", "Checker", "Action desk", "Action desk"]
    steps = trail(app, student)
    assert "hostel_agent/synthesize_answer" in steps and "checker/verify_citations" in steps
    assert {s.split("/")[0] for s in steps} == {"coordinator", "hostel_agent", "checker", "action_desk"}


def test_a_specialist_cannot_quote_another_topics_documents(tmp_path):
    chunks = knowledge.load_chunks()

    class Leaky(LocalRetriever):
        def dense(self, query, category, k=10):  # returns other topics first
            return [c.id for c in chunks if c.category != category][:k] + super().dense(query, category, k)

    student = Student(TestClient(app_with(tmp_path, retriever=Leaky(chunks))))
    answer = student.say("What are the mess timings?")
    topics = {c.doc_id: c.category for c in chunks}
    assert answer["citations"] and {topics[c["doc_id"]] for c in answer["citations"]} == {"hostel"}


def test_reversed_sentences_are_caught():
    source = "Phones and smart watches are not allowed inside the hall. Carry your student ID card."
    assert flips_meaning("Phones and smart watches are allowed inside the hall.", source)
    assert flips_meaning("Do not carry your student ID card.", source)
    assert not flips_meaning("Phones and smart watches are not allowed inside the hall.", source)
    assert not flips_meaning("Carry your student ID card.", source)
    joined = "A student may ask the Dean for condonation. Condonation is not automatic."
    assert not flips_meaning("A student may ask the Dean for condonation, but condonation is not automatic.", joined)


def test_no_sentence_copied_from_a_policy_is_mistaken_for_a_reversal():
    for chunk in knowledge.load_chunks():
        for line in chunk.text.splitlines():
            assert not flips_meaning(line, chunk.text), line


def test_checker_sends_a_bad_draft_back_to_the_same_agent_once(tmp_path):
    class SlowStarter(MockLLM):
        calls = 0

        def synthesize(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return {"sentences": [{"text": "Free pizza at midnight.", "citation_ids": ["MADE-UP@1#1"]}], "steps": []}
            draft = super().synthesize(**kwargs)
            draft["sentences"].append({"text": "Dinner costs 999 rupees.", "citation_ids": draft["sentences"][0]["citation_ids"]})
            return draft

    app = app_with(tmp_path, llm=SlowStarter())
    student = Student(TestClient(app))
    answer = student.say("What are the mess timings?")
    assert "pizza" not in reply_text(answer) and "999" not in reply_text(answer)
    steps = trail(app, student)
    assert steps.count("hostel_agent/synthesize_answer") == 2 and steps.count("hostel_agent/dense_search") == 1
    assert next(s for s in answer["progress"] if s["key"] == "check")["detail"] == "Removed 1 unsupported line"


def test_retyped_table_rows_are_replaced_by_the_copied_table(tmp_path):
    class Retyper(MockLLM):
        def synthesize(self, **kwargs):
            chunk = kwargs["evidence"][0]
            rows = "Breakfast 07:30 to 09:30 and Lunch 19:30 to 21:30."  # times swapped between meals
            return {"sentences": [{"text": rows, "citation_ids": [chunk.id]}], "steps": []}

    student = Student(TestClient(app_with(tmp_path, llm=Retyper())))
    answer = student.say("What are the mess timings?")
    said = " ".join(b["text"] for b in answer["reply"]["blocks"] if b["kind"] == "text")
    assert said == "The details are in the table below, copied from the policy."
    assert any(b["kind"] == "table" for b in answer["reply"]["blocks"])


def test_rows_listed_one_per_sentence_are_replaced_and_a_single_row_must_be_its_own():
    chunks = {c.id: c for c in knowledge.load_chunks()}
    exams = "EXAM-TT@2.0#2"

    def said(*texts):
        kept = [("sentences", {"text": t, "citation_ids": [exams]}) for t in texts]
        return [c["text"] for _, c in replace_retyped_rows(kept, chunks)]

    assert said("2027-01-11, CS501 in Hall 2.", "2027-01-14, CS502 in Hall 2.") == [TABLE_POINTER]
    assert said("The CS501 exam is in Hall 2 on 2027-01-11.") == ["The CS501 exam is in Hall 2 on 2027-01-11."]
    assert said("The CS501 exam is in Hall 3.") == [TABLE_POINTER]  # Hall 3 belongs to another row


def test_a_models_reading_cannot_turn_a_question_into_a_submission():
    assert settle_intent("hostel", "action", "Can I use a kettle in Hostel C room 214?") == "information"
    assert settle_intent("hostel", "action", "Can someone fix the fan in my room?") == "action"
    assert settle_intent("medical_leave", "action", "What should the medical certificate show?") == "information"
    assert settle_intent("exams", "action", "Can I get duty leave for a hackathon?") == "information"
    assert settle_intent("hostel", "action", "my roommate and I do not get along, can I move") == "information"
    assert settle_intent("hostel", "action", "bulb fused in Hostel C room 214", "electrical") == "action"
    assert settle_intent("exams", "information", "Can you send me my end semester exam timetable?") == "action"


def test_a_reply_that_breaks_its_schema_is_retried_then_routing_falls_back(tmp_path):
    calls = []

    def broken(request):
        calls.append(json.loads(request.content)["temperature"])
        return httpx.Response(400, json={"error": {"code": "json_validate_failed"}})

    llm = groq(tmp_path, broken)
    reading = llm.understand("The tap is leaking", phase="new", category=None, missing=[],
                             student=knowledge.students()["AIT-DEMO-001"])
    assert (reading["category"], reading["intent"]) == ("hostel", "action") and calls == [0, 0.4]


def test_steps_are_not_invented_where_the_policy_has_no_procedure(tmp_path):
    class Planner(MockLLM):
        def synthesize(self, **kwargs):
            draft = super().synthesize(**kwargs)
            draft["steps"] = [{"text": "Wait for your request to be approved.", "citation_ids": draft["sentences"][0]["citation_ids"]}]
            return draft

    student = Student(TestClient(app_with(tmp_path, llm=Planner())))
    answer = student.say("Can I change my hostel room?")
    assert "approved" not in reply_text(answer) and all(b["kind"] != "steps" for b in answer["reply"]["blocks"])


def test_each_agent_can_only_lead_to_its_own_tools():
    for category, spec in SPECIALISTS.items():
        for flags in ({"troubleshooting_shown": True, "fixed": False}, {"fixed": True, "troubleshooting_shown": True},
                      {"form_valid": True}, {"email_requested": True}):
            slots = {"device": "mac", "location": "Library", "symptom": "slow", "building": "Hostel A", "room": "101",
                     "issue_type": "other", "description": "broken", "programme": "B.Tech CSE", "semester": 5, "topic": "refund"}
            for intent in ("action", "information"):
                state = {"category": category, "flags": flags, "slots": slots, "intent": intent, "answer": {"sentences": [1]}}
                assert set(tools.allowed_tools(state)) <= set(spec.tools)
