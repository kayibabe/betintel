"""Settlement tests: legs, tickets, bankroll ledger."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import select

from app.models import (
    BankrollLedger,
    Competition,
    Fixture,
    Selection,
    Team,
    Ticket,
    TicketLeg,
)
from app.services.markets import LOST, WON
from app.services.settlement import settle_fixture

DAY = date(2026, 12, 21)


def _fixture(db, home_goals=None, away_goals=None, status="SCHEDULED"):
    competition = Competition(name="League")
    home = Team(name="Home")
    away = Team(name="Away")
    db.add_all([competition, home, away])
    db.flush()
    fixture = Fixture(
        competition_id=competition.id,
        home_team_id=home.id,
        away_team_id=away.id,
        kickoff_at=datetime(2026, 12, 21, 12, tzinfo=timezone.utc),
        status=status,
        home_goals=home_goals,
        away_goals=away_goals,
    )
    db.add(fixture)
    db.flush()
    return fixture


def _ticket_with_leg(db, fixture, market="over_1_5", price=1.8, probability=0.7):
    selection = Selection(
        fixture_id=fixture.id,
        selection_date=DAY,
        market=market,
        market_label=market,
        raw_probability=probability,
        calibrated_probability=probability,
        bookmaker_odds=price,
        fair_odds=1 / probability,
        implied_probability=1 / price,
        edge=0.1,
        expected_value=0.2,
        tier="A",
        status="QUALIFIED",
    )
    db.add(selection)
    db.flush()
    ticket = Ticket(
        band="LOW",
        band_label="3.00-5.00",
        ticket_date=DAY,
        combined_odds=price,
        ticket_probability=probability,
        expected_value=0.2,
        stake=2.0,
        status="PENDING",
        legs_count=1,
    )
    db.add(ticket)
    db.flush()
    db.add(
        TicketLeg(
            ticket_id=ticket.id,
            selection_id=selection.id,
            fixture_id=fixture.id,
            market=market,
            market_label=market,
            fixture_label="Home vs Away",
            price=price,
            probability=probability,
        )
    )
    db.commit()
    return ticket


def test_winning_fixture_settles_selection_and_ticket(db):
    fixture = _fixture(db, home_goals=2, away_goals=1, status="FINISHED")
    ticket = _ticket_with_leg(db, fixture)
    result = settle_fixture(db, fixture)
    assert result["settled"] is True
    assert ticket.status == WON
    assert ticket.profit == (2.0 * 1.8) - 2.0
    ledger = db.execute(select(BankrollLedger)).scalars().all()
    assert len(ledger) == 1
    assert ledger[0].profit == ticket.profit


def test_losing_fixture_settles_ticket_as_lost(db):
    fixture = _fixture(db, home_goals=0, away_goals=0, status="FINISHED")
    ticket = _ticket_with_leg(db, fixture)
    settle_fixture(db, fixture)
    assert ticket.status == LOST
    assert ticket.profit == -2.0


def test_unfinished_fixture_is_not_settled(db):
    fixture = _fixture(db)
    ticket = _ticket_with_leg(db, fixture)
    result = settle_fixture(db, fixture)
    assert result["settled"] is False
    assert ticket.status == "PENDING"
