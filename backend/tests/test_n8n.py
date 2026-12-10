"""Checks the exported workflows and runs their Code nodes with Node against real backend payloads."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import Student, make_settings
from app.main import create_app
from app.services import Services

N8N = Path(__file__).resolve().parents[2] / "n8n"
FILES = ["request-action.json", "student-notification.json", "status-followup.json"]


def load(name):
    return json.loads((N8N / name).read_text())


@pytest.mark.parametrize("name", FILES)
def test_export_is_wired_and_holds_no_credentials(name):
    flow = load(name)
    names = {n["name"] for n in flow["nodes"]}
    for source, outputs in flow["connections"].items():
        assert source in names
        assert all(link["node"] in names for branch in outputs["main"] for link in branch)
    assert all("credentials" not in n for n in flow["nodes"])
    assert flow["nodes"][0]["parameters"]["authentication"] == "headerAuth" and flow["active"] is False


def run_code(flow, node, body, ledger):
    code = next(n for n in flow["nodes"] if n["name"] == node)["parameters"]["jsCode"]
    script = (
        "const data = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const $input = { first: () => ({ json: { body: data.body } }) };"
        "const $getWorkflowStaticData = () => data.ledger;"
        "const $execution = { id: 42 };"
        "const $ = () => ({ first: () => ({ json: data.body }) });"
        f"const out = (() => {{ {code} }})();"
        "console.log(JSON.stringify({ out: out[0].json, ledger: data.ledger }));"
    )
    done = subprocess.run(["node", "-e", script], input=json.dumps({"body": body, "ledger": ledger}),
                          capture_output=True, text=True, timeout=30)
    return json.loads(done.stdout) if done.returncode == 0 else {"error": done.stderr}


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_code_nodes_accept_backend_payloads_and_dedupe(tmp_path):
    services = Services(make_settings(tmp_path))
    student = Student(TestClient(create_app(services.settings, services)))
    student.say("The tap is leaking")
    reference = student.say("Hostel C, room 214")["result"]["reference"]
    student.post(f"/api/requests/{reference}/simulate-update")
    row = services.store.get_request(reference, "AIT-DEMO-001")
    payloads = {m["template"]: m["payload"] for m in services.store.messages(row["id"])}

    for filename, template, to in [
        ("request-action.json", "new_request", "facilities@demo.example"),
        ("student-notification.json", "receipt", "asha.verma@students.demo.example"),
        ("status-followup.json", "status", "asha.verma@students.demo.example"),
    ]:
        flow, payload = load(filename), payloads[template]
        first = run_code(flow, "Validate and check ledger", payload, {})
        assert first["out"]["to"] == to and first["out"]["duplicate"] is False
        again = run_code(flow, "Validate and check ledger", payload, {"sent": {payload["idempotency_key"]: "9"}})
        assert again["out"]["duplicate"] is True

    unsafe = {**payloads["receipt"], "recipient": "person@gmail.com"}
    assert "not a test address" in run_code(load("student-notification.json"), "Validate and check ledger", unsafe, {})["error"]
    recorded = run_code(load("request-action.json"), "Record key", {"key": "abc", "reference": reference}, {})
    assert recorded["ledger"]["sent"] == {"abc": "42"} and recorded["out"]["status"] == "sent"
