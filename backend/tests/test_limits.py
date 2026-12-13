"""Message limits that protect the model and search quotas."""
from fastapi.testclient import TestClient

from conftest import Student, make_settings, reply_text
from app.limits import DAY, DAY_FULL, TOO_FAST, TurnLimiter
from app.main import create_app


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_a_minute_limit_applies_to_each_address_and_lifts_again():
    clock = Clock()
    limiter = TurnLimiter(per_minute=2, per_day=0, clock=clock)
    assert limiter.take("a") is None and limiter.take("a") is None
    clock.now += 20
    assert limiter.take("a") == (40, TOO_FAST)
    assert limiter.take("b") is None
    clock.now += 40
    assert limiter.take("a") is None


def test_a_day_limit_covers_everyone_and_refusals_are_not_counted():
    clock = Clock()
    limiter = TurnLimiter(per_minute=1, per_day=2, clock=clock)
    assert limiter.take("a") is None
    assert limiter.take("a") == (60, TOO_FAST)  # refused, so it must not use up the day
    assert limiter.take("b") is None
    assert limiter.take("c") == (DAY, DAY_FULL)
    clock.now += DAY
    assert limiter.take("c") is None


def test_zero_turns_both_limits_off():
    limiter = TurnLimiter(per_minute=0, per_day=0)
    assert all(limiter.take("a") is None for _ in range(500))


def test_the_api_refuses_politely_and_runs_nothing(tmp_path):
    student = Student(TestClient(create_app(make_settings(tmp_path, rate_limit_per_minute=1))))
    student.say("What time do the hostel gates close?")
    response = student.client.post(f"/api/conversations/{student.cid}/turns", headers=student.headers,
                                   json={"type": "message", "client_turn_id": "a-second-turn",
                                         "text": "The fan in room 214 of Hostel C is not working, report it."})
    assert response.status_code == 429
    assert response.json()["detail"] == TOO_FAST and int(response.headers["retry-after"]) > 0
    assert student.get("/api/requests") == []
    assert student.get("/api/overview")["exams"]  # only messages are limited


def test_an_urgent_message_is_never_held_back(tmp_path):
    student = Student(TestClient(create_app(make_settings(tmp_path, rate_limit_per_minute=1, rate_limit_per_day=1))))
    student.say("What time do the hostel gates close?")
    response = student.say("I have chest pain and I can't breathe")
    assert "emergency services" in reply_text(response)
