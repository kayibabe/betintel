"""Daily accumulator centre.

Builds one ticket per odds band per day from validated (Tier A/B) selections:

    3.00 - 4.99   lower odds / lower risk
    5.00 - 9.99   medium odds / medium risk
    10.00 +       high odds / high risk

The risk labels are relative: even the lowest band loses often. Rules enforced:
validated legs only, one leg per fixture, league concentration cap, no stale
odds, exact generation-time odds recorded, and NO BET when nothing qualifies.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import cat_today, settings
from app.models import Fixture, Selection, Ticket, TicketLeg

# Extra haircut applied to the combined probability for each pair of legs that
# share a league: legs from one league are not fully independent.
_SAME_LEAGUE_HAIRCUT = 0.98
_MIN_TICKET_PROBABILITY = 0.005


@dataclass(frozen=True)
class BandSpec:
    code: str
    label: str
    min_odds: float
    max_odds: float | None


def band_specs() -> list[BandSpec]:
    codes = ["LOW", "MEDIUM", "HIGH"]
    labels = [
        "Lower odds - lower risk",
        "Medium odds - medium risk",
        "High odds - high risk",
    ]
    specs = []
    for index, (low, high) in enumerate(settings.band_specs()):
        specs.append(
            BandSpec(
                code=codes[index] if index < len(codes) else f"BAND_{index}",
                label=f"{low:.2f}-{high:.2f} - {labels[index] if index < len(labels) else 'custom'}"
                if high is not None
                else f"{low:.2f}+ - {labels[index] if index < len(labels) else 'custom'}",
                min_odds=low,
                max_odds=high,
            )
        )
    return specs


@dataclass(frozen=True)
class Candidate:
    selection_id: int
    fixture_id: int
    fixture_label: str
    kickoff_at: object
    league: str
    market: str
    market_label: str
    price: float
    probability: float

    @property
    def leg_ev(self) -> float:
        return self.probability * self.price - 1.0


@dataclass
class TicketState:
    legs: tuple[Candidate, ...] = ()
    odds: float = 1.0
    probability: float = 1.0
    leagues: Counter = field(default_factory=Counter)

    @property
    def fixtures(self) -> set[int]:
        return {leg.fixture_id for leg in self.legs}

    @property
    def expected_value(self) -> float:
        return self.probability * self.odds - 1.0

    def score(self, band: BandSpec) -> float:
        progress = min(self.odds / band.min_odds, 1.0)
        return math.log1p(max(self.expected_value, -0.99)) + 0.2 * math.log(max(self.probability, 1e-9)) + progress

    def extend(self, candidate: Candidate) -> "TicketState":
        leagues = self.leagues.copy()
        leagues[candidate.league] += 1
        shared = sum(count - 1 for count in leagues.values() if count > 1)
        probability = self.probability * candidate.probability
        if shared:
            probability *= _SAME_LEAGUE_HAIRCUT**shared
        return TicketState(
            legs=self.legs + (candidate,),
            odds=self.odds * candidate.price,
            probability=probability,
            leagues=leagues,
        )


def _candidates(db: Session, day: date) -> list[Candidate]:
    rows = db.execute(
        select(Selection, Fixture)
        .join(Fixture, Fixture.id == Selection.fixture_id)
        .options(joinedload(Fixture.competition), joinedload(Fixture.home_team), joinedload(Fixture.away_team))
        .where(
            Selection.selection_date == day,
            Selection.tier.in_(("A", "B")),
            Selection.status == "QUALIFIED",
            Selection.result.is_(None),
        )
    ).all()
    candidates = []
    for selection, fixture in rows:
        candidates.append(
            Candidate(
                selection_id=selection.id,
                fixture_id=fixture.id,
                fixture_label=fixture.label,
                kickoff_at=fixture.kickoff_at,
                league=fixture.competition.name if fixture.competition else "Unknown",
                market=selection.market,
                market_label=selection.market_label,
                price=selection.bookmaker_odds,
                probability=selection.calibrated_probability,
            )
        )
    candidates.sort(key=lambda c: c.leg_ev, reverse=True)
    return candidates


def _beam_search(
    candidates: list[Candidate],
    band: BandSpec,
    *,
    min_legs: int,
    max_legs: int,
    max_per_league: int,
    used_selection_ids: set[int],
    beam_width: int = 300,
) -> TicketState | None:
    ordered = sorted(candidates, key=lambda c: (c.selection_id in used_selection_ids, -c.leg_ev))
    beam = [TicketState()]
    best: TicketState | None = None
    best_score = -math.inf

    for _ in range(max_legs):
        next_states: list[TicketState] = []
        for state in beam:
            for candidate in ordered:
                if candidate.fixture_id in state.fixtures:
                    continue
                if any(leg.selection_id == candidate.selection_id for leg in state.legs):
                    continue
                if state.leagues[candidate.league] >= max_per_league:
                    continue
                new_odds = state.odds * candidate.price
                if band.max_odds is not None and new_odds > band.max_odds + 1e-9:
                    continue
                extended = state.extend(candidate)
                if (
                    len(extended.legs) >= min_legs
                    and extended.odds >= band.min_odds
                    and extended.probability >= _MIN_TICKET_PROBABILITY
                ):
                    score = extended.score(band)
                    if score > best_score:
                        best, best_score = extended, score
                next_states.append(extended)
        if not next_states:
            break
        next_states.sort(key=lambda s: s.score(band), reverse=True)
        # Deduplicate equivalent states (same leg-id set).
        seen: set[frozenset[int]] = set()
        beam = []
        for state in next_states:
            key = frozenset(leg.selection_id for leg in state.legs)
            if key in seen:
                continue
            seen.add(key)
            beam.append(state)
            if len(beam) >= beam_width:
                break
    return best


def generate_daily_tickets(db: Session, day: date | None = None, force: bool = False) -> dict:
    day = day or cat_today()
    specs = band_specs()
    existing = db.execute(select(Ticket).where(Ticket.ticket_date == day)).scalars().all()
    if existing and not force:
        return {
            "date": day.isoformat(),
            "generated": 0,
            "message": "Tickets already exist for this day. Use force to regenerate.",
            "tickets": [t.id for t in existing],
        }

    candidates = _candidates(db, day)
    used: set[int] = set()
    created: list[Ticket] = []
    notes: list[dict] = []
    bands_with_tickets = {ticket.band for ticket in existing}

    for band in specs:
        if band.code in bands_with_tickets:
            notes.append({"band": band.code, "message": "Ticket already exists; history is never deleted."})
            continue
        best = None
        # The high-odds band needs more legs to reach 10.00+ from validated,
        # high-probability selections; the lower bands stay shorter.
        max_legs = max(settings.acca_max_legs, 8) if band.code == "HIGH" else settings.acca_max_legs
        for _ in range(max(settings.acca_max_per_band, 1)):
            found = _beam_search(
                candidates,
                band,
                min_legs=settings.acca_min_legs,
                max_legs=max_legs,
                max_per_league=settings.acca_max_legs_per_league,
                used_selection_ids=used,
            )
            if found is None:
                break
            best = found
            used.update(leg.selection_id for leg in found.legs)
            ticket = Ticket(
                band=band.code,
                band_label=band.label,
                ticket_date=day,
                combined_odds=round(found.odds, 4),
                ticket_probability=round(found.probability, 6),
                expected_value=round(found.expected_value, 6),
                stake=settings.default_stake,
                status="PENDING",
                legs_count=len(found.legs),
                notes=(
                    "Combined probability assumes independent legs; a 2% haircut is "
                    "applied per same-league pair. Stake is flat by default."
                ),
            )
            db.add(ticket)
            db.flush()
            for leg in found.legs:
                db.add(
                    TicketLeg(
                        ticket_id=ticket.id,
                        selection_id=leg.selection_id,
                        fixture_id=leg.fixture_id,
                        market=leg.market,
                        market_label=leg.market_label,
                        fixture_label=leg.fixture_label,
                        kickoff_at=leg.kickoff_at,
                        price=leg.price,
                        probability=leg.probability,
                    )
                )
            created.append(ticket)
        if best is None:
            notes.append({"band": band.code, "message": "NO BET - insufficient validated legs for this band."})

    db.commit()
    return {
        "date": day.isoformat(),
        "generated": len(created),
        "candidates": len(candidates),
        "tickets": [t.id for t in created],
        "notes": notes,
        "no_bet": len(created) == 0,
    }
