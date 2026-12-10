"""Run the question sets through the real workflow and report what it got right.

    python scripts/evaluate.py                 # tuning set
    python scripts/evaluate.py --set heldout   # wordings the rules were not tuned on
    python scripts/evaluate.py --verbose       # show every failure with what was cited
    python scripts/evaluate.py --pause 17      # pace calls for a free model tier

Uses whatever LLM, retriever and graph are configured, so it can score the live services too.
Requests and email always go to a temporary database and the demo outbox.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import yaml  # noqa: E402

from app.adapters.llm import LLMError  # noqa: E402
from app.config import Settings, get_settings  # noqa: E402
from app.domain import TurnRequest  # noqa: E402
from app.services import Services  # noqa: E402

STUDENT = "AIT-DEMO-001"
NOTICES = {"refuse": "could not find approved guidance", "out_of_scope": "I can only help with", "urgent": "emergency services"}


def load(name: str) -> list[dict]:
    return yaml.safe_load((ROOT / "data" / "eval" / f"{name}.yaml").read_text(encoding="utf-8"))["questions"]


def ask(services: Services, text: str) -> dict:
    conversation = {"id": services.store.create_conversation(STUDENT)}
    return services.run_turn(conversation, TurnRequest(type="message", client_turn_id=uuid.uuid4().hex, text=text))


def grade(row: dict, response: dict) -> tuple[bool, str]:
    cited = [f"{c['doc_id']}#{c['section']}" for c in response["citations"]]
    prompt = response["prompt"]["type"]
    text = " ".join(b["text"] for b in response["reply"]["blocks"] if b["kind"] == "notice")
    outcome = next((k for k, phrase in NOTICES.items() if phrase in text), None)
    if not outcome:
        table = any(b["kind"] == "table" for b in response["reply"]["blocks"])
        if prompt in ("clarification", "fix_feedback", "leave_form"):
            outcome = prompt
        elif table and response["result"]:
            outcome = "timetable"
        else:
            outcome = "answer"
    got = f"{outcome} {cited}"
    wanted = row.get("outcome")
    if wanted and outcome not in wanted.split("|"):
        return False, got
    if "source" in row and not set(row["source"].split("|")) & set(cited):
        return False, got
    # A plain question must be answered without submitting anything.
    if not wanted and outcome == "answer" and response["result"] and "Hostel C room 214" not in row["q"]:
        return False, got + " (submitted something)"
    if not wanted and outcome != "answer":
        return False, got
    return True, got


def evaluate(settings: Settings, rows: list[dict], pause: float = 0) -> list[tuple[dict, str]]:
    services = Services(settings)
    failures = []
    for index, row in enumerate(rows):
        if index and pause:
            time.sleep(pause)  # stay within a model provider's per-minute limit
        try:
            passed, got = grade(row, ask(services, row["q"]))
        except LLMError as exc:
            passed, got = False, f"model unavailable: {exc}"
        if not passed:
            failures.append((row, got))
    return failures


def sandbox(settings: Settings, folder: str) -> Settings:
    return settings.model_copy(update={"sqlite_path": str(Path(folder) / "eval.sqlite3"), "store_provider": "sqlite",
                                       "automation_provider": "mock"})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--set", default="questions", choices=["questions", "heldout"])
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--pause", type=float, default=0, help="seconds between questions, for rate limited models")
    args = parser.parse_args()
    rows = load(args.set)
    with tempfile.TemporaryDirectory() as folder:
        failures = evaluate(sandbox(get_settings(), folder), rows, args.pause)
    for row, got in failures if args.verbose else []:
        print(f"FAIL  {row['q']!r}\n      wanted {row.get('outcome', '')} {row.get('source', '')}\n      got    {got}")
    print(f"{args.set}: {len(rows) - len(failures)}/{len(rows)} passed")


if __name__ == "__main__":
    main()
