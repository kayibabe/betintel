"""HTTP API for the QwantEj Intelligence frontend."""

from __future__ import annotations

import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import as_utc, cat_day_bounds_utc, cat_today, settings, to_cat
from app.database import get_db
from app.models import AppSetting, Fixture, Selection, Ticket
from app.services.accumulator import band_specs, generate_daily_tickets
from app.services.api_football import build_provider
from app.services.backtest import walk_forward
from app.services.demo import seed_demo, simulate_results
from app.services.ingestion import sync_fixtures, sync_odds, sync_results
from app.services.performance import (
    calibration_report,
    dashboard_summary,
    equity_curve,
    model_championship,
    selection_performance,
    ticket_performance,
)
from app.services.selection import run_daily_pipeline
from app.services.settlement import settle_all_pending, settle_day

router = APIRouter(prefix="/api")

EDITABLE_SETTINGS = {
    "min_edge",
    "ev_threshold",
    "tier_a_min_probability",
    "tier_a_min_ev",
    "tier_a_min_roi",
    "tier_a_min_sample",
    "tier_b_min_probability",
    "tier_b_min_ev",
    "tier_b_min_roi",
    "tier_b_min_sample",
    "default_stake",
    "kelly_fraction",
    "max_exposure_per_event",
    "max_daily_exposure",
    "acca_min_legs",
    "acca_max_legs",
    "acca_max_per_band",
    "acca_max_legs_per_league",
}


def _day(value: date | None) -> date:
    return value or cat_today()


def _cat_iso(value) -> str | None:
    if value is None:
        return None
    return to_cat(as_utc(value)).isoformat()


def _fixture_dict(fixture: Fixture) -> dict:
    return {
        "id": fixture.id,
        "api_id": fixture.api_id,
        "kickoff": _cat_iso(fixture.kickoff_at),
        "status": fixture.status,
        "league": fixture.competition.name if fixture.competition else "Unknown",
        "home": fixture.home_team.name,
        "away": fixture.away_team.name,
        "home_goals": fixture.home_goals,
        "away_goals": fixture.away_goals,
    }


def _selection_dict(row: Selection) -> dict:
    fixture = row.fixture
    return {
        "id": row.id,
        "fixture_id": row.fixture_id,
        "kickoff": _cat_iso(fixture.kickoff_at) if fixture else None,
        "league": fixture.competition.name if fixture and fixture.competition else "Unknown",
        "home": fixture.home_team.name if fixture else "",
        "away": fixture.away_team.name if fixture else "",
        "market": row.market,
        "market_label": row.market_label,
        "raw_probability": row.raw_probability,
        "calibrated_probability": row.calibrated_probability,
        "bookmaker_odds": row.bookmaker_odds,
        "fair_odds": row.fair_odds,
        "implied_probability": row.implied_probability,
        "edge": row.edge,
        "expected_value": row.expected_value,
        "tier": row.tier,
        "status": row.status,
        "historical_hit_rate": row.historical_hit_rate,
        "historical_roi": row.historical_roi,
        "historical_sample": row.historical_sample,
        "reliability": row.reliability,
        "data_quality": row.data_quality,
        "result": row.result,
        "date": row.selection_date.isoformat(),
    }


def _ticket_dict(ticket: Ticket, include_legs: bool = True) -> dict:
    payload = {
        "id": ticket.id,
        "date": ticket.ticket_date.isoformat(),
        "band": ticket.band,
        "band_label": ticket.band_label,
        "combined_odds": ticket.combined_odds,
        "probability": ticket.ticket_probability,
        "expected_value": ticket.expected_value,
        "stake": ticket.stake,
        "status": ticket.status,
        "return_amount": ticket.return_amount,
        "profit": ticket.profit,
        "legs_count": ticket.legs_count,
        "notes": ticket.notes,
        "settled_at": _cat_iso(ticket.settled_at),
    }
    if include_legs:
        payload["legs"] = [
            {
                "id": leg.id,
                "fixture": leg.fixture_label,
                "market": leg.market,
                "market_label": leg.market_label,
                "price": leg.price,
                "probability": leg.probability,
                "kickoff": _cat_iso(leg.kickoff_at),
                "result": leg.result,
            }
            for leg in ticket.legs
        ]
    return payload


# ------------------------------------------------------------------ health
@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "environment": settings.app_env,
        "demo_mode": settings.demo_mode or not settings.api_football_key,
        "api_configured": bool(settings.api_football_key),
        "scheduler_enabled": settings.enable_scheduler,
        "timezone": settings.timezone,
        "today": cat_today().isoformat(),
    }


# --------------------------------------------------------------- dashboard
@router.get("/summary")
def summary(day: date | None = Query(default=None), db: Session = Depends(get_db)) -> dict:
    return dashboard_summary(db, _day(day))


@router.get("/fixtures")
def list_fixtures(day: date | None = Query(default=None), db: Session = Depends(get_db)) -> list[dict]:
    target = _day(day)
    start, end = cat_day_bounds_utc(target)
    fixtures = db.execute(
        select(Fixture)
        .options(joinedload(Fixture.competition), joinedload(Fixture.home_team), joinedload(Fixture.away_team))
        .where(Fixture.kickoff_at >= start.replace(tzinfo=None), Fixture.kickoff_at < end.replace(tzinfo=None))
        .order_by(Fixture.kickoff_at.asc())
    ).scalars().all()
    return [_fixture_dict(fixture) for fixture in fixtures]


@router.get("/selections")
def list_selections(
    day: date | None = Query(default=None),
    tier: str | None = Query(default=None),
    market: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict]:
    target = _day(day)
    query = (
        select(Selection)
        .options(
            joinedload(Selection.fixture).joinedload(Fixture.competition),
            joinedload(Selection.fixture).joinedload(Fixture.home_team),
            joinedload(Selection.fixture).joinedload(Fixture.away_team),
        )
        .where(Selection.selection_date == target)
        .order_by(Selection.expected_value.desc())
    )
    if tier:
        query = query.where(Selection.tier == tier.upper())
    if market:
        query = query.where(Selection.market == market)
    rows = db.execute(query).scalars().all()
    return [_selection_dict(row) for row in rows]


@router.get("/accumulators")
def list_accumulators(day: date | None = Query(default=None), db: Session = Depends(get_db)) -> dict:
    target = _day(day)
    tickets = db.execute(
        select(Ticket).options(joinedload(Ticket.legs)).where(Ticket.ticket_date == target)
    ).unique().scalars().all()
    by_band = {ticket.band: ticket for ticket in tickets}
    bands = []
    for spec in band_specs():
        ticket = by_band.get(spec.code)
        bands.append(
            {
                "band": spec.code,
                "label": spec.label,
                "min_odds": spec.min_odds,
                "max_odds": spec.max_odds,
                "ticket": _ticket_dict(ticket) if ticket else None,
            }
        )
    return {
        "date": target.isoformat(),
        "bands": bands,
        "no_bet": all(band["ticket"] is None for band in bands),
    }


@router.get("/tickets")
def list_tickets(
    limit: int = Query(default=50, ge=1, le=500),
    band: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict]:
    query = select(Ticket).order_by(Ticket.ticket_date.desc(), Ticket.id.desc())
    if band:
        query = query.where(Ticket.band == band.upper())
    tickets = db.execute(query.limit(limit)).scalars().all()
    return [_ticket_dict(ticket) for ticket in tickets]


@router.get("/performance")
def performance(db: Session = Depends(get_db)) -> dict:
    return {
        "tickets": ticket_performance(db),
        "selections": selection_performance(db),
        "equity": equity_curve(db),
        "equity_by_band": {spec.code: equity_curve(db, spec.code) for spec in band_specs()},
    }


@router.get("/calibration")
def calibration(market: str | None = Query(default=None), db: Session = Depends(get_db)) -> dict:
    return calibration_report(db, market)


@router.get("/models")
def models(db: Session = Depends(get_db)) -> dict:
    return {"models": model_championship(db), "note": "A model only earns weight after out-of-sample validation."}


# ----------------------------------------------------------------- actions
class DayRequest(BaseModel):
    day: date | None = None


@router.post("/pipeline/run")
def run_pipeline(payload: DayRequest | None = None, db: Session = Depends(get_db)) -> dict:
    target = _day(payload.day if payload else None)
    provider = build_provider(db)
    return run_daily_pipeline(db, target, provider=provider)


@router.post("/data/sync")
def sync_data(payload: DayRequest | None = None, db: Session = Depends(get_db)) -> dict:
    provider = build_provider(db)
    if provider is None:
        raise HTTPException(status_code=400, detail="No API key configured; running in demo mode.")
    target = _day(payload.day if payload else None)
    return {
        "fixtures": sync_fixtures(db, provider, target),
        "odds": sync_odds(db, provider, target),
        "results": sync_results(db, provider, target),
    }


@router.post("/accumulators/generate")
def generate_accumulators(payload: DayRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return generate_daily_tickets(db, _day(payload.day if payload else None))


@router.post("/settle")
def settle(payload: DayRequest | None = None, db: Session = Depends(get_db)) -> dict:
    target = _day(payload.day if payload else None)
    settled = settle_day(db, target)
    swept = settle_all_pending(db)
    return {"day": settled, "sweep": swept}


class BacktestRequest(BaseModel):
    start: date | None = None
    end: date | None = None
    window_days: int = 14
    variant: str = "dixon_coles"
    persist: bool = True


@router.post("/backtest")
def backtest(payload: BacktestRequest | None = None, db: Session = Depends(get_db)) -> dict:
    payload = payload or BacktestRequest()
    if payload.variant not in ("dixon_coles", "poisson"):
        raise HTTPException(status_code=400, detail="variant must be dixon_coles or poisson")
    return walk_forward(
        db,
        start=payload.start,
        end=payload.end,
        window_days=payload.window_days,
        variant=payload.variant,
        persist_scores=payload.persist,
    )


class DemoRequest(BaseModel):
    seed: int = 42
    history_days: int = 420
    history_matches: int = 900
    selection_days: int = 180
    today_fixtures: int = 10


@router.post("/demo/seed")
def demo_seed(payload: DemoRequest = DemoRequest(), db: Session = Depends(get_db)) -> dict:
    return seed_demo(
        db,
        seed=payload.seed,
        history_days=payload.history_days,
        history_matches=payload.history_matches,
        selection_days=payload.selection_days,
        today_fixtures=payload.today_fixtures,
    )


@router.post("/demo/simulate")
def demo_simulate(payload: DayRequest | None = None, db: Session = Depends(get_db)) -> dict:
    return simulate_results(db, _day(payload.day if payload else None))


# ---------------------------------------------------------------- settings
@router.get("/settings")
def get_settings(db: Session = Depends(get_db)) -> dict:
    return {
        "values": {key: getattr(settings, key) for key in sorted(EDITABLE_SETTINGS)},
        "environment": {
            "app_env": settings.app_env,
            "timezone": settings.timezone,
            "demo_mode": settings.demo_mode,
            "api_configured": bool(settings.api_football_key),
            "api_host": settings.api_football_host,
            "database": settings.database_url.split("///")[0],
            "scheduler": settings.enable_scheduler,
            "acca_bands": settings.acca_bands,
        },
    }


class SettingsUpdate(BaseModel):
    values: dict


@router.put("/settings")
def update_settings(payload: SettingsUpdate, db: Session = Depends(get_db)) -> dict:
    applied = {}
    for key, value in payload.values.items():
        if key not in EDITABLE_SETTINGS:
            raise HTTPException(status_code=400, detail=f"{key} is not editable")
        current = getattr(settings, key)
        try:
            if isinstance(current, bool):
                value = bool(value)
            elif isinstance(current, int):
                value = int(value)
            elif isinstance(current, float):
                value = float(value)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"Invalid value for {key}") from exc
        setattr(settings, key, value)
        row = db.get(AppSetting, f"override:{key}")
        if row is None:
            db.add(AppSetting(key=f"override:{key}", value=json.dumps(value)))
        else:
            row.value = json.dumps(value)
        applied[key] = value
    db.commit()
    return {"applied": applied}


def apply_setting_overrides(db: Session) -> None:
    """Reload persisted threshold overrides at startup."""
    rows = db.execute(select(AppSetting).where(AppSetting.key.like("override:%"))).scalars()
    for row in rows:
        key = row.key.split(":", 1)[1]
        if not hasattr(settings, key):
            continue
        try:
            raw = json.loads(row.value)
            current = getattr(settings, key)
            setattr(settings, key, bool(raw) if isinstance(current, bool) else type(current)(raw))
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
