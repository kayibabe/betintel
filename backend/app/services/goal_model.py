"""Honest probability engine.

Goal model:
  * Elo ratings updated chronologically from results (with home advantage).
  * Time-decayed attack / defence strengths, shrunk towards the league mean.
  * Expected goals per side -> a joint score matrix using Negative Binomial
    marginals (falls back to Poisson when variance <= mean) with a Dixon-Coles
    low-score correction.
  * Every market probability is derived from that one score matrix through the
    shared market catalogue, so pricing and settlement can never disagree.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from scipy.stats import nbinom, poisson

from app.services.markets import MARKETS, LOST, VOID, WON

_EPS = 1e-12
_MAX_ELO_ADJUSTMENT = 0.15


@dataclass(frozen=True)
class MatchResult:
    played_on: date
    home_team: str
    away_team: str
    home_goals: int
    away_goals: int


@dataclass
class TeamStrength:
    elo: float = 1500.0
    attack: float = 1.0
    defence: float = 1.0
    matches: int = 0


def _poisson_pmf(mu: float, k_max: int) -> np.ndarray:
    return poisson.pmf(np.arange(k_max + 1), max(mu, _EPS))


def _nb_pmf(mu: float, theta: float, k_max: int) -> np.ndarray:
    """Negative Binomial with mean mu and variance mu + mu^2/theta."""
    if theta is None or theta <= 0 or theta > 1e5:
        return _poisson_pmf(mu, k_max)
    p = theta / (theta + mu)
    return nbinom.pmf(np.arange(k_max + 1), theta, p)


@dataclass
class GoalModel:
    teams: dict[str, TeamStrength] = field(default_factory=dict)
    home_goals_avg: float = 1.45
    away_goals_avg: float = 1.15
    rho: float = -0.03
    dispersion: float = 50.0
    matches_seen: int = 0
    max_goals: int = 10

    # ------------------------------------------------------------------ fit
    @classmethod
    def fit(
        cls,
        matches: list[MatchResult],
        *,
        half_life_days: int = 180,
        shrinkage_matches: float = 8.0,
        home_advantage_elo: float = 65.0,
        rho: float = -0.03,
        max_goals: int = 10,
        reference_date: date | None = None,
    ) -> "GoalModel":
        matches = sorted(matches, key=lambda m: m.played_on)
        if not matches:
            return cls(rho=rho, max_goals=max_goals)

        reference_date = reference_date or matches[-1].played_on
        teams: dict[str, TeamStrength] = {}

        def strength(name: str) -> TeamStrength:
            return teams.setdefault(name, TeamStrength())

        # 1) Chronological Elo.
        for m in matches:
            home = strength(m.home_team)
            away = strength(m.away_team)
            expected_home = 1.0 / (1.0 + 10 ** (-((home.elo + home_advantage_elo) - away.elo) / 400.0))
            if m.home_goals > m.away_goals:
                actual = 1.0
            elif m.home_goals == m.away_goals:
                actual = 0.5
            else:
                actual = 0.0
            margin = 1.0 + min(abs(m.home_goals - m.away_goals), 3) * 0.25
            delta = 20.0 * margin * (actual - expected_home)
            home.elo += delta
            away.elo -= delta
            home.matches += 1
            away.matches += 1

        # 2) Time-decayed goals for/against.
        totals: dict[str, list[float]] = {}
        league_home = league_away = weight_sum = 0.0
        for m in matches:
            age = max((reference_date - m.played_on).days, 0)
            w = 0.5 ** (age / max(half_life_days, 1))
            league_home += m.home_goals * w
            league_away += m.away_goals * w
            weight_sum += w
            for team, gf, ga in (
                (m.home_team, m.home_goals, m.away_goals),
                (m.away_team, m.away_goals, m.home_goals),
            ):
                acc = totals.setdefault(team, [0.0, 0.0, 0.0])
                acc[0] += gf * w
                acc[1] += ga * w
                acc[2] += w

        home_avg = league_home / weight_sum if weight_sum else 1.45
        away_avg = league_away / weight_sum if weight_sum else 1.15
        league_avg = max((home_avg + away_avg) / 2.0, 0.2)
        k = max(shrinkage_matches, 0.0)

        # 3) Shrunk attack / defence (1.0 == league average).
        for name, (gf, ga, wsum) in totals.items():
            team = strength(name)
            team.attack = (gf / league_avg + k) / (wsum + k)
            team.defence = (ga / league_avg + k) / (wsum + k)

        # 4) Overdispersion from the weighted goal distribution.
        goals = np.array([g for m in matches for g in (m.home_goals, m.away_goals)], dtype=float)
        mean_g = float(goals.mean()) if goals.size else 0.0
        var_g = float(goals.var()) if goals.size else 0.0
        dispersion = mean_g**2 / (var_g - mean_g) if var_g > mean_g + _EPS else 1e6
        dispersion = float(np.clip(dispersion, 2.0, 1e6))

        return cls(
            teams=teams,
            home_goals_avg=float(np.clip(home_avg, 0.2, 4.0)),
            away_goals_avg=float(np.clip(away_avg, 0.2, 4.0)),
            rho=rho,
            dispersion=dispersion,
            matches_seen=len(matches),
            max_goals=max_goals,
        )

    # ------------------------------------------------------------- predict
    def _team(self, name: str) -> TeamStrength:
        return self.teams.get(name, TeamStrength())

    def expected_goals(self, home_team: str, away_team: str, home_advantage_elo: float = 65.0) -> tuple[float, float]:
        home = self._team(home_team)
        away = self._team(away_team)
        lam_home = self.home_goals_avg * home.attack * away.defence
        lam_away = self.away_goals_avg * away.attack * home.defence

        elo_diff = (home.elo + home_advantage_elo) - away.elo
        adjustment = math.exp(max(-1.0, min(1.0, elo_diff / 1600.0)))
        adjustment = max(1.0 - _MAX_ELO_ADJUSTMENT, min(1.0 + _MAX_ELO_ADJUSTMENT, adjustment))
        lam_home *= adjustment
        lam_away /= adjustment
        return (
            float(np.clip(lam_home, 0.15, 4.5)),
            float(np.clip(lam_away, 0.15, 4.5)),
        )

    def score_matrix(self, home_team: str, away_team: str) -> np.ndarray:
        lam_home, lam_away = self.expected_goals(home_team, away_team)
        n = self.max_goals + 1
        home_pmf = _nb_pmf(lam_home, self.dispersion, self.max_goals)
        away_pmf = _nb_pmf(lam_away, self.dispersion, self.max_goals)
        matrix = np.outer(home_pmf, away_pmf)

        # Dixon-Coles low-score correction.
        rho = self.rho
        matrix[0, 0] *= max(1.0 - lam_home * lam_away * rho, _EPS)
        matrix[0, 1] *= max(1.0 + lam_home * rho, _EPS)
        matrix[1, 0] *= max(1.0 + lam_away * rho, _EPS)
        matrix[1, 1] *= max(1.0 - rho, _EPS)
        total = matrix.sum()
        return matrix / total if total > 0 else matrix

    def total_goals_distribution(self, home_team: str, away_team: str) -> np.ndarray:
        matrix = self.score_matrix(home_team, away_team)
        n = matrix.shape[0]
        totals = np.zeros(2 * n - 1)
        for h in range(n):
            for a in range(n):
                totals[h + a] += matrix[h, a]
        return totals

    def market_probabilities(self, home_team: str, away_team: str) -> dict[str, float]:
        """Probability for every catalogued market, from the shared matrix."""
        return market_probabilities_from_matrix(self.score_matrix(home_team, away_team))

    def top_scorelines(self, home_team: str, away_team: str, limit: int = 5) -> list[dict]:
        matrix = self.score_matrix(home_team, away_team)
        flat = [
            {"score": f"{h}-{a}", "probability": float(matrix[h, a])}
            for h in range(matrix.shape[0])
            for a in range(matrix.shape[0])
        ]
        flat.sort(key=lambda item: item["probability"], reverse=True)
        return flat[:limit]

    @property
    def version(self) -> str:
        return f"dc-v1-{self.matches_seen}m"


def market_probabilities_from_matrix(matrix: np.ndarray) -> dict[str, float]:
    """Derive every catalogued market probability from one score matrix.

    Void outcomes (e.g. a draw on Draw No Bet) are removed from the
    denominator, matching how the market is settled.
    """
    n = matrix.shape[0]
    probabilities: dict[str, float] = {}
    for code, market in MARKETS.items():
        won = lost = 0.0
        for h in range(n):
            for a in range(n):
                p = float(matrix[h, a])
                outcome = market.outcome(h, a)
                if outcome == WON:
                    won += p
                elif outcome == LOST:
                    lost += p
        denom = won + lost
        probabilities[code] = float(won / denom) if denom > _EPS else 0.0
    return probabilities
