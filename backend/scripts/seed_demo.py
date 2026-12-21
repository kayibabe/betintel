"""Seed synthetic demo data and run one full daily cycle.

Usage (from backend/):
    python -m scripts.seed_demo
"""

from __future__ import annotations

import sys

from app.database import SessionLocal, init_db
from app.services.accumulator import generate_daily_tickets
from app.services.demo import seed_demo
from app.services.performance import dashboard_summary, ticket_performance
from app.services.selection import run_daily_pipeline


def main() -> int:
    init_db()
    db = SessionLocal()
    try:
        seeded = seed_demo(db)
        print("Demo seed:", seeded)
        if not seeded.get("seeded"):
            print("Nothing to seed; continuing with the existing demo universe.")
        pipeline = run_daily_pipeline(db)
        print("Pipeline:", pipeline)
        acca = generate_daily_tickets(db)
        print("Accumulators:", acca)
        print("Ticket performance:", ticket_performance(db))
        print("Summary:", dashboard_summary(db))
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
