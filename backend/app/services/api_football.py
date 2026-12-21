"""API-Football (Pro) client with caching and rate limiting.

The API key is read server-side from the environment and is never sent to the
browser. Responses are cached in the database so a Pro plan is not wasted on
repeat calls, and a sliding-window limiter keeps us under the plan's rate.
"""

from __future__ import annotations

import json
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Protocol

import httpx
from sqlalchemy import select

from app.config import as_utc, settings, utc_naive_now

STATUS_MAP = {
    "NS": "SCHEDULED",
    "TBD": "SCHEDULED",
    "1H": "LIVE",
    "HT": "LIVE",
    "2H": "LIVE",
    "ET": "LIVE",
    "BT": "LIVE",
    "P": "LIVE",
    "LIVE": "LIVE",
    "FT": "FINISHED",
    "AET": "FINISHED",
    "PEN": "FINISHED",
    "PST": "POSTPONED",
    "CANC": "CANCELLED",
    "ABD": "CANCELLED",
    "AWD": "CANCELLED",
    "WO": "CANCELLED",
    "SUSP": "SUSPENDED",
    "INT": "SUSPENDED",
}


class ApiFootballError(RuntimeError):
    pass


@dataclass
class ProviderFixture:
    api_id: int
    kickoff_at: datetime
    competition_api_id: int | None
    competition_name: str
    country: str | None
    season: str | None
    round: str | None
    venue: str | None
    home_api_id: int | None
    home_name: str
    away_api_id: int | None
    away_name: str
    status: str
    home_goals: int | None
    away_goals: int | None


@dataclass
class ProviderOdd:
    market: str
    price: float
    bookmaker: str


class Provider(Protocol):
    def fixtures(self, day: date) -> list[ProviderFixture]: ...
    def results(self, day: date) -> list[ProviderFixture]: ...
    def odds(self, fixture_api_id: int) -> list[ProviderOdd]: ...


class _RateLimiter:
    def __init__(self, per_minute: int) -> None:
        self.per_minute = max(per_minute, 1)
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = time.monotonic()
            while self._calls and now - self._calls[0] > 60:
                self._calls.popleft()
            if len(self._calls) >= self.per_minute:
                wait = 60 - (now - self._calls[0]) + 0.05
                time.sleep(max(wait, 0.0))
                now = time.monotonic()
                while self._calls and now - self._calls[0] > 60:
                    self._calls.popleft()
            self._calls.append(time.monotonic())


class ApiFootballClient:
    def __init__(self, db, per_minute: int | None = None) -> None:
        self.db = db
        self.limiter = _RateLimiter(per_minute or settings.api_football_rate_limit_per_min)
        if not settings.api_football_key:
            raise ApiFootballError(
                "API_FOOTBALL_KEY is not configured. Set it in backend/.env."
            )

    def get(self, path: str, params: dict | None = None, ttl_seconds: int | None = None) -> dict:
        from app.models import ApiCache

        params = {k: v for k, v in (params or {}).items() if v is not None}
        cache_key = f"{path}?{json.dumps(params, sort_keys=True)}"
        ttl = ttl_seconds if ttl_seconds is not None else settings.api_cache_ttl_seconds

        row = self.db.execute(select(ApiCache).where(ApiCache.cache_key == cache_key)).scalar_one_or_none()
        if row is not None:
            fetched = as_utc(row.fetched_at)
            if fetched and datetime.now(timezone.utc) - fetched < timedelta(seconds=ttl):
                return json.loads(row.payload)

        self.limiter.acquire()
        try:
            response = httpx.get(
                f"{settings.api_football_host.rstrip('/')}{path}",
                headers={"x-apisports-key": settings.api_football_key},
                params=params,
                timeout=30.0,
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPError as exc:
            raise ApiFootballError(f"API-Football request failed: {exc}") from exc

        errors = payload.get("errors")
        if errors:
            raise ApiFootballError(f"API-Football error: {errors}")

        serialized = json.dumps(payload)
        if row is None:
            self.db.add(ApiCache(cache_key=cache_key, payload=serialized, fetched_at=utc_naive_now()))
        else:
            row.payload = serialized
            row.fetched_at = utc_naive_now()
        self.db.commit()
        return payload


def _parse_fixture(item: dict) -> ProviderFixture:
    fixture = item.get("fixture", {})
    league = item.get("league", {})
    teams = item.get("teams", {})
    goals = item.get("goals", {})
    kickoff = fixture.get("date")
    kickoff_at = (
        datetime.fromisoformat(kickoff.replace("Z", "+00:00")) if kickoff else datetime.now(timezone.utc)
    )
    status_short = (fixture.get("status") or {}).get("short", "NS")
    return ProviderFixture(
        api_id=int(fixture.get("id")),
        kickoff_at=kickoff_at.astimezone(timezone.utc),
        competition_api_id=league.get("id"),
        competition_name=league.get("name") or "Unknown competition",
        country=league.get("country"),
        season=str(league.get("season")) if league.get("season") is not None else None,
        round=league.get("round"),
        venue=(fixture.get("venue") or {}).get("name"),
        home_api_id=(teams.get("home") or {}).get("id"),
        home_name=(teams.get("home") or {}).get("name") or "Home",
        away_api_id=(teams.get("away") or {}).get("id"),
        away_name=(teams.get("away") or {}).get("name") or "Away",
        status=STATUS_MAP.get(status_short, "SCHEDULED"),
        home_goals=goals.get("home"),
        away_goals=goals.get("away"),
    )


class ApiFootballProvider:
    """Thin provider adapter over the API-Football REST endpoints."""

    def __init__(self, client: ApiFootballClient) -> None:
        self.client = client

    def _day_fixtures(self, day: date, ttl_seconds: int = 900) -> list[ProviderFixture]:
        payload = self.client.get(
            "/fixtures", {"date": day.isoformat(), "timezone": "Africa/Blantyre"}, ttl_seconds=ttl_seconds
        )
        return [_parse_fixture(item) for item in payload.get("response", [])]

    def fixtures(self, day: date) -> list[ProviderFixture]:
        return [f for f in self._day_fixtures(day) if f.status not in ("FINISHED",)]

    def results(self, day: date) -> list[ProviderFixture]:
        # Includes finished matches; recently finished fixtures are re-checked
        # with a short cache so settlement is timely.
        return [f for f in self._day_fixtures(day, ttl_seconds=120) if f.status == "FINISHED"]

    def odds(self, fixture_api_id: int) -> list[ProviderOdd]:
        payload = self.client.get("/odds", {"fixture": fixture_api_id}, ttl_seconds=300)
        best: dict[str, ProviderOdd] = {}
        for item in payload.get("response", []):
            for bookmaker in item.get("bookmakers", []):
                book_name = bookmaker.get("name", "unknown")
                for bet in bookmaker.get("bets", []):
                    for value in bet.get("values", []):
                        code = map_bet_to_market(bet.get("name", ""), str(value.get("value", "")))
                        if not code:
                            continue
                        try:
                            price = float(value.get("odd"))
                        except (TypeError, ValueError):
                            continue
                        if price <= 1.0:
                            continue
                        if code not in best or price > best[code].price:
                            best[code] = ProviderOdd(market=code, price=price, bookmaker=book_name)
        return list(best.values())


# ------------------------------------------------------------------ mapping
_IGNORED_BET_FRAGMENTS = ("first half", "second half", "corners", "cards", "booking", "penalty")


def _normalise(text: str) -> str:
    return " ".join(text.strip().lower().replace("_", " ").split())


def map_bet_to_market(bet_name: str, raw_value: str) -> str | None:
    """Map an API-Football bet name/value pair onto a catalogued market."""
    name = _normalise(bet_name)
    value = _normalise(raw_value)
    if any(fragment in name for fragment in _IGNORED_BET_FRAGMENTS):
        return None
    compact = value.replace(" ", "")

    if name in ("match winner", "1x2", "home/away win", "winner"):
        return {"home": "home_win", "draw": "draw", "x": "draw", "away": "away_win"}.get(compact)

    if name == "double chance":
        return {
            "home/draw": "dc_1x",
            "1/x": "dc_1x",
            "draw/home": "dc_1x",
            "draw/away": "dc_x2",
            "x/2": "dc_x2",
            "away/draw": "dc_x2",
            "home/away": "dc_12",
            "1/2": "dc_12",
            "away/home": "dc_12",
        }.get(compact)

    if name == "draw no bet":
        return {"home": "dnb_home", "away": "dnb_away"}.get(compact)

    if name in ("both teams score", "both teams to score"):
        return {"yes": "btts_yes", "no": "btts_no"}.get(compact)

    if name in ("goals over/under", "total goals over/under", "over/under"):
        if compact.startswith("over"):
            return {"over1.5": "over_1_5", "over2.5": "over_2_5", "over3.5": "over_3_5"}.get(compact)
        if compact.startswith("under"):
            return {"under1.5": "under_1_5", "under2.5": "under_2_5", "under3.5": "under_3_5"}.get(compact)
        return None

    if name in ("home team total goals", "home team total"):
        return "home_over_0_5" if compact in ("over0.5", "0.5+") else None

    if name in ("away team total goals", "away team total"):
        return "away_over_0_5" if compact in ("over0.5", "0.5+") else None

    return None


def build_provider(db) -> Provider | None:
    """Live provider when a key is configured, otherwise None (demo/DB mode)."""
    if settings.demo_mode or not settings.api_football_key:
        return None
    return ApiFootballProvider(ApiFootballClient(db))
