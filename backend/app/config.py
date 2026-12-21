"""Application configuration and Malawi-time (CAT) helpers."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict

CAT_TZ_NAME = "Africa/Blantyre"


class Settings(BaseSettings):
    """Runtime settings, overridable via environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    # Core
    app_name: str = "QwantEj Intelligence"
    app_env: str = "development"
    database_url: str = "sqlite:///./data/qwantej_intelligence.db"
    timezone: str = CAT_TZ_NAME
    secret_key: str = "change_me_in_production"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # API-Football
    api_football_key: str = ""
    api_football_host: str = "https://v3.football.api-sports.io"
    api_football_rate_limit_per_min: int = 300
    api_cache_ttl_seconds: int = 900

    # Automation
    enable_scheduler: bool = False
    demo_mode: bool = False

    # Goal model
    model_half_life_days: int = 180
    model_shrinkage_matches: float = 8.0
    home_advantage_elo: float = 65.0
    dixon_coles_rho: float = -0.03
    max_goals: int = 10

    # Value and tier gates
    min_edge: float = 0.03
    ev_threshold: float = 0.03
    tier_a_min_probability: float = 0.80
    tier_a_min_ev: float = 0.05
    tier_a_min_roi: float = 0.05
    tier_a_min_sample: int = 200
    tier_b_min_probability: float = 0.65
    tier_b_min_ev: float = 0.04
    tier_b_min_roi: float = 0.03
    tier_b_min_sample: int = 150
    min_calibration_samples: int = 100

    # Staking (fractions of bankroll unless noted)
    default_stake: float = 1.0
    kelly_fraction: float = 0.25
    max_exposure_per_event: float = 0.03
    max_daily_exposure: float = 0.15

    # Daily accumulator centre
    acca_bands: str = "3.00-5.00,5.00-10.00,10.00-"
    acca_min_legs: int = 3
    acca_max_legs: int = 5
    acca_max_per_band: int = 1
    acca_max_legs_per_league: int = 2

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def timezone_info(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def band_specs(self) -> list[tuple[float, float | None]]:
        """Parse ACCA_BANDS into [(min, max|None), ...]."""
        bands: list[tuple[float, float | None]] = []
        for raw in self.acca_bands.split(","):
            raw = raw.strip()
            if not raw:
                continue
            if "-" not in raw:
                continue
            low, high = raw.split("-", 1)
            bands.append((float(low), float(high) if high.strip() else None))
        return bands


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()


def cat_now() -> datetime:
    """Current time in Malawi time (CAT)."""
    return datetime.now(settings.timezone_info)


def cat_today() -> date:
    return cat_now().date()


def cat_day_bounds_utc(day: date) -> tuple[datetime, datetime]:
    """UTC bounds [start, end) of a CAT calendar day."""
    start_local = datetime.combine(day, time.min, tzinfo=settings.timezone_info)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=settings.timezone_info)
    return dt.astimezone(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    """Normalise a value read from the database (SQLite drops tzinfo)."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def utc_naive_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_cat(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(settings.timezone_info)
