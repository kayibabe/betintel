"""Calibration tests."""

from __future__ import annotations

import numpy as np

from app.services.calibration import (
    Calibrator,
    brier_score,
    calibration_curve,
    expected_calibration_error,
    log_loss,
)


def test_identity_below_minimum_sample():
    calibrator = Calibrator.fit([0.5] * 10, [1.0] * 10, min_samples=100)
    assert calibrator.method == "identity"
    assert calibrator.apply(0.5) == 0.5


def test_isotonic_is_monotonic_and_bounded():
    rng = np.random.default_rng(0)
    probabilities = rng.uniform(0.2, 0.9, 600)
    outcomes = (rng.uniform(size=600) < probabilities).astype(float)
    calibrator = Calibrator.fit(list(probabilities), list(outcomes), min_samples=100)
    assert calibrator.method == "isotonic"
    grid = [0.1, 0.3, 0.5, 0.7, 0.9]
    mapped = [calibrator.apply(p) for p in grid]
    assert mapped == sorted(mapped)
    assert all(0 < value < 1 for value in mapped)


def test_calibrator_roundtrip():
    calibrator = Calibrator(x=[0.2, 0.6], y=[0.1, 0.7], method="isotonic", sample=200)
    restored = Calibrator.from_dict(calibrator.to_dict())
    assert restored.method == "isotonic"
    assert restored.apply(0.6) == 0.7


def test_metric_sanity():
    assert brier_score([0.5], [1.0]) == 0.25
    assert 0 < log_loss([0.5], [1.0]) < 1
    assert expected_calibration_error([0.5] * 100, [1.0] * 50 + [0.0] * 50) == 0.0

    rng = np.random.default_rng(1)
    probabilities = rng.uniform(size=2000)
    outcomes = (rng.uniform(size=2000) < probabilities).astype(float)
    assert expected_calibration_error(list(probabilities), list(outcomes)) < 0.05

    curve = calibration_curve([0.11, 0.12, 0.81, 0.82], [0.0, 0.0, 1.0, 1.0])
    assert len(curve) == 2
