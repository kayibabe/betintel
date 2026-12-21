"""Goal model and market derivation tests."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from app.services.goal_model import GoalModel, MatchResult, market_probabilities_from_matrix

TODAY = date(2026, 12, 21)


def _synthetic_matches(n: int = 60) -> list[MatchResult]:
    matches = []
    for i in range(n):
        day = TODAY - timedelta(days=n - i)
        if i % 2 == 0:
            matches.append(MatchResult(day, "Strong", "Weak", 3, 0))
        else:
            matches.append(MatchResult(day, "Weak", "Strong", 1, 2))
    return matches


@pytest.fixture(scope="module")
def model() -> GoalModel:
    return GoalModel.fit(_synthetic_matches(), reference_date=TODAY)


def test_score_matrix_is_a_probability_distribution(model):
    matrix = model.score_matrix("Strong", "Weak")
    assert matrix.shape == (model.max_goals + 1, model.max_goals + 1)
    assert (matrix >= 0).all()
    assert matrix.sum() == pytest.approx(1.0, abs=1e-9)


def test_stronger_team_is_favoured(model):
    probabilities = model.market_probabilities("Strong", "Weak")
    assert probabilities["home_win"] > probabilities["away_win"]
    assert probabilities["over_2_5"] > probabilities["under_2_5"]


def test_market_probabilities_are_coherent(model):
    p = model.market_probabilities("Strong", "Weak")
    assert p["home_win"] + p["draw"] + p["away_win"] == pytest.approx(1.0, abs=1e-9)
    assert p["over_2_5"] + p["under_2_5"] == pytest.approx(1.0, abs=1e-9)
    assert p["over_1_5"] + p["under_1_5"] == pytest.approx(1.0, abs=1e-9)
    assert p["btts_yes"] + p["btts_no"] == pytest.approx(1.0, abs=1e-9)
    assert p["dc_1x"] == pytest.approx(p["home_win"] + p["draw"], abs=1e-9)
    assert p["dc_x2"] == pytest.approx(p["draw"] + p["away_win"], abs=1e-9)
    assert p["dc_12"] == pytest.approx(p["home_win"] + p["away_win"], abs=1e-9)
    # Draw no bet is conditional on the match not being drawn.
    non_draw = p["home_win"] + p["away_win"]
    assert p["dnb_home"] == pytest.approx(p["home_win"] / non_draw, abs=1e-9)
    assert p["dnb_away"] == pytest.approx(p["away_win"] / non_draw, abs=1e-9)


def test_total_goals_distribution_sums_to_one(model):
    totals = model.total_goals_distribution("Strong", "Weak")
    assert totals.sum() == pytest.approx(1.0, abs=1e-9)


def test_empty_fit_returns_usable_defaults():
    model = GoalModel.fit([])
    lam_h, lam_a = model.expected_goals("A", "B")
    assert 0 < lam_h <= 4.5 and 0 < lam_a <= 4.5
    matrix = model.score_matrix("A", "B")
    assert matrix.sum() == pytest.approx(1.0, abs=1e-9)


def test_market_probabilities_from_matrix_handles_voids():
    matrix = np.zeros((4, 4))
    matrix[1, 1] = 0.5  # draw
    matrix[2, 1] = 0.5  # home win
    probabilities = market_probabilities_from_matrix(matrix)
    # Draw No Bet: only the home win is decisive.
    assert probabilities["dnb_home"] == pytest.approx(1.0)
    assert probabilities["dnb_away"] == pytest.approx(0.0)
