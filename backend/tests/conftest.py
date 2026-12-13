import sys
import uuid
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

TODAY = date(2026, 12, 10)


def make_settings(tmp_path, **overrides) -> Settings:
    values = dict(app_mode="mock", sqlite_path=str(tmp_path / "test.sqlite3"), session_secret="test-secret",
                  demo_today=TODAY, llm_provider="mock", retriever_provider="mock", graph_provider="mock",
                  store_provider="sqlite", automation_provider="mock", email_recipient_override="",
                  rate_limit_per_minute=0, rate_limit_per_day=0)  # tests that need the limits set them
    return Settings(_env_file=None, **(values | overrides))


class Student:
    """A small client that behaves like the web app."""

    def __init__(self, client: TestClient, persona: str = "AIT-DEMO-001"):
        self.client = client
        token = client.post("/api/session", json={"persona_id": persona}).json()["token"]
        self.headers = {"Authorization": f"Bearer {token}"}
        self.new_conversation()

    def new_conversation(self):
        self.cid = self.client.post("/api/conversations", headers=self.headers).json()["conversation_id"]

    def turn(self, kind: str = "message", turn_id: str = "", expect: int = 200, **body):
        response = self.client.post(f"/api/conversations/{self.cid}/turns", headers=self.headers,
                                    json={"type": kind, "client_turn_id": turn_id or uuid.uuid4().hex, **body})
        assert response.status_code == expect, response.text
        return response.json()

    def say(self, text: str):
        return self.turn(text=text)

    def get(self, path: str):
        return self.client.get(path, headers=self.headers).json()

    def post(self, path: str):
        return self.client.post(path, headers=self.headers)


def reply_text(response: dict) -> str:
    parts = []
    for block in response["reply"]["blocks"]:
        parts.append(block.get("text", ""))
        parts += [i["text"] for i in block.get("items", [])]
        parts += [" ".join(r) for r in block.get("rows", [])]
    return " ".join(parts)


@pytest.fixture
def app(tmp_path):
    return create_app(make_settings(tmp_path))


@pytest.fixture
def student(app):
    return Student(TestClient(app))
