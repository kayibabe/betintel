"""Value, edge and tier gating.

Every selection is framed as expected value, never as a promise of profit:

    implied probability = 1 / odds
    edge                = p_model - p_book
    EV                  = p_model * odds - 1
    fair odds           = 1 / p_model

Tiers are gates, not guarantees. A model that cannot prove itself stays in
Tier C (research / paper only), and a day with no qualified value produces
"NO BET TODAY" instead of forced tickets.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings


@dataclass(frozen=True)
class ValueEstimate:
    probability: float
    odds: float
    implied_probability: float
    edge: float
    expected_value: float
    fair_odds: float
    kelly_fraction: float

    @property
    def is_positive(self) -> bool:
        return self.expected_value > 0


def estimate(probability: float, odds: float, kelly_fraction: float = 0.25) -> ValueEstimate:
    probability = max(0.0, min(1.0, probability))
    odds = max(odds, 1.0)
    implied = 1.0 / odds
    full_kelly = (probability * odds - 1.0) / (odds - 1.0) if odds > 1.0 else 0.0
    return ValueEstimate(
        probability=probability,
        odds=odds,
        implied_probability=implied,
        edge=probability - implied,
        expected_value=probability * odds - 1.0,
        fair_odds=1.0 / probability if probability > 0 else float("inf"),
        kelly_fraction=max(0.0, full_kelly) * kelly_fraction,
    )


def reliability_score(sample: int, calibration_error: float | None) -> float:
    """0..1 confidence in a probability, from sample size and calibration."""
    sample_factor = sample / (sample + 100.0) if sample > 0 else 0.0
    error = calibration_error if calibration_error is not None else 0.1
    calibration_factor = max(0.0, 1.0 - min(error, 0.2) / 0.2)
    return round(sample_factor * calibration_factor, 4)


def assign_tier(
    probability: float,
    expected_value: float,
    edge: float,
    historical_roi: float | None,
    historical_sample: int,
    settings: Settings,
) -> str:
    """Return A, B, C (research only) or UNQUALIFIED."""
    if expected_value < settings.ev_threshold or edge < settings.min_edge:
        return "UNQUALIFIED"
    roi = historical_roi if historical_roi is not None else 0.0
    if (
        probability >= settings.tier_a_min_probability
        and expected_value >= settings.tier_a_min_ev
        and roi >= settings.tier_a_min_roi
        and historical_sample >= settings.tier_a_min_sample
    ):
        return "A"
    if (
        probability >= settings.tier_b_min_probability
        and expected_value >= settings.tier_b_min_ev
        and roi >= settings.tier_b_min_roi
        and historical_sample >= settings.tier_b_min_sample
    ):
        return "B"
    return "C"


def status_for_tier(tier: str) -> str:
    return {
        "A": "QUALIFIED",
        "B": "QUALIFIED",
        "C": "RESEARCH",
        "UNQUALIFIED": "NO_VALUE",
    }.get(tier, "RESEARCH")


def fractional_kelly(probability: float, odds: float, fraction: float = 0.25, cap: float = 0.03) -> float:
    """Fractional Kelly stake as a fraction of bankroll, capped."""
    if odds <= 1.0 or probability <= 0.0:
        return 0.0
    full = (probability * odds - 1.0) / (odds - 1.0)
    return max(0.0, min(full * fraction, cap))
