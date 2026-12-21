"""Accumulator centre tests: bands, diversity, probability, NO BET."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.models import Competition, Fixture, Selection, Team, Ticket
from app.services.accumulator import band_specs, generate_daily_tickets

DAY = date(2026, 12, 21)


def _seed(db, count: int = 6, price: float = 1.7, probability: float = 0.8):
    competitions = [Competition(name=f"Test League {i}") for i in range(3)]
    home = Team(name="Home FC")
    away = Team(name="Away FC")
    db.add_all([*competitions, home, away])
    db.flush()
    for index in range(count):
        fixture = Fixture(
            competition_id=competitions[index % len(competitions)].id,
            home_team_id=home.id,
            away_team_id=away.id,
            kickoff_at=datetime(2026, 12, 21, 12, tzinfo=timezone.utc) + timedelta(hours=index),
            status="SCHEDULED",
        )
        db.add(fixture)
        db.flush()
        db.add(
            Selection(
                fixture_id=fixture.id,
                selection_date=DAY,
                market="over_1_5",
                market_label="Over 1.5 goals",
                raw_probability=probability,
                calibrated_probability=probability,
                bookmaker_odds=price,
                fair_odds=1 / probability,
                implied_probability=1 / price,
                edge=probability - 1 / price,
                expected_value=probability * price - 1,
                tier="A",
                status="QUALIFIED",
                historical_sample=300,
                reliability=1.0,
                data_quality=0.9,
            )
        )
    db.commit()


def test_bands_are_the_requested_three(db):
    specs = band_specs()
    assert [(s.min_odds, s.max_odds) for s in specs] == [(3.0, 5.0), (5.0, 10.0), (10.0, None)]


def test_generates_tickets_inside_each_band(db):
    _seed(db)
    result = generate_daily_tickets(db, DAY)
    assert result["generated"] >= 2
    tickets = db.execute(select(Ticket).where(Ticket.ticket_date == DAY)).scalars().all()
    specs = {spec.code: spec for spec in band_specs()}
    for ticket in tickets:
        spec = specs[ticket.band]
        assert ticket.combined_odds >= spec.min_odds
        if spec.max_odds is not None:
            assert ticket.combined_odds <= spec.max_odds
        max_legs = 8 if ticket.band == "HIGH" else 5
        assert 3 <= ticket.legs_count <= max_legs
        fixture_ids = [leg.fixture_id for leg in ticket.legs]
        assert len(fixture_ids) == len(set(fixture_ids)), "duplicate fixture in one ticket"
        product = 1.0
        for leg in ticket.legs:
            product *= leg.probability
        assert ticket.ticket_probability <= product + 1e-9
        assert ticket.ticket_probability > 0


def test_no_bet_when_no_qualified_selections(db):
    result = generate_daily_tickets(db, DAY)
    assert result["generated"] == 0
    assert result["no_bet"] is True


def test_does_not_duplicate_tickets_for_a_day(db):
    _seed(db)
    first = generate_daily_tickets(db, DAY)
    second = generate_daily_tickets(db, DAY)
    assert second["generated"] == 0
    assert first["generated"] >= 2
