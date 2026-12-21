"""Run the daily selection pipeline for a date.

Usage (from backend/):
    python -m scripts.run_pipeline [YYYY-MM-DD]
"""

from __future__ import annotations

import sys
from datetime import date

from app.database import SessionLocal, init_db
from app.services.accumulator import generate_daily_tickets
from app.services.api_football import build_provider
from app.services.selection import run_daily_pipeline


def main(argv: list[str]) -> int:
    day = date.fromisoformat(argv[1]) if len(argv) > 1 else None
    init_db()
    db = SessionLocal()
    try:
        summary = run_daily_pipeline(db, day, provider=build_provider(db))
        print("Pipeline:", summary)
        print("Accumulators:", generate_daily_tickets(db, day))
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
