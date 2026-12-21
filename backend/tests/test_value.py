"""Market settlement and value/tier gating tests."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.services.markets import LOST, VOID, WON, get_market
from app.services.value import assign_tier, estimate, fractional_kelly


def test_goal_markets_settle_exactly():
    assert get_market("over_2_5").outcome(2, 1) == WON
    assert get_market("over_2_5").outcome(1, 1) == LOST
    assert get_market("under_2_5").outcome(1, 1) == WON
    assert get_market("under_3_5").outcome(2, 2) == LOST
    assert get_market("over_1_5").outcome(1, 1) == WON


def test_btts_and_dnb_settle_exactly():
    assert get_market("btts_yes").outcome(2, 1) == WON
    assert get_market("btts_no").outcome(2, 1) == LOST
    assert get_market("btts_no").outcome(3, 0) == WON
    assert get_market("dnb_home").outcome(1, 1) == VOID
    assert get_market("dnb_home").outcome(2, 1) == WON
    assert get_market("dnb_home").outcome(0, 1) == LOST


def test_double_chance_settles_exactly():
    assert get_market("dc_1x").outcome(1, 1) == WON
    assert get_market("dc_x2").outcome(0, 2) == WON
    assert get_market("dc_12").outcome(0, 0) == LOST


def test_value_estimate_math():
    value = estimate(0.55, 2.0)
    assert value.implied_probability == pytest.approx(0.5)
    assert value.edge == pytest.approx(0.05)
    assert value.expected_value == pytest.approx(0.10)
    assert value.fair_odds == pytest.approx(1 / 0.55)
    assert value.kelly_fraction > 0


def test_negative_ev_has_no_kelly():
    value = estimate(0.40, 2.0)
    assert value.expected_value < 0
    assert value.kelly_fraction == 0


def test_tier_gates():
    s = Settings()
    # Unqualified: negative EV.
    assert assign_tier(0.9, -0.02, 0.1, 0.2, 500, s) == "UNQUALIFIED"
    # Tier C: positive EV but not enough validation.
    assert assign_tier(0.9, 0.08, 0.1, None, 0, s) == "C"
    # Tier A requires probability, EV, ROI and sample.
    assert assign_tier(0.85, 0.08, 0.1, 0.06, 250, s) == "A"
    # Tier B.
    assert assign_tier(0.70, 0.05, 0.05, 0.04, 160, s) == "B"
    # Fails the probability floor -> C.
    assert assign_tier(0.60, 0.05, 0.05, 0.04, 160, s) == "C"


def test_fractional_kelly_is_capped():
    stake = fractional_kelly(0.9, 3.0, fraction=1.0, cap=0.03)
    assert 0 <= stake <= 0.03
