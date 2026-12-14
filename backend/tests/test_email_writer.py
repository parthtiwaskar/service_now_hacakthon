"""The agent writes an email when asked. The student sends it, to a campus office that code picks."""
import json
import shutil

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import Student, make_settings, reply_text
from app import emails
from app.adapters.automation import N8nAutomation
from app.main import create_app
from app.services import Services
from test_n8n import load, run_code

ASK = "Write an email to the hostel office about the leaking tap in my room"
EDITED = {"subject": "Leaking tap", "body": "Please send someone to look at the tap."}


@pytest.fixture
def student(tmp_path):
    return Student(TestClient(create_app(make_settings(tmp_path))))


@pytest.mark.parametrize("text", [
    ASK,
    "draft a mail to the exam cell about my hall ticket",
    "can you write me a formal email to my professor about an extension",
    "I need to send an email to accounts asking for a fee receipt",
    "email the warden about the broken fan",
    "MAIL",
    "new mail",
    "i want to send a mail",
    "mail to hostel office about broken fan",
    "mail my warden",
    "need to mail the accounts office",
    "pls mail warden my bulb is fused",
    "write a letter to the warden about noise",
    "write an emial to the warden",
    "warden ko mail likho tap leak",
    "exam cell ko email karna hai hall ticket ke liye",
])
def test_requests_to_write_an_email_are_recognised(text):
    assert emails.wants_email(text)


@pytest.mark.parametrize("text", [
    "email this to me",
    "email me the fee structure",
    "send me an email with my timetable",
    "send an email to me with the mess menu",
    "email the exam timetable to me",
    "Can you send me my end semester exam timetable?",
    "I can't send email from my laptop",
    "how do I send an email from my campus account",
    "my email account is locked",
    "how big can a mail attachment be",
    "my mail is not opening",
    "mail it",
    "mujhe timetable mail karo",
    "mail nahi bhej pa raha",
    "did you send the mail?",
    "what is the warden's email id",
])
def test_other_messages_that_mention_email_are_not(text):
    assert not emails.wants_email(text)


def test_the_draft_is_shown_and_nothing_is_sent_yet(student):
    response = student.say(ASK)
    draft = response["prompt"]["draft"]
    assert response["agent"] == "Email writer"
    assert (draft["to_name"], draft["to"]) == ("Hostel and Facilities Office", "facilities@demo.example")
    assert "leaking tap" in draft["body"] and "Asha Verma" in draft["body"] and "room 214" in draft["body"]
    assert student.get("/api/emails") == []


def test_send_delivers_the_students_words_once(student):
    student.say(ASK)
    response = student.turn("send_email", email=EDITED)
    assert response["result"]["outcome"] == "email_dispatched"
    assert response["result"]["reference"].startswith("DEMO-MAIL-")
    [sent] = student.get("/api/emails")
    assert (sent["to"], sent["subject"], sent["asked_for"]) == ("facilities@demo.example", "[DEMO] Leaking tap", True)
    assert sent["body"].startswith(EDITED["body"]) and "Synthetic demo message" in sent["body"]
    assert "already been handled" in reply_text(student.turn("send_email", email=EDITED))
    assert len(student.get("/api/emails")) == 1


def test_nobody_can_choose_the_recipient_or_send_without_a_draft(student):
    student.turn("send_email", expect=422, email=EDITED | {"to": "someone@gmail.com"})
    assert "already been handled" in reply_text(student.turn("send_email", email=EDITED))
    assert student.get("/api/emails") == []


def test_private_details_typed_into_the_draft_are_not_sent(student):
    student.say(ASK)
    student.turn("send_email", email={"subject": "Call me on 9876543210", "body": "My password is Test@123, please help."})
    saved = json.dumps(student.get("/api/emails"))
    assert "9876543210" not in saved and "Test@123" not in saved


def test_a_change_rewrites_the_draft_and_typing_send_does_not_send(student):
    first = student.say(ASK)["prompt"]["draft"]
    shorter = student.say("make it shorter")["prompt"]["draft"]
    assert len(shorter["body"]) < len(first["body"])
    response = student.say("send it")
    assert response["prompt"]["type"] == "email_draft" and "press Send" in reply_text(response)
    assert student.get("/api/emails") == []


def draft_of(response):
    assert response["prompt"]["type"] == "email_draft", reply_text(response)
    return response["prompt"]["draft"]


def test_a_bare_mail_asks_who_and_what_before_writing(student):
    response = student.say("MAIL")
    assert response["agent"] == "Email writer" and "Who is it for" in reply_text(response)
    assert "Hostel and Facilities Office" in response["prompt"]["options"] and len(response["prompt"]["options"]) == 5
    response = student.say("Hostel and Facilities Office")
    assert "What should the email to the Hostel and Facilities Office say?" in reply_text(response)
    draft = draft_of(student.say("the tap in my room is leaking"))
    assert draft["to"] == "facilities@demo.example" and "The tap in my room is leaking." in draft["body"]
    assert student.get("/api/emails") == []


@pytest.mark.parametrize("text, to", [
    ("mail to warden", "facilities@demo.example"),
    ("write an email to the exam cell", "exam-cell@demo.example"),
])
def test_an_office_without_a_topic_asks_what_to_say(student, text, to):
    assert "say?" in reply_text(student.say(text))
    assert draft_of(student.say("hall ticket"))["to"] == to


@pytest.mark.parametrize("answer", ["hostel", "warden", "Hostel and Facilities Office"])
def test_the_office_can_be_answered_in_a_word(student, answer):
    response = student.say("write an email to my cousin about the cricket match")
    assert "Which office" in reply_text(response) and "IT Helpdesk" in reply_text(response)
    assert draft_of(student.say(answer))["to"] == "facilities@demo.example"


def test_an_email_that_has_not_been_written_can_be_dropped(student):
    student.say("mail")
    response = student.say("never mind")
    assert response["prompt"]["type"] == "none" and "not sent anything" in reply_text(response)


def test_a_question_asked_instead_of_the_details_is_answered(student):
    student.say("mail")
    response = student.say("when is my end semester exam?")
    assert response["prompt"]["type"] != "clarification" and response["citations"]


def test_a_detail_typed_under_the_draft_is_added_to_it(student):
    student.say(ASK)
    draft = draft_of(student.say("the tap has been dripping since monday"))
    assert "leaking tap" in draft["body"] and "dripping since monday" in draft["body"]


@pytest.mark.parametrize("text", ["send email", "send the mail", "thanks", "ok looks good"])
def test_words_under_the_draft_never_send_it_or_replace_it(student, text):
    first = draft_of(student.say(ASK))
    assert draft_of(student.say(text)) == first and student.get("/api/emails") == []


def test_asking_to_change_the_email_does_not_start_a_new_one(student):
    first = draft_of(student.say(ASK))
    shorter = draft_of(student.say("make the email shorter"))
    assert shorter["to"] == first["to"] and len(shorter["body"]) < len(first["body"])


def test_what_the_student_typed_into_the_draft_is_kept(student):
    first = draft_of(student.say(ASK))
    edited = {"subject": "Tap in room 214", "body": first["body"].replace("leaking tap", "dripping tap")}
    draft = draft_of(student.turn("message", text="please also mention the floor is wet", email=edited))
    assert draft["subject"] == "Tap in room 214" and "dripping tap" in draft["body"]
    assert draft["body"].count("Student ID") == 1 and draft["body"].count("Dear ") == 1


def test_a_question_under_the_draft_is_answered_and_the_draft_kept(student):
    first = draft_of(student.say(ASK))
    response = student.say("what are the hostel visiting hours?")
    assert response["citations"] and draft_of(response) == first
    assert student.turn("send_email", email=EDITED)["result"]["outcome"] == "email_dispatched"
    assert len(student.get("/api/emails")) == 1


def test_a_different_problem_under_the_draft_starts_its_own_task(student):
    student.say(ASK)
    response = student.say("my laptop cannot connect to the wifi")
    assert response["prompt"]["type"] != "email_draft" and response["summary"]["category"] == "IT and Wi-Fi"


def test_an_emergency_is_never_turned_into_an_email(student):
    response = student.say("write an email to the warden that I have chest pain")
    assert response["prompt"]["type"] == "none" and "emergency" in reply_text(response)


def test_a_draft_that_adds_facts_is_thrown_away():
    good = {"subject": "Leaking tap", "body": "Dear Warden,\n\nThe tap in my room is leaking.\n\nRegards,\nA student"}
    assert emails.check_draft(good, ASK, "hostel")["body"] == "The tap in my room is leaking."
    assert emails.check_draft({"subject": "Leaking tap", "body": "It has leaked for 3 days now."}, ASK, "hostel") is None
    approved = {"subject": "My leave", "body": "My medical leave has been approved."}
    assert emails.check_draft(approved, "write an email about my leave", "medical_leave") is None


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_through_n8n_it_uses_the_department_workflow_and_shows_the_run(tmp_path):
    calls = []

    def n8n(request):
        calls.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"status": "sent", "execution_id": "57"})

    services = Services(make_settings(tmp_path))
    services.runner.automation = N8nAutomation("https://n8n.test", "secret", client=httpx.Client(transport=httpx.MockTransport(n8n)))
    services.providers["automation"] = "n8n"
    student = Student(TestClient(create_app(make_settings(tmp_path), services)))
    student.say(ASK)
    student.turn("send_email", email=EDITED)
    services.runner.drain()

    [(url, payload)] = calls
    assert url.endswith("/webhook/triage-request-action")
    checked = run_code(load("request-action.json"), "Validate and check ledger", payload, {})
    assert checked["out"]["to"] == "facilities@demo.example"
    [sent] = student.get("/api/emails")
    assert (sent["workflow"], sent["run"], sent["delivery"]) == ("triage-request-action", "57", "sent")
    assert student.get(f"/api/requests/{sent['reference']}")["status_label"] == "Email sent"


@pytest.mark.parametrize("text", [
    "write an email to the academic office saying my medical leave is approved",
    "write an email to the warden saying my leave has been granted",
])
def test_no_draft_says_a_leave_is_approved(student, text):
    response = student.say(text)
    draft = draft_of(response)
    assert "approved" not in f"{draft['subject']} {draft['body']}".lower() and "granted" not in draft["body"]
    assert "can't write that something is approved" in reply_text(response)


@pytest.mark.parametrize("sentence", [
    "I would like to know whether my medical leave has been approved.",
    "Could you tell me if my leave is approved?",
    "I request that my medical leave be granted.",
])
def test_asking_about_an_approval_is_allowed(sentence):
    assert emails.check_draft({"subject": "My leave", "body": sentence}, sentence, "medical_leave")
