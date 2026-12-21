"""End-to-end smoke test: demo universe -> pipeline -> accumulators -> settlement."""

from __future__ import annotations

from sqlalchemy import select

from app.models import Selection, Ticket
from app.services.accumulator import generate_daily_tickets
from app.services.demo import seed_demo, simulate_results
from app.services.selection import run_daily_pipeline


def test_demo_pipeline_runs_end_to_end(db):
    seeded = seed_demo(
        db,
        seed=7,
        history_days=120,
        history_matches=200,
        selection_days=60,
        today_fixtures=6,
    )
    assert seeded["seeded"] is True

    summary = run_daily_pipeline(db)
    assert summary["fixtures"] >= 1
    assert summary["markets_evaluated"] >= 1

    selections = db.execute(select(Selection)).scalars().all()
    assert len(selections) >= 1

    generate_daily_tickets(db)
    tickets = db.execute(select(Ticket)).scalars().all()
    # Tickets may legitimately be zero if nothing validated; if present they must be trackable.
    for ticket in tickets:
        assert ticket.status in ("PENDING", "WON", "LOST", "VOID")
        assert ticket.legs_count >= 3

    simulated = simulate_results(db, seed=11)
    assert simulated["fixtures_finished"] >= 1
