"""Data behind the workspace screens: agent steps, upcoming exams and the policy library."""


def statuses(response):
    return {s["key"]: s["status"] for s in response["progress"]}


def test_progress_follows_the_real_workflow(student):
    first = student.say("The tap is leaking")
    assert statuses(first) == {"read": "done", "details": "waiting", "search": "pending", "check": "pending",
                               "act": "pending", "email": "pending"}
    done = student.say("Hostel C, room 214")
    assert set(statuses(done).values()) == {"done"}


def test_progress_never_claims_an_action_that_did_not_happen(student):
    question = student.say("What are the mess timings?")
    assert statuses(question)["act"] == "optional" and statuses(question)["details"] == "skipped"
    refused = student.say("Is there a sibling discount on fees?")
    assert statuses(refused)["search"] == "stopped" and statuses(refused)["act"] == "stopped"
    assert statuses(student.say("Book me a flight to Goa")) == {"read": "done", "act": "skipped"}


def test_side_question_keeps_the_waiting_task_in_progress(student):
    student.say("I need to apply for medical leave")
    aside = student.say("What should the medical certificate show?")
    assert statuses(aside)["details"] == "waiting" and statuses(aside)["act"] == "waiting"


def test_overview_and_library(student):
    overview = student.get("/api/overview")
    assert [e["course"].split()[0] for e in overview["exams"]] == ["CS501", "CS502", "CS503", "HS501"]
    assert overview["source"]["version"] == "2.0"
    library = student.get("/api/policies")
    assert len(library) == 20 and all(d["sections"] for d in library)
