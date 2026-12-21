"""Probability calibration.

Raw model probabilities are not honest until calibrated. We fit isotonic
regression per market once enough settled samples exist, and fall back to the
identity mapping below the minimum sample size (so we never pretend).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import numpy as np

_EPS = 1e-6


@dataclass
class Calibrator:
    x: list[float] = field(default_factory=list)
    y: list[float] = field(default_factory=list)
    method: str = "identity"
    sample: int = 0

    def apply(self, probability: float) -> float:
        p = min(max(float(probability), _EPS), 1.0 - _EPS)
        if self.method == "identity" or len(self.x) < 2:
            return p
        calibrated = float(np.interp(p, self.x, self.y))
        return min(max(calibrated, _EPS), 1.0 - _EPS)

    @classmethod
    def fit(cls, probabilities: list[float], outcomes: list[float], min_samples: int = 100) -> "Calibrator":
        if len(probabilities) != len(outcomes):
            raise ValueError("probabilities and outcomes must have the same length")
        n = len(probabilities)
        if n < min_samples:
            return cls(method="identity", sample=n)
        p = np.clip(np.asarray(probabilities, dtype=float), _EPS, 1 - _EPS)
        y = np.asarray(outcomes, dtype=float)
        try:
            from sklearn.isotonic import IsotonicRegression

            iso = IsotonicRegression(out_of_bounds="clip", y_min=_EPS, y_max=1 - _EPS)
            iso.fit(p, y)
            return cls(
                x=[float(v) for v in iso.X_thresholds_],
                y=[float(v) for v in iso.y_thresholds_],
                method="isotonic",
                sample=n,
            )
        except ImportError:  # pragma: no cover - sklearn is a declared dependency
            return cls(method="identity", sample=n)

    def to_dict(self) -> dict:
        return {"x": self.x, "y": self.y, "method": self.method, "sample": self.sample}

    @classmethod
    def from_dict(cls, payload: dict) -> "Calibrator":
        return cls(
            x=[float(v) for v in payload.get("x", [])],
            y=[float(v) for v in payload.get("y", [])],
            method=payload.get("method", "identity"),
            sample=int(payload.get("sample", 0)),
        )


def brier_score(probabilities: list[float], outcomes: list[float]) -> float:
    if not probabilities:
        return 0.0
    return float(np.mean((np.asarray(probabilities) - np.asarray(outcomes)) ** 2))


def log_loss(probabilities: list[float], outcomes: list[float]) -> float:
    if not probabilities:
        return 0.0
    p = np.clip(np.asarray(probabilities, dtype=float), _EPS, 1 - _EPS)
    y = np.asarray(outcomes, dtype=float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def expected_calibration_error(probabilities: list[float], outcomes: list[float], bins: int = 10) -> float:
    if not probabilities:
        return 0.0
    p = np.asarray(probabilities, dtype=float)
    y = np.asarray(outcomes, dtype=float)
    edges = np.linspace(0.0, 1.0, bins + 1)
    ece = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (p >= lo) & (p < hi) if hi < 1.0 else (p >= lo) & (p <= hi)
        if not mask.any():
            continue
        ece += mask.mean() * abs(y[mask].mean() - p[mask].mean())
    return float(ece)


def calibration_metrics(probabilities: list[float], outcomes: list[float]) -> dict:
    return {
        "brier": round(brier_score(probabilities, outcomes), 5),
        "log_loss": round(log_loss(probabilities, outcomes), 5),
        "ece": round(expected_calibration_error(probabilities, outcomes), 5),
        "sample": len(probabilities),
    }


# --------------------------------------------------------------------- store
def calibrator_key(market: str) -> str:
    return f"calibrator:{market}"


def save_calibrator(db, market: str, calibrator: Calibrator) -> None:
    from app.models import AppSetting

    row = db.get(AppSetting, calibrator_key(market))
    payload = json.dumps(calibrator.to_dict())
    if row:
        row.value = payload
    else:
        db.add(AppSetting(key=calibrator_key(market), value=payload))
    db.commit()


def load_calibrators(db) -> dict[str, Calibrator]:
    from sqlalchemy import select

    from app.models import AppSetting

    prefix = "calibrator:"
    rows = db.execute(select(AppSetting).where(AppSetting.key.like(prefix + "%"))).scalars()
    return {
        row.key[len(prefix):]: Calibrator.from_dict(json.loads(row.value))
        for row in rows
    }


def calibration_curve(probabilities: list[float], outcomes: list[float], bins: int = 10) -> list[dict]:
    """Decile table for the calibration view: predicted vs observed."""
    if not probabilities:
        return []
    p = np.asarray(probabilities, dtype=float)
    y = np.asarray(outcomes, dtype=float)
    edges = np.linspace(0.0, 1.0, bins + 1)
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (p >= lo) & (p < hi) if hi < 1.0 else (p >= lo) & (p <= hi)
        if not mask.any():
            continue
        rows.append(
            {
                "bin": f"{lo:.0%}-{hi:.0%}",
                "predicted": round(float(p[mask].mean()), 4),
                "observed": round(float(y[mask].mean()), 4),
                "count": int(mask.sum()),
            }
        )
    return rows
