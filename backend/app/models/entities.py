"""ORM entities for QwantEj Intelligence.

One database holds fixtures, odds snapshots, predictions, selections,
accumulator tickets and the performance ledger. Losing tickets are never
deleted: every generated ticket stays in history.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class Competition(Base, TimestampMixin):
    __tablename__ = "competitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    api_id: Mapped[int | None] = mapped_column(Integer, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    country: Mapped[str | None] = mapped_column(String(80))
    season: Mapped[str | None] = mapped_column(String(20))

    fixtures: Mapped[list["Fixture"]] = relationship(back_populates="competition")


class Team(Base, TimestampMixin):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(primary_key=True)
    api_id: Mapped[int | None] = mapped_column(Integer, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    country: Mapped[str | None] = mapped_column(String(80))
    elo: Mapped[float] = mapped_column(Float, default=1500.0)
    attack: Mapped[float] = mapped_column(Float, default=1.0)
    defence: Mapped[float] = mapped_column(Float, default=1.0)
    matches_played: Mapped[int] = mapped_column(Integer, default=0)


class Fixture(Base, TimestampMixin):
    __tablename__ = "fixtures"
    __table_args__ = (Index("ix_fixtures_kickoff_status", "kickoff_at", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    api_id: Mapped[int | None] = mapped_column(Integer, unique=True, index=True)
    competition_id: Mapped[int | None] = mapped_column(ForeignKey("competitions.id"))
    home_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    away_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    kickoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(24), default="SCHEDULED", index=True)
    home_goals: Mapped[int | None] = mapped_column(Integer)
    away_goals: Mapped[int | None] = mapped_column(Integer)
    season: Mapped[str | None] = mapped_column(String(20))
    round: Mapped[str | None] = mapped_column(String(80))
    venue: Mapped[str | None] = mapped_column(String(160))

    competition: Mapped["Competition | None"] = relationship(back_populates="fixtures")
    home_team: Mapped["Team"] = relationship(foreign_keys=[home_team_id])
    away_team: Mapped["Team"] = relationship(foreign_keys=[away_team_id])

    @property
    def is_finished(self) -> bool:
        return self.status == "FINISHED" and self.home_goals is not None and self.away_goals is not None

    @property
    def label(self) -> str:
        return f"{self.home_team.name} vs {self.away_team.name}"


class OddsSnapshot(Base):
    __tablename__ = "odds_snapshots"
    __table_args__ = (
        Index("ix_odds_fixture_market", "fixture_id", "market", "selection"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    fixture_id: Mapped[int] = mapped_column(ForeignKey("fixtures.id"), index=True)
    bookmaker: Mapped[str] = mapped_column(String(80), default="unknown")
    market: Mapped[str] = mapped_column(String(60), index=True)
    selection: Mapped[str] = mapped_column(String(60))
    price: Mapped[float] = mapped_column(Float)
    is_opening: Mapped[bool] = mapped_column(Boolean, default=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    fixture: Mapped["Fixture"] = relationship()


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        UniqueConstraint("fixture_id", "market", "model_version", name="uq_prediction_fixture_market_model"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    fixture_id: Mapped[int] = mapped_column(ForeignKey("fixtures.id"), index=True)
    model_name: Mapped[str] = mapped_column(String(60), default="dixon_coles")
    model_version: Mapped[str] = mapped_column(String(32), default="v1")
    market: Mapped[str] = mapped_column(String(60), index=True)
    raw_probability: Mapped[float] = mapped_column(Float)
    calibrated_probability: Mapped[float | None] = mapped_column(Float)
    fair_odds: Mapped[float] = mapped_column(Float)
    bookmaker_odds: Mapped[float | None] = mapped_column(Float)
    implied_probability: Mapped[float | None] = mapped_column(Float)
    edge: Mapped[float | None] = mapped_column(Float)
    expected_value: Mapped[float | None] = mapped_column(Float)
    data_quality: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    fixture: Mapped["Fixture"] = relationship()


class Selection(Base):
    """A single market selection considered for a given day."""

    __tablename__ = "selections"
    __table_args__ = (
        UniqueConstraint("fixture_id", "market", "selection_date", name="uq_selection_fixture_market_day"),
        Index("ix_selection_day_tier", "selection_date", "tier"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    fixture_id: Mapped[int] = mapped_column(ForeignKey("fixtures.id"), index=True)
    selection_date: Mapped[date] = mapped_column(Date, index=True)
    market: Mapped[str] = mapped_column(String(60), index=True)
    market_label: Mapped[str] = mapped_column(String(120))
    raw_probability: Mapped[float] = mapped_column(Float)
    calibrated_probability: Mapped[float] = mapped_column(Float)
    bookmaker_odds: Mapped[float] = mapped_column(Float)
    fair_odds: Mapped[float] = mapped_column(Float)
    implied_probability: Mapped[float] = mapped_column(Float)
    edge: Mapped[float] = mapped_column(Float)
    expected_value: Mapped[float] = mapped_column(Float)
    tier: Mapped[str] = mapped_column(String(16), default="C", index=True)
    status: Mapped[str] = mapped_column(String(24), default="RESEARCH")
    historical_hit_rate: Mapped[float | None] = mapped_column(Float)
    historical_roi: Mapped[float | None] = mapped_column(Float)
    historical_sample: Mapped[int] = mapped_column(Integer, default=0)
    reliability: Mapped[float] = mapped_column(Float, default=0.0)
    data_quality: Mapped[float] = mapped_column(Float, default=0.0)
    result: Mapped[str | None] = mapped_column(String(16), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    fixture: Mapped["Fixture"] = relationship()


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (Index("ix_ticket_day_band", "ticket_date", "band"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    band: Mapped[str] = mapped_column(String(24), index=True)
    band_label: Mapped[str] = mapped_column(String(60))
    ticket_date: Mapped[date] = mapped_column(Date, index=True)
    combined_odds: Mapped[float] = mapped_column(Float)
    ticket_probability: Mapped[float] = mapped_column(Float)
    expected_value: Mapped[float] = mapped_column(Float)
    stake: Mapped[float] = mapped_column(Float, default=1.0)
    status: Mapped[str] = mapped_column(String(16), default="PENDING", index=True)
    return_amount: Mapped[float | None] = mapped_column(Float)
    profit: Mapped[float | None] = mapped_column(Float)
    legs_count: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(Text)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    legs: Mapped[list["TicketLeg"]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan", order_by="TicketLeg.id"
    )


class TicketLeg(Base):
    __tablename__ = "ticket_legs"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    selection_id: Mapped[int | None] = mapped_column(ForeignKey("selections.id"))
    fixture_id: Mapped[int] = mapped_column(ForeignKey("fixtures.id"))
    market: Mapped[str] = mapped_column(String(60))
    market_label: Mapped[str] = mapped_column(String(120))
    fixture_label: Mapped[str] = mapped_column(String(200))
    kickoff_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    price: Mapped[float] = mapped_column(Float)
    probability: Mapped[float] = mapped_column(Float)
    result: Mapped[str | None] = mapped_column(String(16), index=True)

    ticket: Mapped["Ticket"] = relationship(back_populates="legs")
    selection: Mapped["Selection | None"] = relationship()


class ModelScore(Base):
    __tablename__ = "model_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    model_name: Mapped[str] = mapped_column(String(60), index=True)
    market: Mapped[str] = mapped_column(String(60), default="ALL")
    brier: Mapped[float | None] = mapped_column(Float)
    log_loss: Mapped[float | None] = mapped_column(Float)
    ece: Mapped[float | None] = mapped_column(Float)
    hit_rate: Mapped[float | None] = mapped_column(Float)
    roi: Mapped[float | None] = mapped_column(Float)
    sample: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BankrollLedger(Base):
    __tablename__ = "bankroll_ledger"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id"))
    stake: Mapped[float] = mapped_column(Float, default=0.0)
    profit: Mapped[float] = mapped_column(Float, default=0.0)
    balance: Mapped[float] = mapped_column(Float, default=0.0)
    note: Mapped[str | None] = mapped_column(String(200))


class ApiCache(Base):
    __tablename__ = "api_cache"

    id: Mapped[int] = mapped_column(primary_key=True)
    cache_key: Mapped[str] = mapped_column(String(240), unique=True, index=True)
    payload: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
