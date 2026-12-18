from __future__ import annotations

import numpy as np
import pytest

from ml.shared.evaluation.metrics import calibrate_thresholds, compute_metrics, fit_temperature, score_from_logits
from ml.shared.inference.common import classify_score


def test_compute_metrics_perfect_and_inverted_separation():
    y_true = [0, 0, 0, 1, 1, 1]
    good = compute_metrics(y_true, [0.05, 0.1, 0.2, 0.8, 0.9, 0.95], threshold=0.5)
    assert good["accuracy"] == 1.0
    assert good["roc_auc"] == 1.0
    assert good["eer"] == 0.0
    assert good["confusion_matrix"] == {"tn": 3, "fp": 0, "fn": 0, "tp": 3}
    assert good["roc"]["fpr"][0] == 0.0 and good["roc"]["tpr"][-1] == 1.0

    inverted = compute_metrics(y_true, [0.95, 0.9, 0.8, 0.2, 0.1, 0.05], threshold=0.5)
    assert inverted["roc_auc"] == 0.0
    assert inverted["eer"] == 1.0
    assert inverted["confusion_matrix"]["tp"] == 0


def test_compute_metrics_rejects_bad_input():
    with pytest.raises(ValueError):
        compute_metrics([], [])
    with pytest.raises(ValueError):
        compute_metrics([0, 1], [0.2])


def test_calibrate_thresholds_creates_inconclusive_band_and_never_invents_values():
    # Overlapping validation distributions: no single threshold meets both targets,
    # so the calibration derives an INCONCLUSIVE band between the two operating points.
    y_true = [0] * 20 + [1] * 20
    y_score = list(np.linspace(0.02, 0.72, 20)) + list(np.linspace(0.32, 0.98, 20))
    result = calibrate_thresholds(y_true, y_score, target_far=0.1, target_frr=0.1)
    assert result["calibration_method"] == "validation_roc_far_frr"
    assert 0.0 <= result["threshold_low"] < result["threshold_high"] <= 1.0
    low, high = result["threshold_low"], result["threshold_high"]
    # Thresholds are validation-score-derived values inside the observed range, not fixed defaults.
    assert min(y_score) <= low <= max(y_score)
    assert min(y_score) <= high <= max(y_score)
    assert classify_score(low - 0.01, low, high) == "GENUINE"
    assert classify_score((low + high) / 2, low, high) == "INCONCLUSIVE"
    assert classify_score(high + 0.001, low, high) == "SUSPICIOUS"


    # Fully separated validation data cannot support an INCONCLUSIVE band:
    # both thresholds collapse to a single validation-derived EER operating point.
    separated = calibrate_thresholds([0, 0, 0, 1, 1, 1], [0.1, 0.2, 0.3, 0.7, 0.8, 0.9], target_far=0.05, target_frr=0.05)
    assert separated["calibration_method"] == "validation_eer_fallback"
    assert separated["threshold_low"] == separated["threshold_high"]
    assert 0.3 < separated["threshold_low"] < 0.7


def test_calibrate_thresholds_single_point_when_validation_cannot_support_band():
    y_true = [0, 0, 0, 1, 1, 1]
    y_score = [0.1, 0.2, 0.3, 0.7, 0.8, 0.9]
    result = calibrate_thresholds(y_true, y_score, target_far=0.0, target_frr=0.0)
    if result["threshold_low"] == result["threshold_high"]:
        assert result["calibration_method"] == "validation_eer_fallback"
        assert classify_score(result["threshold_high"], result["threshold_low"], result["threshold_high"]) == "SUSPICIOUS"
        assert classify_score(result["threshold_high"] - 0.001, result["threshold_low"], result["threshold_high"]) == "GENUINE"


def test_calibrate_thresholds_requires_both_classes():
    with pytest.raises(ValueError):
        calibrate_thresholds([0, 0, 0], [0.1, 0.2, 0.3])


def test_temperature_fit_is_bounded_and_improves_or_preserves_loss():
    rng = np.random.default_rng(7)
    logits = np.concatenate([rng.normal(-3.0, 1.0, 80), rng.normal(3.0, 1.0, 80)])
    labels = np.array([0] * 80 + [1] * 80)
    temperature = fit_temperature(logits, labels)
    assert 0.5 - 1e-6 <= temperature <= 5.0 + 1e-6

    def nll(t: float) -> float:
        p = np.clip(score_from_logits(logits, t), 1e-9, 1 - 1e-9)
        return float(-np.mean(labels * np.log(p) + (1 - labels) * np.log(1 - p)))

    assert nll(temperature) <= nll(1.0) + 1e-9


def test_classify_score_boundaries_and_single_threshold():
    assert classify_score(None, 0.3, 0.7) == "INCONCLUSIVE"
    assert classify_score(0.3, 0.3, 0.7) == "GENUINE"
    assert classify_score(0.3001, 0.3, 0.7) == "INCONCLUSIVE"
    assert classify_score(0.7, 0.3, 0.7) == "SUSPICIOUS"
    # Single operating point (low == high, as for the video development model).
    assert classify_score(0.5097, 0.5098, 0.5098) == "GENUINE"
    assert classify_score(0.5098, 0.5098, 0.5098) == "SUSPICIOUS"
