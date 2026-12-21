"""Settlement: grade selections, accumulator legs and tickets from results.

Tickets are never deleted. A ticket is WON only if every leg won (void legs
refund their part), LOST as soon as one leg loses, and stays PENDING otherwise.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import cat_today
from app.models import BankrollLedger, Fixture, Selection, Ticket, TicketLeg, utcnow
from app.services.markets import LOST, PENDING, VOID, WON, get_market


def evaluate_selection(market_code: str, home_goals: int, away_goals: int) -> str:
    return get_market(market_code).outcome(home_goals, away_goals)


def _last_balance(db: Session) -> float:
    row = db.execute(
        select(BankrollLedger).order_by(BankrollLedger.id.desc()).limit(1)
    ).scalar_one_or_none()
    return float(row.balance) if row else 0.0


def settle_ticket(db: Session, ticket: Ticket) -> str:
    if ticket.status != PENDING:
        return ticket.status
    legs = ticket.legs
    if not legs:
        return ticket.status
    results = [leg.result for leg in legs]
    if any(result == LOST for result in results):
        ticket.status = LOST
        ticket.return_amount = 0.0
        ticket.profit = -ticket.stake
    elif all(result in (WON, VOID) for result in results) and any(result == WON for result in results):
        effective_odds = 1.0
        for leg in legs:
            if leg.result == WON:
                effective_odds *= leg.price
        ticket.status = WON
        ticket.return_amount = round(ticket.stake * effective_odds, 4)
        ticket.profit = round(ticket.return_amount - ticket.stake, 4)
    elif all(result == VOID for result in results):
        ticket.status = VOID
        ticket.return_amount = ticket.stake
        ticket.profit = 0.0
    else:
        return ticket.status

    ticket.settled_at = utcnow()
    if ticket.status in (WON, LOST, VOID):
        db.add(
            BankrollLedger(
                entry_date=ticket.ticket_date,
                ticket_id=ticket.id,
                stake=ticket.stake,
                profit=ticket.profit or 0.0,
                balance=round(_last_balance(db) + (ticket.profit or 0.0), 4),
                note=f"Ticket #{ticket.id} {ticket.band} {ticket.status}",
            )
        )
    return ticket.status


def settle_fixture(db: Session, fixture: Fixture, commit: bool = True) -> dict:
    if not fixture.is_finished:
        return {"fixture": fixture.id, "settled": False, "reason": "not finished"}
    home_goals, away_goals = int(fixture.home_goals), int(fixture.away_goals)

    selections = db.execute(
        select(Selection).where(Selection.fixture_id == fixture.id, Selection.result.is_(None))
    ).scalars().all()
    for selection in selections:
        selection.result = evaluate_selection(selection.market, home_goals, away_goals)

    legs = db.execute(
        select(TicketLeg).where(TicketLeg.fixture_id == fixture.id, TicketLeg.result.is_(None))
    ).scalars().all()
    ticket_ids: set[int] = set()
    for leg in legs:
        leg.result = evaluate_selection(leg.market, home_goals, away_goals)
        ticket_ids.add(leg.ticket_id)

    db.flush()
    settled = []
    for ticket_id in sorted(ticket_ids):
        ticket = db.get(Ticket, ticket_id)
        if ticket is not None:
            settle_ticket(db, ticket)
            settled.append({"ticket": ticket.id, "status": ticket.status})
    if commit:
        db.commit()
    else:
        db.flush()
    return {
        "fixture": fixture.id,
        "settled": True,
        "selections": len(selections),
        "legs": len(legs),
        "tickets": settled,
    }


def settle_day(db: Session, day: date | None = None) -> dict:
    day = day or cat_today()
    from app.config import cat_day_bounds_utc

    start, end = cat_day_bounds_utc(day)
    fixtures = db.execute(
        select(Fixture).where(
            Fixture.status == "FINISHED",
            Fixture.kickoff_at >= start.replace(tzinfo=None),
            Fixture.kickoff_at < end.replace(tzinfo=None),
        )
    ).scalars().all()
    summary = [settle_fixture(db, fixture) for fixture in fixtures]
    return {
        "date": day.isoformat(),
        "fixtures": len(summary),
        "tickets_settled": sum(len(s.get("tickets", [])) for s in summary),
    }


def settle_all_pending(db: Session) -> dict:
    fixtures = db.execute(select(Fixture).where(Fixture.status == "FINISHED")).scalars().all()
    count = 0
    for fixture in fixtures:
        result = settle_fixture(db, fixture, commit=False)
        if result.get("settled"):
            count += 1
    pending_tickets = db.execute(
        select(Ticket).where(Ticket.status == PENDING)
    ).scalars().all()
    for ticket in pending_tickets:
        settle_ticket(db, ticket)
    db.commit()
    return {"fixtures_checked": len(fixtures), "fixtures_settled": count, "pending_tickets": len(pending_tickets)}
