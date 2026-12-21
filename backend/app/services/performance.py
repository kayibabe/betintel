"""Performance intelligence: ROI, hit rate, drawdown, calibration.

Every figure is computed from the full historical record, including losing
tickets and selections. Nothing is filtered out to improve reported numbers.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Selection, Ticket
from app.services.calibration import calibration_curve, calibration_metrics
from app.services.markets import LOST, VOID, WON


def _max_drawdown(profits: list[float]) -> float:
    cumulative = peak = 0.0
    drawdown = 0.0
    for profit in profits:
        cumulative += profit
        peak = max(peak, cumulative)
        drawdown = min(drawdown, cumulative - peak)
    return round(drawdown, 4)


def _metrics(stakes: list[float], profits: list[float], statuses: list[str], odds: list[float]) -> dict:
    decided = [i for i, status in enumerate(statuses) if status in (WON, LOST)]
    won = sum(1 for status in statuses if status == WON)
    lost = sum(1 for status in statuses if status == LOST)
    void = sum(1 for status in statuses if status == VOID)
    pending = sum(1 for status in statuses if status not in (WON, LOST, VOID))
    staked = sum(stakes[i] for i in decided)
    profit = sum(profits[i] for i in decided)
    return {
        "total": len(statuses),
        "won": won,
        "lost": lost,
        "void": void,
        "pending": pending,
        "hit_rate": round(won / len(decided), 4) if decided else None,
        "staked": round(staked, 4),
        "net_profit": round(profit, 4),
        "roi": round(profit / staked, 4) if staked else None,
        "avg_odds": round(sum(odds) / len(odds), 4) if odds else None,
        "max_drawdown": _max_drawdown(profits),
    }


def ticket_performance(db: Session, band: str | None = None) -> dict:
    query = select(Ticket).order_by(Ticket.ticket_date.asc(), Ticket.id.asc())
    if band:
        query = query.where(Ticket.band == band)
    tickets = db.execute(query).scalars().all()
    metrics = _metrics(
        [t.stake for t in tickets],
        [t.profit or 0.0 for t in tickets],
        [t.status for t in tickets],
        [t.combined_odds for t in tickets],
    )
    metrics["bands"] = {}
    for band_code in sorted({t.band for t in tickets}):
        subset = [t for t in tickets if t.band == band_code]
        metrics["bands"][band_code] = _metrics(
            [t.stake for t in subset],
            [t.profit or 0.0 for t in subset],
            [t.status for t in subset],
            [t.combined_odds for t in subset],
        )
    return metrics


def selection_performance(db: Session) -> dict:
    rows = db.execute(
        select(Selection).order_by(Selection.selection_date.asc(), Selection.id.asc())
    ).scalars().all()
    profits = []
    for row in rows:
        if row.result == WON:
            profits.append(row.bookmaker_odds - 1.0)
        elif row.result == LOST:
            profits.append(-1.0)
        else:
            profits.append(0.0)
    metrics = _metrics(
        [1.0 for _ in rows],
        profits,
        [row.result or "PENDING" for row in rows],
        [row.bookmaker_odds for row in rows],
    )
    by_market: dict[str, dict] = {}
    for market in sorted({row.market for row in rows}):
        subset = [row for row in rows if row.market == market]
        sub_profits = []
        for row in subset:
            sub_profits.append(
                (row.bookmaker_odds - 1.0) if row.result == WON else (-1.0 if row.result == LOST else 0.0)
            )
        by_market[market] = _metrics(
            [1.0 for _ in subset],
            sub_profits,
            [row.result or "PENDING" for row in subset],
            [row.bookmaker_odds for row in subset],
        )
    metrics["by_market"] = by_market
    return metrics


def equity_curve(db: Session, band: str | None = None) -> list[dict]:
    query = select(Ticket).where(Ticket.status.in_((WON, LOST))).order_by(Ticket.ticket_date.asc(), Ticket.id.asc())
    if band:
        query = query.where(Ticket.band == band)
    tickets = db.execute(query).scalars().all()
    cumulative = 0.0
    points = [{"date": None, "cumulative_profit": 0.0}]
    for ticket in tickets:
        cumulative += ticket.profit or 0.0
        points.append({"date": ticket.ticket_date.isoformat(), "cumulative_profit": round(cumulative, 4)})
    return points


def calibration_report(db: Session, market: str | None = None) -> dict:
    query = select(Selection).where(Selection.result.is_not(None))
    if market:
        query = query.where(Selection.market == market)
    rows = db.execute(query).scalars().all()
    rows = [row for row in rows if row.result in (WON, LOST)]
    outcomes = [1.0 if row.result == WON else 0.0 for row in rows]
    raw = [row.raw_probability for row in rows]
    calibrated = [row.calibrated_probability for row in rows]
    return {
        "market": market or "ALL",
        "raw": calibration_metrics(raw, outcomes),
        "calibrated": calibration_metrics(calibrated, outcomes),
        "curve": calibration_curve(calibrated, outcomes),
        "raw_curve": calibration_curve(raw, outcomes),
    }


def model_championship(db: Session) -> list[dict]:
    from app.models import ModelScore

    rows = db.execute(select(ModelScore).order_by(ModelScore.created_at.desc())).scalars().all()
    latest: dict[str, ModelScore] = {}
    for row in rows:
        latest.setdefault(row.model_name, row)
    if not latest:
        return [
            {"model": "Dixon-Coles", "status": "Not evaluated", "brier": None, "log_loss": None, "roi": None, "sample": 0},
            {"model": "Poisson", "status": "Not evaluated", "brier": None, "log_loss": None, "roi": None, "sample": 0},
            {"model": "Elo", "status": "Not evaluated", "brier": None, "log_loss": None, "roi": None, "sample": 0},
            {"model": "Bayesian", "status": "Not evaluated", "brier": None, "log_loss": None, "roi": None, "sample": 0},
            {"model": "Expected goals (xG)", "status": "Not evaluated", "brier": None, "log_loss": None, "roi": None, "sample": 0},
            {"model": "Negative Binomial", "status": "Not evaluated", "brier": None, "log_loss": None, "roi": None, "sample": 0},
            {"model": "Ensemble", "status": "Not evaluated", "brier": None, "log_loss": None, "roi": None, "sample": 0},
        ]
    return [
        {
            "model": row.model_name,
            "status": "Evaluated",
            "brier": row.brier,
            "log_loss": row.log_loss,
            "ece": row.ece,
            "hit_rate": row.hit_rate,
            "roi": row.roi,
            "sample": row.sample,
            "market": row.market,
        }
        for row in latest.values()
    ]


def dashboard_summary(db: Session, day: date | None = None) -> dict:
    from app.config import cat_today
    from app.models import Selection, Ticket

    day = day or cat_today()
    selections = db.execute(select(Selection).where(Selection.selection_date == day)).scalars().all()
    tickets = db.execute(select(Ticket).where(Ticket.ticket_date == day)).scalars().all()
    tier_counts: dict[str, int] = defaultdict(int)
    for row in selections:
        tier_counts[row.tier] += 1
    return {
        "date": day.isoformat(),
        "selections": len(selections),
        "tiers": dict(tier_counts),
        "qualified": tier_counts.get("A", 0) + tier_counts.get("B", 0),
        "no_bet": (tier_counts.get("A", 0) + tier_counts.get("B", 0)) == 0,
        "tickets": [
            {
                "id": ticket.id,
                "band": ticket.band,
                "band_label": ticket.band_label,
                "combined_odds": ticket.combined_odds,
                "probability": ticket.ticket_probability,
                "expected_value": ticket.expected_value,
                "status": ticket.status,
            }
            for ticket in tickets
        ],
        "ticket_performance": ticket_performance(db),
        "selection_performance": selection_performance(db),
    }
