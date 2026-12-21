"""Ingestion: persist provider fixtures, odds and results into the warehouse.

Idempotent upserts keyed on provider IDs. Odds snapshots are append-only so
opening lines, closing lines and CLV remain reconstructable.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import as_utc, cat_day_bounds_utc
from app.models import Competition, Fixture, OddsSnapshot, Team
from app.services.api_football import Provider, ProviderFixture


def get_or_create_competition(
    db: Session,
    name: str,
    api_id: int | None = None,
    country: str | None = None,
    season: str | None = None,
) -> Competition:
    competition = None
    if api_id is not None:
        competition = db.execute(
            select(Competition).where(Competition.api_id == api_id)
        ).scalar_one_or_none()
    if competition is None:
        competition = Competition(api_id=api_id, name=name, country=country, season=season)
        db.add(competition)
        db.flush()
    else:
        competition.name = name
        competition.country = country or competition.country
        competition.season = season or competition.season
    return competition


def get_or_create_team(db: Session, name: str, api_id: int | None = None) -> Team:
    team = None
    if api_id is not None:
        team = db.execute(select(Team).where(Team.api_id == api_id)).scalar_one_or_none()
    if team is None:
        team = db.execute(
            select(Team).where(Team.name == name, Team.api_id.is_(None))
        ).scalar_one_or_none()
    if team is None:
        team = Team(api_id=api_id, name=name)
        db.add(team)
        db.flush()
    return team


def upsert_fixture(db: Session, item: ProviderFixture) -> Fixture:
    fixture = None
    if item.api_id is not None:
        fixture = db.execute(select(Fixture).where(Fixture.api_id == item.api_id)).scalar_one_or_none()
    competition = get_or_create_competition(
        db, item.competition_name, item.competition_api_id, item.country, item.season
    )
    home = get_or_create_team(db, item.home_name, item.home_api_id)
    away = get_or_create_team(db, item.away_name, item.away_api_id)

    if fixture is None:
        fixture = Fixture(
            api_id=item.api_id,
            competition_id=competition.id,
            home_team_id=home.id,
            away_team_id=away.id,
            kickoff_at=item.kickoff_at.astimezone(timezone.utc),
        )
        db.add(fixture)
    fixture.competition_id = competition.id
    fixture.home_team_id = home.id
    fixture.away_team_id = away.id
    fixture.kickoff_at = item.kickoff_at.astimezone(timezone.utc)
    fixture.status = item.status
    fixture.home_goals = item.home_goals
    fixture.away_goals = item.away_goals
    fixture.season = item.season
    fixture.round = item.round
    fixture.venue = item.venue
    db.flush()
    return fixture


def sync_fixtures(db: Session, provider: Provider, day: date) -> dict:
    items = provider.fixtures(day)
    created = updated = 0
    for item in items:
        existed = item.api_id is not None and db.execute(
            select(Fixture.id).where(Fixture.api_id == item.api_id)
        ).first() is not None
        upsert_fixture(db, item)
        if existed:
            updated += 1
        else:
            created += 1
    db.commit()
    return {"fixtures": len(items), "created": created, "updated": updated}


def sync_results(db: Session, provider: Provider, day: date) -> dict:
    items = provider.results(day)
    updated = 0
    for item in items:
        fixture = None
        if item.api_id is not None:
            fixture = db.execute(select(Fixture).where(Fixture.api_id == item.api_id)).scalar_one_or_none()
        if fixture is None:
            continue
        fixture.status = item.status
        if item.home_goals is not None and item.away_goals is not None:
            fixture.home_goals = item.home_goals
            fixture.away_goals = item.away_goals
        updated += 1
    db.commit()
    return {"results": len(items), "updated": updated}


def sync_odds(db: Session, provider: Provider, day: date) -> dict:
    start, end = cat_day_bounds_utc(day)
    fixtures = db.execute(
        select(Fixture).where(
            Fixture.kickoff_at >= start.replace(tzinfo=None),
            Fixture.kickoff_at < end.replace(tzinfo=None),
            Fixture.status.in_(("SCHEDULED", "LIVE")),
            Fixture.api_id.is_not(None),
        )
    ).scalars().all()

    inserted = 0
    for fixture in fixtures:
        try:
            odds = provider.odds(fixture.api_id)
        except Exception:  # noqa: BLE001 - keep the sync loop alive per fixture
            continue
        for odd in odds:
            last = db.execute(
                select(OddsSnapshot)
                .where(OddsSnapshot.fixture_id == fixture.id, OddsSnapshot.market == odd.market)
                .order_by(OddsSnapshot.captured_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            captured = as_utc(last.captured_at) if last else None
            if (
                last is not None
                and abs(last.price - odd.price) < 1e-9
                and captured
                and datetime.now(timezone.utc) - captured < timedelta(hours=6)
            ):
                continue
            db.add(
                OddsSnapshot(
                    fixture_id=fixture.id,
                    bookmaker=odd.bookmaker,
                    market=odd.market,
                    selection=odd.market,
                    price=odd.price,
                    is_opening=last is None,
                )
            )
            inserted += 1
    db.commit()
    return {"fixtures": len(fixtures), "odds_snapshots": inserted}


def latest_odds(db: Session, fixture_id: int) -> dict[str, OddsSnapshot]:
    """Best (latest) price per market for a fixture."""
    rows = db.execute(
        select(OddsSnapshot)
        .where(OddsSnapshot.fixture_id == fixture_id)
        .order_by(OddsSnapshot.captured_at.asc())
    ).scalars().all()
    latest: dict[str, OddsSnapshot] = {}
    for row in rows:
        latest[row.market] = row
    return latest
