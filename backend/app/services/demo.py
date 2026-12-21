"""Synthetic demo data.

Generates a self-contained universe so the whole pipeline (model, selections,
tiers, accumulators, settlement, performance) can run without an API key.
All demo data is clearly synthetic and is only meant for exercising the app.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

import numpy as np
from scipy.stats import poisson
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import cat_today, settings
from app.models import Competition, Fixture, OddsSnapshot, Selection, Team
from app.services.goal_model import GoalModel, MatchResult, market_probabilities_from_matrix
from app.services.markets import MARKETS, VOID, WON
from app.services.value import assign_tier, estimate

DEMO_COMPETITION_API_ID = 900001
DEMO_TEAM_API_BASE = 910000
DEMO_FIXTURE_API_BASE = -900000000

COMPETITION_NAMES = [
    "Demo Premier League",
    "Demo Cup",
    "Demo Challenge Cup",
    "Demo Super Series",
    "Demo Trophy",
]

TEAM_NAMES = [
    "Blantyre United", "Lilongwe City", "Mzuzu Warriors", "Zomba Stars",
    "Karonga FC", "Nkhotakota Rovers", "Dedza Dynamos", "Salima Bay",
    "Mangochi Fishermen", "Balaka Bullets", "Thyolo Thunders", "Mulanje Mountain",
    "Nsanje Rapids", "Chikwawa Lions", "Rumphi Rangers", "Ntcheu Knights",
    "Phalombe Panthers", "Kasungu Kickers",
]

FOCUS_MARKETS = [
    "over_1_5", "over_2_5", "under_2_5", "under_3_5", "btts_yes",
    "btts_no", "home_over_0_5", "away_over_0_5", "dc_1x", "home_win",
]

# The synthetic bookmaker systematically leans on a few markets, which gives
# the model honest opportunities to find positive EV on demo data. These biases
# represent a book that is persistently slow on those markets - exactly the
# kind of inefficiency the real system hunts for.
_MARKET_BIAS = {
    "over_2_5": 1.03,
    "under_2_5": 1.04,
    "under_3_5": 1.12,
    "btts_yes": 1.06,
    "home_over_0_5": 1.12,
    "away_over_0_5": 1.08,
    "dc_1x": 1.12,
    "over_1_5": 1.10,
}


def _poisson_matrix(lam_home: float, lam_away: float, max_goals: int = 8) -> np.ndarray:
    home = poisson.pmf(np.arange(max_goals + 1), lam_home)
    away = poisson.pmf(np.arange(max_goals + 1), lam_away)
    matrix = np.outer(home, away)
    return matrix / matrix.sum()


def _true_probabilities(lam_home: float, lam_away: float) -> dict[str, float]:
    return market_probabilities_from_matrix(_poisson_matrix(lam_home, lam_away))


def _book_price(true_p: float, rng: np.random.Generator, margin: float = 0.06, bias: float = 1.0) -> float:
    p = min(max(true_p, 0.01), 0.98)
    price = 1.0 / (p * (1.0 + margin))
    price *= float(rng.lognormal(0.0, 0.035))
    price *= bias
    if rng.random() < 0.08:
        price *= 1.08
    return round(max(price, 1.01), 3)


def _kickoff(day: date, hour: int) -> datetime:
    local = datetime.combine(day, time(hour), tzinfo=settings.timezone_info)
    return local.astimezone(timezone.utc)


def _settle(market: str, home_goals: int, away_goals: int) -> str:
    return MARKETS[market].outcome(home_goals, away_goals)


def _rolling_stats(bucket: dict[str, list[tuple[bool, float]]]) -> dict[str, dict]:
    stats = {}
    for market, entries in bucket.items():
        settled = len(entries)
        wins = sum(1 for won, _ in entries if won)
        profit = sum((odds - 1.0) if won else -1.0 for won, odds in entries)
        stats[market] = {
            "hit_rate": wins / settled if settled else None,
            "roi": profit / settled if settled else None,
            "sample": settled,
        }
    return stats


def demo_exists(db: Session) -> bool:
    return db.execute(
        select(Competition.id).where(Competition.api_id == DEMO_COMPETITION_API_ID)
    ).first() is not None


def seed_demo(
    db: Session,
    seed: int = 42,
    history_days: int = 420,
    history_matches: int = 900,
    selection_days: int = 180,
    today_fixtures: int = 10,
) -> dict:
    if demo_exists(db):
        return {"seeded": False, "message": "Demo data already exists. Delete the database to reseed."}

    rng = np.random.default_rng(seed)
    today = cat_today()

    competitions = [
        Competition(
            api_id=DEMO_COMPETITION_API_ID + index,
            name=name,
            country="Demo",
            season=str(today.year),
        )
        for index, name in enumerate(COMPETITION_NAMES)
    ]
    db.add_all(competitions)
    db.flush()

    teams: list[Team] = []
    strengths: list[tuple[float, float]] = []
    for index, name in enumerate(TEAM_NAMES):
        teams.append(Team(api_id=DEMO_TEAM_API_BASE + index, name=name, country="Demo"))
        strengths.append((float(rng.lognormal(0.0, 0.18)), float(rng.lognormal(0.0, 0.18))))
    db.add_all(teams)
    db.flush()

    played: list[tuple[date, int, int, int, int]] = []  # (day, home idx, away idx, hg, ag)
    for i in range(history_matches):
        home_idx, away_idx = rng.choice(len(teams), size=2, replace=False)
        att_h, def_h = strengths[home_idx]
        att_a, def_a = strengths[away_idx]
        lam_h = 1.35 * att_h * def_a
        lam_a = 1.05 * att_a * def_h
        hg = int(rng.poisson(lam_h))
        ag = int(rng.poisson(lam_a))
        offset = int(rng.integers(1, history_days + 1))
        day = today - timedelta(days=offset)
        kickoff = _kickoff(day, int(rng.integers(12, 20)))
        fixture = Fixture(
            api_id=DEMO_FIXTURE_API_BASE - i,
            competition_id=competitions[int(rng.integers(len(competitions)))].id,
            home_team_id=teams[home_idx].id,
            away_team_id=teams[away_idx].id,
            kickoff_at=kickoff,
            status="FINISHED",
            home_goals=hg,
            away_goals=ag,
            season=str(today.year),
            round="Demo round",
        )
        db.add(fixture)
        db.flush()
        played.append((day, home_idx, away_idx, hg, ag))
        true_probs = _true_probabilities(lam_h, lam_a)
        for market in FOCUS_MARKETS:
            price = _book_price(true_probs[market], rng, bias=_MARKET_BIAS.get(market, 1.0))
            db.add(
                OddsSnapshot(
                    fixture_id=fixture.id,
                    bookmaker="Demo Book",
                    market=market,
                    selection=market,
                    price=price,
                    captured_at=(kickoff - timedelta(hours=2)).replace(tzinfo=None),
                )
            )
    db.commit()

    # ---------------------------------------------------------- selections
    played.sort(key=lambda item: item[0])
    bucket: dict[str, list[tuple[bool, float]]] = {}
    selections_created = 0
    window_start = today - timedelta(days=selection_days)

    block_start = window_start
    while block_start < today:
        block_end = min(block_start + timedelta(days=15), today)
        train = [
            MatchResult(day, teams[h].name, teams[a].name, hg, ag)
            for day, h, a, hg, ag in played
            if day < block_start
        ]
        if len(train) >= 50:
            model = GoalModel.fit(
                train,
                half_life_days=settings.model_half_life_days,
                shrinkage_matches=settings.model_shrinkage_matches,
                home_advantage_elo=settings.home_advantage_elo,
                rho=settings.dixon_coles_rho,
                max_goals=settings.max_goals,
                reference_date=block_start,
            )
            block_fixtures = db.execute(
                select(Fixture)
                .where(
                    Fixture.competition_id.in_([c.id for c in competitions]),
                    Fixture.status == "FINISHED",
                    Fixture.kickoff_at >= datetime.combine(block_start, time.min).replace(tzinfo=None),
                    Fixture.kickoff_at < datetime.combine(block_end, time.min).replace(tzinfo=None),
                )
                .order_by(Fixture.kickoff_at.asc())
            ).scalars().all()
            for fixture in block_fixtures:
                probabilities = model.market_probabilities(fixture.home_team.name, fixture.away_team.name)
                odds = {
                    row.market: row.price
                    for row in db.execute(
                        select(OddsSnapshot).where(OddsSnapshot.fixture_id == fixture.id)
                    ).scalars().all()
                }
                stats = _rolling_stats(bucket)
                for market, price in odds.items():
                    if market not in MARKETS:
                        continue
                    probability = probabilities.get(market, 0.0)
                    value = estimate(probability, price, settings.kelly_fraction)
                    market_stats = stats.get(market, {})
                    tier = assign_tier(
                        probability,
                        value.expected_value,
                        value.edge,
                        market_stats.get("roi"),
                        int(market_stats.get("sample") or 0),
                        settings,
                    )
                    result = _settle(market, int(fixture.home_goals), int(fixture.away_goals))
                    db.add(
                        Selection(
                            fixture_id=fixture.id,
                            selection_date=day_of(fixture),
                            market=market,
                            market_label=MARKETS[market].label,
                            raw_probability=probability,
                            calibrated_probability=probability,
                            bookmaker_odds=price,
                            fair_odds=value.fair_odds,
                            implied_probability=value.implied_probability,
                            edge=value.edge,
                            expected_value=value.expected_value,
                            tier=tier,
                            status="SETTLED",
                            historical_hit_rate=market_stats.get("hit_rate"),
                            historical_roi=market_stats.get("roi"),
                            historical_sample=int(market_stats.get("sample") or 0),
                            reliability=min(1.0, int(market_stats.get("sample") or 0) / 200.0),
                            data_quality=0.9,
                            result=result,
                        )
                    )
                    selections_created += 1
                    if result != VOID:
                        bucket.setdefault(market, []).append((result == WON, price))
        db.commit()
        block_start = block_end

    # --------------------------------------------------------- today slate
    fixture_hours = [13, 14, 15, 16, 17, 18, 19, 20, 21, 22]
    for index in range(min(today_fixtures, len(fixture_hours))):
        home_idx, away_idx = rng.choice(len(teams), size=2, replace=False)
        att_h, def_h = strengths[home_idx]
        att_a, def_a = strengths[away_idx]
        lam_h = 1.35 * att_h * def_a
        lam_a = 1.05 * att_a * def_h
        kickoff = _kickoff(today, fixture_hours[index])
        fixture = Fixture(
            api_id=DEMO_FIXTURE_API_BASE - 500000 - index,
            competition_id=competitions[index % len(competitions)].id,
            home_team_id=teams[home_idx].id,
            away_team_id=teams[away_idx].id,
            kickoff_at=kickoff,
            status="SCHEDULED",
            season=str(today.year),
            round="Matchday",
        )
        db.add(fixture)
        db.flush()
        true_probs = _true_probabilities(lam_h, lam_a)
        for market in FOCUS_MARKETS:
            price = _book_price(true_probs[market], rng, bias=_MARKET_BIAS.get(market, 1.0))
            db.add(
                OddsSnapshot(
                    fixture_id=fixture.id,
                    bookmaker="Demo Book",
                    market=market,
                    selection=market,
                    price=price,
                    is_opening=True,
                    captured_at=datetime.now(timezone.utc).replace(tzinfo=None),
                )
            )
    db.commit()
    return {
        "seeded": True,
        "teams": len(teams),
        "history_matches": len(played),
        "selections": selections_created,
        "today_fixtures": min(today_fixtures, len(fixture_hours)),
    }


def day_of(fixture: Fixture) -> date:
    from app.config import as_utc

    return as_utc(fixture.kickoff_at).date()


def simulate_results(db: Session, day: date | None = None, seed: int | None = None) -> dict:
    """Finish demo fixtures for a day by sampling from the fitted goal model."""
    from app.config import cat_day_bounds_utc
    from app.services.selection import build_goal_model
    from app.services.settlement import settle_fixture

    day = day or cat_today()
    rng = np.random.default_rng(seed)
    model = build_goal_model(db, as_of=day + timedelta(days=1))
    start, end = cat_day_bounds_utc(day)
    fixtures = db.execute(
        select(Fixture)
        .where(
            Fixture.competition_id.in_(
                select(Competition.id).where(Competition.api_id >= DEMO_COMPETITION_API_ID)
            ),
            Fixture.kickoff_at >= start.replace(tzinfo=None),
            Fixture.kickoff_at < end.replace(tzinfo=None),
            Fixture.status == "SCHEDULED",
        )
    ).scalars().all()
    settled = 0
    for fixture in fixtures:
        lam_h, lam_a = model.expected_goals(fixture.home_team.name, fixture.away_team.name)
        fixture.home_goals = int(rng.poisson(lam_h))
        fixture.away_goals = int(rng.poisson(lam_a))
        fixture.status = "FINISHED"
        db.flush()
        settle_fixture(db, fixture)
        settled += 1
    db.commit()
    return {"date": day.isoformat(), "fixtures_finished": settled}
