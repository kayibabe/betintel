"""Walk-forward backtesting laboratory.

No look-ahead: the model for each window is fitted only on matches that
finished before the window starts. Odds are taken from snapshots captured
before kickoff, never from after the result.

Reports calibration metrics (Brier, log loss, ECE) for every market, and
flat-stake ROI only where genuine historical odds exist.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import as_utc, settings
from app.models import Fixture, ModelScore, OddsSnapshot
from app.services.calibration import calibration_metrics
from app.services.goal_model import GoalModel, MatchResult
from app.services.markets import MARKETS, VOID, WON


def _matches(fixtures: list[Fixture]) -> list[MatchResult]:
    return [
        MatchResult(
            played_on=as_utc(f.kickoff_at).date(),
            home_team=f.home_team.name,
            away_team=f.away_team.name,
            home_goals=int(f.home_goals),
            away_goals=int(f.away_goals),
        )
        for f in fixtures
    ]


def _odds_before(db: Session, fixture_id: int, kickoff) -> dict[str, float]:
    cutoff = as_utc(kickoff)
    rows = db.execute(
        select(OddsSnapshot)
        .where(OddsSnapshot.fixture_id == fixture_id)
        .order_by(OddsSnapshot.captured_at.asc())
    ).scalars().all()
    best: dict[str, float] = {}
    for row in rows:
        captured = as_utc(row.captured_at)
        if captured is not None and cutoff is not None and captured >= cutoff:
            continue
        best[row.market] = row.price
    return best


def _aggregate(records: dict[str, list[tuple[float, float, float | None]]]) -> dict[str, dict]:
    output: dict[str, dict] = {}
    for market, entries in records.items():
        probabilities = [entry[0] for entry in entries]
        outcomes = [entry[1] for entry in entries]
        priced = [(p, o, odds) for p, o, odds in entries if odds is not None]
        metrics = calibration_metrics(probabilities, outcomes)
        profit = 0.0
        staked = 0.0
        wins = 0
        for p, outcome, odds in priced:
            if outcome >= 0.5:
                profit += odds - 1.0
                wins += 1
            else:
                profit -= 1.0
            staked += 1.0
        metrics.update(
            {
                "hit_rate": round(wins / staked, 4) if staked else None,
                "roi": round(profit / staked, 4) if staked else None,
                "net_profit": round(profit, 4),
                "priced_sample": int(staked),
            }
        )
        output[market] = metrics
    return output


def walk_forward(
    db: Session,
    start: date | None = None,
    end: date | None = None,
    window_days: int = 14,
    variant: str = "dixon_coles",
    persist_scores: bool = True,
) -> dict:
    fixtures = db.execute(
        select(Fixture)
        .where(
            Fixture.status == "FINISHED",
            Fixture.home_goals.is_not(None),
            Fixture.away_goals.is_not(None),
        )
        .order_by(Fixture.kickoff_at.asc())
    ).scalars().all()
    if not fixtures:
        return {"windows": 0, "evaluated": 0, "markets": {}, "note": "No finished fixtures to evaluate."}

    first_day = as_utc(fixtures[0].kickoff_at).date()
    last_day = as_utc(fixtures[-1].kickoff_at).date()
    start = start or first_day
    end = end or last_day

    records: dict[str, list[tuple[float, float, float | None]]] = defaultdict(list)
    windows = 0
    evaluated = 0
    cursor = start

    while cursor <= end:
        window_end = min(cursor + timedelta(days=window_days - 1), end)
        train_fixtures = [f for f in fixtures if as_utc(f.kickoff_at).date() < cursor]
        test_fixtures = [
            f for f in fixtures
            if cursor <= as_utc(f.kickoff_at).date() <= window_end
        ]
        if len(train_fixtures) >= 10 and test_fixtures:
            model = GoalModel.fit(
                _matches(train_fixtures),
                half_life_days=settings.model_half_life_days,
                shrinkage_matches=settings.model_shrinkage_matches,
                home_advantage_elo=settings.home_advantage_elo,
                rho=0.0 if variant == "poisson" else settings.dixon_coles_rho,
                max_goals=settings.max_goals,
                reference_date=cursor,
            )
            if variant == "poisson":
                model.dispersion = 1e6
            windows += 1
            for fixture in test_fixtures:
                probabilities = model.market_probabilities(
                    fixture.home_team.name, fixture.away_team.name
                )
                odds = _odds_before(db, fixture.id, fixture.kickoff_at)
                for market, probability in probabilities.items():
                    market_def = MARKETS.get(market)
                    if market_def is None:
                        continue
                    outcome = market_def.outcome(int(fixture.home_goals), int(fixture.away_goals))
                    if outcome == VOID:
                        continue
                    y = 1.0 if outcome == WON else 0.0
                    records[market].append((probability, y, odds.get(market)))
                    evaluated += 1
        cursor = window_end + timedelta(days=1)

    aggregated = _aggregate(records)

    if persist_scores and aggregated:
        model_name = "Dixon-Coles" if variant == "dixon_coles" else "Poisson"
        for market, metrics in aggregated.items():
            db.add(
                ModelScore(
                    period_start=start,
                    period_end=end,
                    model_name=model_name,
                    market=market,
                    brier=metrics.get("brier"),
                    log_loss=metrics.get("log_loss"),
                    ece=metrics.get("ece"),
                    hit_rate=metrics.get("hit_rate"),
                    roi=metrics.get("roi"),
                    sample=metrics.get("sample", 0),
                )
            )
        db.commit()

    return {
        "windows": windows,
        "evaluated": evaluated,
        "variant": variant,
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "odds_available": any(
            metrics.get("priced_sample") for metrics in aggregated.values()
        ),
        "markets": aggregated,
        "note": (
            "ROI uses historical odds snapshots captured before kickoff. "
            "Without them, only calibration metrics are meaningful."
        ),
    }
