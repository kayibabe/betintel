"""Daily selection pipeline.

fixtures -> goal model -> calibrated probabilities -> value/tier gates
-> persisted predictions + selections.

Nothing is forced: if no selection clears its gate the day is a NO BET day.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import as_utc, cat_day_bounds_utc, cat_today, settings
from app.models import Fixture, Prediction, Selection
from app.services.api_football import Provider
from app.services.calibration import Calibrator, load_calibrators
from app.services.goal_model import GoalModel, MatchResult
from app.services.ingestion import latest_odds, sync_fixtures, sync_odds
from app.services.markets import MARKETS, VOID, WON
from app.services.value import assign_tier, estimate, status_for_tier


def build_goal_model(db: Session, as_of: date | None = None, min_matches: int = 10) -> GoalModel:
    query = select(Fixture).where(
        Fixture.status == "FINISHED",
        Fixture.home_goals.is_not(None),
        Fixture.away_goals.is_not(None),
    )
    if as_of is not None:
        _, start_utc = cat_day_bounds_utc(as_of)
        query = query.where(Fixture.kickoff_at < start_utc.replace(tzinfo=None))
    fixtures = db.execute(query.order_by(Fixture.kickoff_at.asc())).scalars().all()

    matches = [
        MatchResult(
            played_on=as_utc(f.kickoff_at).date(),
            home_team=f.home_team.name,
            away_team=f.away_team.name,
            home_goals=int(f.home_goals),
            away_goals=int(f.away_goals),
        )
        for f in fixtures
    ]
    return GoalModel.fit(
        matches,
        half_life_days=settings.model_half_life_days,
        shrinkage_matches=settings.model_shrinkage_matches,
        home_advantage_elo=settings.home_advantage_elo,
        rho=settings.dixon_coles_rho,
        max_goals=settings.max_goals,
        reference_date=as_of,
    )


def market_history(db: Session) -> dict[str, dict]:
    """Settled-selection hit rate and flat-stake ROI per market."""
    rows = db.execute(
        select(Selection.market, Selection.bookmaker_odds, Selection.result).where(
            Selection.result.is_not(None)
        )
    ).all()
    buckets: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for market, odds, result in rows:
        buckets[market].append((float(odds), result))

    history: dict[str, dict] = {}
    for market, entries in buckets.items():
        wins = sum(1 for _, r in entries if r == WON)
        losses = sum(1 for _, r in entries if r != WON and r != VOID)
        settled = wins + losses
        profit = sum((odds - 1.0) if r == WON else (-1.0 if r != VOID else 0.0) for odds, r in entries)
        history[market] = {
            "hit_rate": (wins / settled) if settled else None,
            "roi": (profit / settled) if settled else None,
            "sample": settled,
            "profit": round(profit, 4),
        }
    return history


def _data_quality(model: GoalModel, home: str, away: str, odds_count: int) -> float:
    home_matches = model.teams.get(home).matches if model.teams.get(home) else 0
    away_matches = model.teams.get(away).matches if model.teams.get(away) else 0
    coverage = min(home_matches, away_matches, 20) / 20.0
    odds_factor = 1.0 if odds_count > 0 else 0.0
    history_factor = min(model.matches_seen, 200) / 200.0
    return round(0.5 * coverage + 0.3 * odds_factor + 0.2 * history_factor, 4)


def _upsert_prediction(db: Session, fixture: Fixture, model: GoalModel, **fields) -> Prediction:
    row = db.execute(
        select(Prediction).where(
            Prediction.fixture_id == fixture.id,
            Prediction.market == fields["market"],
            Prediction.model_version == model.version,
        )
    ).scalar_one_or_none()
    if row is None:
        row = Prediction(fixture_id=fixture.id, model_version=model.version, model_name="dixon_coles")
        db.add(row)
    for key, value in fields.items():
        setattr(row, key, value)
    return row


def _upsert_selection(db: Session, fixture: Fixture, day: date, **fields) -> Selection:
    row = db.execute(
        select(Selection).where(
            Selection.fixture_id == fixture.id,
            Selection.market == fields["market"],
            Selection.selection_date == day,
        )
    ).scalar_one_or_none()
    if row is None:
        row = Selection(fixture_id=fixture.id, selection_date=day)
        db.add(row)
    for key, value in fields.items():
        setattr(row, key, value)
    return row


def run_daily_pipeline(db: Session, day: date | None = None, provider: Provider | None = None) -> dict:
    day = day or cat_today()
    sync_summary: dict = {}
    if provider is not None:
        sync_summary["fixtures"] = sync_fixtures(db, provider, day)
        sync_summary["odds"] = sync_odds(db, provider, day)

    model = build_goal_model(db, as_of=day)
    calibrators = load_calibrators(db)
    history = market_history(db)

    start, end = cat_day_bounds_utc(day)
    fixtures = db.execute(
        select(Fixture)
        .where(
            Fixture.kickoff_at >= start.replace(tzinfo=None),
            Fixture.kickoff_at < end.replace(tzinfo=None),
        )
        .order_by(Fixture.kickoff_at.asc())
    ).scalars().all()

    counts = {"A": 0, "B": 0, "C": 0, "UNQUALIFIED": 0}
    evaluated = 0
    skipped_no_odds = 0

    for fixture in fixtures:
        if fixture.status not in ("SCHEDULED", "LIVE"):
            continue
        odds = latest_odds(db, fixture.id)
        if not odds:
            skipped_no_odds += 1
            continue
        probabilities = model.market_probabilities(fixture.home_team.name, fixture.away_team.name)
        quality = _data_quality(model, fixture.home_team.name, fixture.away_team.name, len(odds))
        for market_code, snapshot in odds.items():
            if market_code not in MARKETS:
                continue
            raw = probabilities.get(market_code, 0.0)
            calibrator: Calibrator = calibrators.get(market_code, Calibrator())
            calibrated = calibrator.apply(raw)
            value = estimate(calibrated, snapshot.price, settings.kelly_fraction)
            stats = history.get(market_code, {})
            tier = assign_tier(
                calibrated,
                value.expected_value,
                value.edge,
                stats.get("roi"),
                int(stats.get("sample") or 0),
                settings,
            )
            counts[tier] = counts.get(tier, 0) + 1
            evaluated += 1
            label = MARKETS[market_code].label
            _upsert_prediction(
                db,
                fixture,
                model,
                market=market_code,
                raw_probability=raw,
                calibrated_probability=calibrated,
                fair_odds=value.fair_odds,
                bookmaker_odds=snapshot.price,
                implied_probability=value.implied_probability,
                edge=value.edge,
                expected_value=value.expected_value,
                data_quality=quality,
            )
            _upsert_selection(
                db,
                fixture,
                day,
                market=market_code,
                market_label=label,
                raw_probability=raw,
                calibrated_probability=calibrated,
                bookmaker_odds=snapshot.price,
                fair_odds=value.fair_odds,
                implied_probability=value.implied_probability,
                edge=value.edge,
                expected_value=value.expected_value,
                tier=tier,
                status=status_for_tier(tier),
                historical_hit_rate=stats.get("hit_rate"),
                historical_roi=stats.get("roi"),
                historical_sample=int(stats.get("sample") or 0),
                reliability=round(min(1.0, int(stats.get("sample") or 0) / 200.0), 4),
                data_quality=quality,
            )

    db.commit()
    return {
        "date": day.isoformat(),
        "model_version": model.version,
        "historical_matches": model.matches_seen,
        "fixtures": len(fixtures),
        "fixtures_without_odds": skipped_no_odds,
        "markets_evaluated": evaluated,
        "tiers": counts,
        "qualified": counts.get("A", 0) + counts.get("B", 0),
        "no_bet": (counts.get("A", 0) + counts.get("B", 0)) == 0,
        "sync": sync_summary,
    }
