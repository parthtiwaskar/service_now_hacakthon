"""System of record. One SQL implementation for SQLite (mock) and Supabase Postgres (live)."""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import ROOT

log = logging.getLogger("triage")

MIGRATION = ROOT / "supabase" / "migrations" / "0001_init.sql"
# Opening a connection to a distant database takes about a second, so Postgres connections are reused.
MAX_IDLE_CONNECTIONS = 4
CHECK_AFTER_IDLE_SECONDS = 30


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return str(uuid.uuid4())


class SqlStore:
    def __init__(self, *, sqlite_path: str = "", postgres_url: str = ""):
        self.sqlite_path = sqlite_path
        self.postgres_url = postgres_url
        self._idle: list[tuple[float, object]] = []  # (last used, Postgres connection)
        self._idle_lock = threading.Lock()
        # Postgres only: step logs are written behind the answer, in order, so students do not wait for them.
        self._audit_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="audit") if postgres_url else None
        if sqlite_path:
            Path(sqlite_path).parent.mkdir(parents=True, exist_ok=True)
            script = MIGRATION.read_text(encoding="utf-8")
            # Row level security statements are Postgres only.
            script = "\n".join(l for l in script.splitlines() if "ROW LEVEL SECURITY" not in l.upper())
            conn = sqlite3.connect(sqlite_path)
            try:
                conn.executescript(script)
            finally:
                conn.close()

    @contextmanager
    def _connect(self):
        if self.sqlite_path:
            conn = sqlite3.connect(self.sqlite_path, timeout=8)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()
            return
        conn = self._borrow()
        try:
            yield conn
        except BaseException:
            conn.close()  # never reuse a connection that has just failed
            self._close_idle()  # the others may be dead for the same reason
            raise
        self._give_back(conn)

    def _open(self):
        import psycopg
        from psycopg.rows import dict_row

        for attempt in range(3):  # only connecting is retried; statements are never replayed
            try:
                # autocommit: each statement is its own transaction, in one round trip
                return psycopg.connect(self.postgres_url, connect_timeout=8, row_factory=dict_row,
                                       prepare_threshold=None, client_encoding="utf8", autocommit=True)
            except psycopg.OperationalError:
                if attempt == 2:
                    raise
                time.sleep(0.5 * (attempt + 1))

    def _borrow(self):
        """A kept connection if one still works, otherwise a new one."""
        while True:
            with self._idle_lock:
                if not self._idle:
                    return self._open()
                since, conn = self._idle.pop()
            if time.monotonic() - since < CHECK_AFTER_IDLE_SECONDS:
                return conn
            try:  # the server may have dropped it while it sat unused
                conn.execute("SELECT 1")
                return conn
            except Exception:
                conn.close()

    def _give_back(self, conn) -> None:
        with self._idle_lock:
            if len(self._idle) < MAX_IDLE_CONNECTIONS:
                self._idle.append((time.monotonic(), conn))
                return
        conn.close()

    def _close_idle(self) -> None:
        with self._idle_lock:
            idle, self._idle = self._idle, []
        for _, conn in idle:
            conn.close()

    def _run(self, sql: str, params: tuple = ()) -> list[dict]:
        if not self.sqlite_path:
            sql = sql.replace("?", "%s")
        with self._connect() as conn:
            cursor = conn.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()] if cursor.description else []

    def _one(self, sql: str, params: tuple = ()) -> dict | None:
        rows = self._run(sql, params)
        return rows[0] if rows else None

    # ---- reference data
    def upsert_student(self, s: dict) -> None:
        self._run(
            "INSERT INTO students (id, name, email, programme, semester, hostel, room) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT (id) DO UPDATE SET name=excluded.name, email=excluded.email, programme=excluded.programme, "
            "semester=excluded.semester, hostel=excluded.hostel, room=excluded.room",
            (s["id"], s["name"], s["email"], s["programme"], s["semester"], s["hostel"], s["room"]),
        )

    def upsert_department(self, d: dict) -> None:
        self._run(
            "INSERT INTO departments (id, name, category, inbox_key) VALUES (?,?,?,?) "
            "ON CONFLICT (id) DO UPDATE SET name=excluded.name, category=excluded.category, inbox_key=excluded.inbox_key",
            (d["id"], d["name"], d["category"], d["id"]),
        )

    # ---- conversations and turns
    def create_conversation(self, student_id: str) -> str:
        cid = new_id()
        self._run(
            "INSERT INTO conversations (id, student_id, category, phase, state_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            (cid, student_id, None, "new", "{}", now(), now()),
        )
        return cid

    def get_conversation(self, cid: str) -> dict | None:
        row = self._one("SELECT * FROM conversations WHERE id=?", (cid,))
        if row:
            row["state"] = json.loads(row.pop("state_json"))
        return row

    def save_conversation(self, cid: str, state: dict) -> None:
        self._run(
            "UPDATE conversations SET category=?, phase=?, state_json=?, updated_at=? WHERE id=?",
            (state.get("category"), state.get("phase", "new"), json.dumps(state), now(), cid),
        )

    def get_turn(self, cid: str, client_turn_id: str) -> dict | None:
        row = self._one("SELECT response_json FROM turns WHERE conversation_id=? AND client_turn_id=?", (cid, client_turn_id))
        return json.loads(row["response_json"]) if row else None

    def save_turn(self, cid: str, client_turn_id: str, response: dict) -> None:
        self._run(
            "INSERT INTO turns (conversation_id, client_turn_id, response_json, created_at) VALUES (?,?,?,?) "
            "ON CONFLICT (conversation_id, client_turn_id) DO NOTHING",
            (cid, client_turn_id, json.dumps(response), now()),
        )

    # ---- requests
    def next_reference(self, prefix: str, year: int) -> str:
        row = self._one(
            "INSERT INTO counters (name, value) VALUES (?, 1) "
            "ON CONFLICT (name) DO UPDATE SET value = counters.value + 1 RETURNING value",
            (f"{prefix}-{year}",),
        )
        return f"DEMO-{prefix}-{year}-{row['value']:04d}"

    def create_request(self, *, idempotency_key: str, reference_prefix: str, year: int, student_id: str,
                       conversation_id: str | None, kind: str, category: str, department_id: str,
                       status: str, details: dict) -> tuple[dict, bool]:
        """Returns (request, created). The unique key makes retries harmless."""
        existing = self._request_by_key(idempotency_key)
        if existing:
            return existing, False
        rid = new_id()
        self._run(
            "INSERT INTO requests (id, reference, student_id, conversation_id, kind, category, department_id, status, "
            "details, idempotency_key, simulated, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?) "
            "ON CONFLICT (idempotency_key) DO NOTHING",
            (rid, self.next_reference(reference_prefix, year), student_id, conversation_id, kind, category,
             department_id, status, json.dumps(details), idempotency_key, now(), now()),
        )
        request = self._request_by_key(idempotency_key)
        created = request["id"] == rid
        if created:
            self.add_event(rid, status, "student")
        return request, created

    def _hydrate(self, row: dict | None) -> dict | None:
        if row:
            row["details"] = json.loads(row["details"])
        return row

    def _request_by_key(self, key: str) -> dict | None:
        return self._hydrate(self._one("SELECT * FROM requests WHERE idempotency_key=?", (key,)))

    def get_request(self, reference: str, student_id: str) -> dict | None:
        return self._hydrate(self._one("SELECT * FROM requests WHERE reference=? AND student_id=?", (reference, student_id)))

    def list_requests(self, student_id: str) -> list[dict]:
        rows = self._run("SELECT * FROM requests WHERE student_id=? ORDER BY created_at DESC, reference DESC", (student_id,))
        return [self._hydrate(r) for r in rows]

    def set_status(self, request_id: str, expected: str, status: str, actor: str) -> bool:
        """Compare-and-set so a double click advances only one step."""
        row = self._one(
            "UPDATE requests SET status=?, updated_at=? WHERE id=? AND status=? RETURNING id",
            (status, now(), request_id, expected),
        )
        if row:
            self.add_event(request_id, status, actor)
        return bool(row)

    def add_event(self, request_id: str, status: str, actor: str) -> None:
        count = self._one("SELECT COUNT(*) AS n FROM request_events WHERE request_id=?", (request_id,))["n"]
        self._run(
            "INSERT INTO request_events (id, request_id, seq, status, actor, created_at) VALUES (?,?,?,?,?,?)",
            (new_id(), request_id, count + 1, status, actor, now()),
        )

    def events(self, request_id: str) -> list[dict]:
        return self._run("SELECT status, actor, created_at FROM request_events WHERE request_id=? ORDER BY seq", (request_id,))

    # ---- outbound email
    def ensure_message(self, *, idempotency_key: str, request_id: str, recipient_role: str, template: str, payload: dict) -> dict:
        self._run(
            "INSERT INTO outbound_messages (id, request_id, recipient_role, template, payload_json, delivery_status, "
            "idempotency_key, attempts, created_at, updated_at) VALUES (?,?,?,?,?,'pending',?,0,?,?) "
            "ON CONFLICT (idempotency_key) DO NOTHING",
            (new_id(), request_id, recipient_role, template, json.dumps(payload), idempotency_key, now(), now()),
        )
        row = self._one("SELECT * FROM outbound_messages WHERE idempotency_key=?", (idempotency_key,))
        row["payload"] = json.loads(row.pop("payload_json"))
        return row

    def claim_message(self, message_id: str) -> bool:
        return bool(self._one(
            "UPDATE outbound_messages SET delivery_status='sending', attempts=attempts+1, updated_at=? "
            "WHERE id=? AND delivery_status IN ('pending','failed') RETURNING id",
            (now(), message_id),
        ))

    def release_unfinished_messages(self) -> None:
        """Mark sends cut off by a restart as failed, so they can be retried with the same key."""
        self._run("UPDATE outbound_messages SET delivery_status='failed', updated_at=? WHERE delivery_status='sending'", (now(),))

    def finish_message(self, message_id: str, status: str, execution_id: str) -> None:
        self._run(
            "UPDATE outbound_messages SET delivery_status=?, provider_execution_id=?, updated_at=? WHERE id=?",
            (status, execution_id, now(), message_id),
        )

    def messages(self, request_id: str) -> list[dict]:
        rows = self._run("SELECT * FROM outbound_messages WHERE request_id=? ORDER BY created_at, recipient_role", (request_id,))
        for row in rows:
            row["payload"] = json.loads(row.pop("payload_json"))
        return rows

    def student_messages(self, student_id: str, limit: int = 40) -> list[dict]:
        """This student's emails, newest first, in one query."""
        rows = self._run(
            "SELECT m.*, r.reference, r.category FROM outbound_messages m JOIN requests r ON r.id = m.request_id "
            "WHERE r.student_id=? ORDER BY m.created_at DESC, m.recipient_role LIMIT ?",
            (student_id, limit),
        )
        for row in rows:
            row["payload"] = json.loads(row.pop("payload_json"))
        return rows

    # ---- audit
    def audit(self, *, conversation_id: str, request_id: str, step: str, source_ids: list[str] | None = None,
              tool: str = "", outcome: str = "ok", duration_ms: int = 0) -> None:
        row = (new_id(), request_id, conversation_id, step, ",".join(source_ids or []), tool, outcome, duration_ms, now())
        if self._audit_writer:
            self._audit_writer.submit(self._write_audit_behind, row)
        else:
            self._write_audit(row)

    def _write_audit(self, row: tuple) -> None:
        self._run(
            "INSERT INTO audit_events (id, request_id, conversation_id, step, source_ids, tool, outcome, duration_ms, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            row,
        )

    def _write_audit_behind(self, row: tuple) -> None:
        try:
            self._write_audit(row)
        except Exception as exc:  # a lost log line must not break a student's request
            log.warning("audit not written step=%s error=%s", row[3], type(exc).__name__)

    def audit_trail(self, conversation_id: str) -> list[dict]:
        if self._audit_writer:
            self._audit_writer.submit(lambda: None).result()  # let queued rows land first
        return self._run("SELECT * FROM audit_events WHERE conversation_id=?", (conversation_id,))
