"""Postgres connections are reused, a broken one is never handed out again, and step logs do not block."""
import threading

import psycopg
import pytest

from app import store as store_module
from app.store import SqlStore


class FakeConnection:
    def __init__(self):
        self.closed = self.fail = False

    def execute(self, sql, params=()):
        if self.fail:
            raise psycopg.OperationalError("gone")
        return type("Cursor", (), {"description": None})()

    def close(self):
        self.closed = True


def test_postgres_connections_are_reused_and_broken_ones_dropped(monkeypatch):
    opened = []
    monkeypatch.setattr(psycopg, "connect", lambda *args, **kwargs: opened.append(FakeConnection()) or opened[-1])
    db = SqlStore(postgres_url="postgresql://fake")

    db.release_unfinished_messages()
    db.release_unfinished_messages()
    assert len(opened) == 1

    opened[0].fail = True
    with pytest.raises(psycopg.OperationalError):  # a failed statement is reported, not replayed
        db.release_unfinished_messages()
    db.release_unfinished_messages()
    assert opened[0].closed and len(opened) == 2

    # one the server dropped while it sat unused is replaced without an error
    monkeypatch.setattr(store_module, "CHECK_AFTER_IDLE_SECONDS", 0)
    opened[1].fail = True
    db.release_unfinished_messages()
    assert opened[1].closed and len(opened) == 3


def test_step_logs_do_not_hold_up_a_postgres_request(monkeypatch):
    database_answers, written = threading.Event(), []

    class Slow(FakeConnection):
        def execute(self, sql, params=()):
            database_answers.wait(5)
            written.append(sql)
            return super().execute(sql, params)

    monkeypatch.setattr(psycopg, "connect", lambda *args, **kwargs: Slow())
    db = SqlStore(postgres_url="postgresql://fake")
    db.audit(conversation_id="c", request_id="r", step="coordinator/understand")
    assert not written  # returned although the database has not answered yet
    database_answers.set()
    db.audit_trail("c")
    assert written[0].startswith("INSERT INTO audit_events")
