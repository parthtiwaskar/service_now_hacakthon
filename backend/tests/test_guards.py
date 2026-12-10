"""Guardrails: tool gate, verification, degraded services and the live adapters against fakes."""
import json
import threading
from dataclasses import replace
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import Student, make_settings, reply_text
from app import knowledge, safety, tools
from app.adapters.automation import N8nAutomation
from app.adapters.llm import GroqLLM, LLMError, MockLLM
from app.agent.graph import find_conflicts
from app.main import create_app
from app.services import Services


def app_with(tmp_path, **parts):
    """A normal app with one dependency swapped for a misbehaving one."""
    settings = make_settings(tmp_path, **parts.pop("settings", {}))
    services = Services(settings)
    for name, value in parts.items():
        setattr(services.deps, name, value)
    return create_app(settings, services)


def test_tool_gate_follows_server_state_only():
    state = {"category": "it_wifi", "slots": {"device": "windows", "location": "Library", "symptom": "slow"}, "flags": {}}
    assert tools.allowed_tools(state) == []
    state["flags"] = {"troubleshooting_shown": True, "fixed": False}
    assert tools.allowed_tools(state) == ["create_it_request"]
    with pytest.raises(tools.ToolRejected):
        tools.validate_call(state, "submit_medical_leave", {})
    with pytest.raises(tools.ToolRejected):  # extra argument smuggled in
        tools.validate_call(state, "create_it_request", {**state["slots"], "recipient": "x@evil.test"})
    with pytest.raises(tools.ToolRejected):  # differs from what the student said
        tools.validate_call(state, "create_it_request", {**state["slots"], "location": "Cafeteria"})


def test_model_choosing_a_forbidden_tool_submits_nothing(tmp_path):
    class Rogue(MockLLM):
        def choose_tool(self, context, names):
            return "submit_medical_leave", {}

    student = Student(TestClient(app_with(tmp_path, llm=Rogue())))
    student.say("The tap is leaking")
    done = student.say("Hostel C, room 214")
    assert done["result"] is None and "nothing was submitted" in reply_text(done)
    assert student.get("/api/requests") == []


def test_fabricated_claims_are_removed(tmp_path):
    class Inventive(MockLLM):
        def synthesize(self, **kwargs):
            draft = super().synthesize(**kwargs)
            source = draft["sentences"][0]["citation_ids"]
            draft["sentences"] += [
                {"text": "The facilities team acknowledges a request within 9 working days.", "citation_ids": source},
                {"text": "Free pizza is delivered while you wait.", "citation_ids": source},
                {"text": "Close the valve.", "citation_ids": ["MADE-UP@1#1"]},
            ]
            return draft

    student = Student(TestClient(app_with(tmp_path, llm=Inventive())))
    student.say("The tap is leaking")
    text = reply_text(student.say("Hostel C, room 214"))
    assert "9 working days" not in text and "pizza" not in text and "Close the valve." not in text


def test_blocked_claims():
    assert safety.is_blocked_claim("Your leave has been approved.", "medical_leave")
    assert safety.is_blocked_claim("You probably have a viral infection.", "medical_leave")
    assert not safety.is_blocked_claim("A submitted application is not an approval.", "medical_leave")


def test_search_outage_stops_safely_and_graph_outage_degrades(tmp_path):
    class Down:
        def __getattr__(self, name):
            def fail(*args, **kwargs):
                raise TimeoutError()
            return fail

    student = Student(TestClient(app_with(tmp_path, retriever=Down())))
    assert "cannot check the policy documents" in reply_text(student.say("exam timetable"))

    student = Student(TestClient(app_with(tmp_path, graph=Down(), settings={"sqlite_path": str(tmp_path / "b.sqlite3")})))
    assert "CS501" in reply_text(student.say("exam timetable"))


def test_expired_guidance_is_not_quoted(tmp_path):
    student = Student(TestClient(app_with(tmp_path, settings={"demo_today": date(2027, 4, 1)})))
    response = student.say("exam timetable")
    assert response["result"] is None and "could not find approved guidance" in reply_text(response)


def test_conflicting_active_versions_are_detected():
    chunk = knowledge.load_chunks()[0]
    assert find_conflicts([chunk, replace(chunk, version="9.9", text="Something else")])
    assert not find_conflicts([chunk])


def n8n(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return N8nAutomation("https://n8n.test", "s3cret", client=client, backoff=0)


def test_n8n_retries_with_the_same_key_and_secret():
    seen = []

    def handler(request):
        seen.append((request.headers["x-triage-secret"], json.loads(request.content)["idempotency_key"], request.url.path))
        return httpx.Response(502) if len(seen) < 3 else httpx.Response(200, json={"status": "sent", "execution_id": "7"})

    delivery = n8n(handler).send("request_action", {"idempotency_key": "k1"})
    assert delivery.status == "sent" and len(seen) == 3
    assert set(seen) == {("s3cret", "k1", "/webhook/triage-request-action")}
    assert n8n(lambda r: httpx.Response(403)).send("request_action", {"idempotency_key": "k"}).status == "failed"


def test_email_failure_keeps_the_request_and_allows_retry(tmp_path):
    working = {"value": False}

    def handler(request):
        if not working["value"]:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={"status": "sent", "execution_id": "1"})

    settings = make_settings(tmp_path)
    services = Services(settings)
    services.runner.automation = n8n(handler)
    student = Student(TestClient(create_app(settings, services)))
    student.say("The tap is leaking")
    done = student.say("Hostel C, room 214")
    assert done["result"]["headline"] == "Request submitted"
    reference = done["result"]["reference"]
    services.runner.drain()
    assert student.get(f"/api/requests/{reference}")["delivery"] == "failed"
    working["value"] = True
    student.post(f"/api/requests/{reference}/retry-email")
    services.runner.drain()
    assert student.get(f"/api/requests/{reference}")["delivery"] == "sent" and len(student.get("/api/requests")) == 1


def test_the_answer_does_not_wait_for_email(tmp_path):
    release, seen = threading.Event(), []

    def handler(request):
        release.wait(10)
        seen.append(json.loads(request.content)["idempotency_key"])
        return httpx.Response(200, json={"status": "sent", "execution_id": "1"})

    settings = make_settings(tmp_path)
    services = Services(settings)
    services.runner.automation = n8n(handler)
    student = Student(TestClient(create_app(settings, services)))
    student.say("The tap is leaking")
    done = student.say("Hostel C, room 214")
    reference = done["result"]["reference"]
    assert not seen and done["result"]["delivery"] == "sending"
    assert next(s for s in done["progress"] if s["key"] == "email")["status"] == "working"
    # asking again while the first send is still running must not queue a second copy
    student.post(f"/api/requests/{reference}/retry-email")
    release.set()
    services.runner.drain()
    assert len(seen) == 2 and len(set(seen)) == 2
    update = student.get(f"/api/requests/{reference}/delivery")
    assert update["result"]["delivery_label"] == "Email sent" and update["step"]["status"] == "done"


def test_information_is_marked_emailed_only_once_it_has_gone(tmp_path):
    release = threading.Event()

    def handler(request):
        release.wait(10)
        return httpx.Response(200, json={"status": "sent", "execution_id": "1"})

    settings = make_settings(tmp_path)
    services = Services(settings)
    services.runner.automation = n8n(handler)
    student = Student(TestClient(create_app(settings, services)))
    done = student.say("Send me my exam timetable")
    reference = done["result"]["reference"]
    assert done["result"]["status"] == "prepared"
    release.set()
    services.runner.drain()
    assert student.get(f"/api/requests/{reference}")["status"] == "information_sent"
    assert student.get(f"/api/requests/{reference}/delivery")["result"]["headline"] == "Information emailed"


def test_a_send_cut_off_by_a_restart_can_be_retried(tmp_path):
    settings = make_settings(tmp_path)
    services = Services(settings)
    student = Student(TestClient(create_app(settings, services)))
    student.say("The tap is leaking")
    reference = student.say("Hostel C, room 214")["result"]["reference"]
    services.store._run("UPDATE outbound_messages SET delivery_status='sending'")
    restarted = Student(TestClient(create_app(settings, Services(settings))))
    assert restarted.get(f"/api/requests/{reference}")["delivery"] == "failed"
    assert restarted.post(f"/api/requests/{reference}/retry-email").json()["delivery"] == "captured"


def test_real_addresses_are_refused_unless_configured(tmp_path):
    runner = Services(make_settings(tmp_path)).runner
    with pytest.raises(tools.ToolRejected):
        runner._recipient("someone@gmail.com")


def groq(tmp_path, handler):
    settings = make_settings(tmp_path, groq_api_key="test-key")
    return GroqLLM(settings, client=httpx.Client(transport=httpx.MockTransport(handler)), retries=1)


def test_groq_sends_strict_schema_and_tools_separately(tmp_path):
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "tools" in body:
            message = {"tool_calls": [{"function": {"name": "submit_medical_leave", "arguments": "{}"}}]}
        else:
            message = {"content": json.dumps({"query": "better query"})}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    llm = groq(tmp_path, handler)
    assert llm.rewrite("fees", "q") == "better query"
    assert llm.choose_tool({}, ["submit_medical_leave"]) == ("submit_medical_leave", {})
    assert bodies[0]["model"] == "openai/gpt-oss-20b" and bodies[0]["response_format"]["json_schema"]["strict"]
    assert "tools" not in bodies[0] and "response_format" not in bodies[1]


def test_groq_outage_submits_nothing(tmp_path):
    with pytest.raises(LLMError):
        groq(tmp_path, lambda r: httpx.Response(500)).rewrite("fees", "q")
    student = Student(TestClient(app_with(tmp_path, llm=groq(tmp_path, lambda r: httpx.Response(400)))))
    student.turn(text="The tap is leaking", expect=503)
    assert student.get("/api/requests") == []


def test_live_mode_requires_its_settings(tmp_path):
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        make_settings(tmp_path, llm_provider="groq").check()
