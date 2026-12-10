"""Email automation: a local outbox in mock mode, n8n webhooks in live mode."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import httpx

log = logging.getLogger("triage.automation")

WEBHOOKS = {
    "request_action": "triage-request-action",
    "student_notification": "triage-student-notification",
    "status_followup": "triage-status-followup",
}


@dataclass
class Delivery:
    status: str  # sent | captured | failed
    execution_id: str = ""


class MockAutomation:
    """Nothing leaves the machine. The stored payload is the demo outbox."""

    background = False  # instant, so the outbox is ready with the answer

    def send(self, workflow: str, payload: dict) -> Delivery:
        return Delivery("captured", f"mock-{payload['idempotency_key'][:12]}")


class N8nAutomation:
    background = True  # a send can take seconds; the student should not wait for it

    def __init__(self, base_url: str, secret: str, timeout: float = 30.0, retries: int = 2,
                 client: httpx.Client | None = None, backoff: float = 0.5):
        self.base_url = base_url.rstrip("/")
        self.secret = secret
        self.retries = retries
        self.backoff = backoff
        self.client = client or httpx.Client(timeout=timeout)

    def send(self, workflow: str, payload: dict) -> Delivery:
        url = f"{self.base_url}/webhook/{WEBHOOKS[workflow]}"
        for attempt in range(self.retries + 1):
            try:
                # Every retry carries the same idempotency key, so n8n sends at most once.
                response = self.client.post(url, json=payload, headers={"X-Triage-Secret": self.secret})
                if response.status_code < 500:
                    body = response.json() if response.is_success else {}
                    if body.get("status") in ("sent", "duplicate"):
                        return Delivery("sent", str(body.get("execution_id", "")))
                    log.warning("n8n workflow=%s rejected status_code=%s", workflow, response.status_code)
                    return Delivery("failed")
                log.warning("n8n workflow=%s server_error=%s attempt=%s", workflow, response.status_code, attempt + 1)
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("n8n workflow=%s error=%s attempt=%s", workflow, type(exc).__name__, attempt + 1)
            if attempt < self.retries:
                time.sleep(self.backoff * (attempt + 1))
        return Delivery("failed")
