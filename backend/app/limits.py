"""Limits on student messages, the requests that spend model and search quota.

Counts are held in memory: they start again when the server restarts and are not shared between copies of it.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque

MINUTE, DAY = 60, 24 * 3600
TOO_FAST = "You're sending messages too quickly. Nothing was submitted. Please wait a minute and try again."
DAY_FULL = "This demo has reached its message limit for the day. Nothing was submitted. Please try again later."


def _drop_until(times: deque, cutoff: float) -> None:
    while times and times[0] <= cutoff:
        times.popleft()


class TurnLimiter:
    """So many messages a minute from one address, and so many a day from everyone together."""

    def __init__(self, per_minute: int, per_day: int, clock=time.monotonic):
        self.per_minute, self.per_day, self.clock = per_minute, per_day, clock
        self._clients: dict[str, deque] = {}
        self._day: deque = deque()
        self._lock = threading.Lock()

    def take(self, client: str) -> tuple[int, str] | None:
        """Count one message. None if it may go ahead, else (seconds to wait, what to tell the student).

        A limit of 0 is off. Refused messages are not counted.
        """
        with self._lock:
            now = self.clock()
            _drop_until(self._day, now - DAY)
            if self.per_day and len(self._day) >= self.per_day:
                return math.ceil(self._day[0] + DAY - now), DAY_FULL
            for quiet in [k for k, times in self._clients.items() if times[-1] <= now - MINUTE]:
                del self._clients[quiet]
            recent = self._clients.get(client, deque())
            _drop_until(recent, now - MINUTE)
            if self.per_minute and len(recent) >= self.per_minute:
                return math.ceil(recent[0] + MINUTE - now), TOO_FAST
            recent.append(now)
            self._clients[client] = recent
            self._day.append(now)
            return None
