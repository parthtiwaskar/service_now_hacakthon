"""Seed synthetic records into the configured store (SQLite by default, Supabase if selected).

    python scripts/seed.py              # students and departments
    python scripts/seed.py --samples    # also some example requests for the tracker
    python scripts/seed.py --migrate    # Supabase only: create the tables first
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import domain, knowledge  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.store import MIGRATION, SqlStore  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--samples", action="store_true")
    parser.add_argument("--migrate", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    if settings.provider("store") == "supabase":
        if not settings.supabase_db_url:
            sys.exit("Set SUPABASE_DB_URL first.")
        store = SqlStore(postgres_url=settings.supabase_db_url)
        if args.migrate:
            import psycopg

            with psycopg.connect(settings.supabase_db_url, connect_timeout=8) as conn:
                conn.execute(MIGRATION.read_text(encoding="utf-8"))
            print("Applied migration.")
    else:
        store = SqlStore(sqlite_path=settings.sqlite_path)

    for student in knowledge.students().values():
        store.upsert_student(student)
    departments = knowledge.departments_by_category()
    for department in departments.values():
        store.upsert_department(department)
    print(f"Seeded {len(knowledge.students())} students and {len(departments)} departments.")

    if args.samples:
        for number, sample in enumerate(knowledge.sample_requests()):
            statuses = sample["statuses"]
            request, created = store.create_request(
                idempotency_key=f"seed-{number}",
                reference_prefix=domain.REFERENCE_PREFIX[sample["category"]],
                year=settings.today().year,
                student_id=sample["student_id"],
                conversation_id=None,
                kind=sample["kind"],
                category=sample["category"],
                department_id=departments[sample["category"]]["id"],
                status=statuses[0],
                details=sample["details"],
            )
            if created:
                for before, after in zip(statuses, statuses[1:]):
                    store.set_status(request["id"], before, after, "simulator")
                print(f"Added sample {request['reference']} for {sample['student_id']}")


if __name__ == "__main__":
    main()
