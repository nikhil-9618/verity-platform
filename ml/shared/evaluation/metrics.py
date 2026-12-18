"""Scientific metrics and threshold calibration shared by audio and video.

All thresholds are derived from labelled validation data. Nothing here merges
audio and video predictions.
"""
from __future__ import annotations

from typing import Any

import numpy as np
from scipy.optimize import minimize_scalar
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)


def _safe(value: Any) -> float | None:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(value):
        return None
    return round(value, 6)


def _padded_curves(fpr: np.ndarray, tpr: np.ndarray, thresholds: np.ndarray, max_points: int = 120) -> dict:
    """Return ROC points for plotting, always including first and last point."""
    if len(fpr) > max_points:
        idx = np.unique(np.linspace(0, len(fpr) - 1, max_points).round().astype(int))
        fpr, tpr, thresholds = fpr[idx], tpr[idx], thresholds[idx]
    return {
        "fpr": [round(float(v), 5) for v in fpr],
        "tpr": [round(float(v), 5) for v in tpr],
        "thresholds": [_safe(t) for t in thresholds],
    }


def compute_metrics(
    y_true: list[int] | np.ndarray,
    y_score: list[float] | np.ndarray,
    threshold: float = 0.5,
) -> dict:
    """Binary metrics for label 1 = manipulated/suspicious, label 0 = genuine.

    FAR is the false-accept rate (genuine items called suspicious).
    FRR is the false-reject rate (manipulated items called genuine).
    """
    y_true = np.asarray(y_true).astype(int)
    y_score = np.asarray(y_score, dtype=float)
    if len(y_true) == 0 or len(y_true) != len(y_score):
        raise ValueError("y_true and y_score must be non-empty and the same length")

    y_pred = (y_score >= threshold).astype(int)
    labels = [0, 1]
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    tn, fp, fn, tp = [int(v) for v in cm.ravel()]
    far = fp / (fp + tn) if (fp + tn) else None
    frr = fn / (fn + tp) if (fn + tp) else None

    result: dict[str, Any] = {
        "samples": int(len(y_true)),
        "threshold": _safe(threshold),
        "accuracy": _safe(accuracy_score(y_true, y_pred)),
        "precision": _safe(precision_score(y_true, y_pred, zero_division=0)),
        "recall": _safe(recall_score(y_true, y_pred, zero_division=0)),
        "f1": _safe(f1_score(y_true, y_pred, zero_division=0)),
        "far": _safe(far),
        "frr": _safe(frr),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "roc_auc": None,
        "average_precision": None,
        "eer": None,
        "eer_threshold": None,
        "roc": None,
    }
    if len(np.unique(y_true)) == 2:
        fpr, tpr, thresholds = roc_curve(y_true, y_score, drop_intermediate=False)
        fnr = 1.0 - tpr
        eer_idx = int(np.argmin(np.abs(fpr - fnr)))
        result.update(
            {
                "roc_auc": _safe(roc_auc_score(y_true, y_score)),
                "average_precision": _safe(average_precision_score(y_true, y_score)),
                "eer": _safe((fpr[eer_idx] + fnr[eer_idx]) / 2.0),
                "eer_threshold": _safe(thresholds[eer_idx]),
                "roc": _padded_curves(fpr, tpr, thresholds),
            }
        )
    return result


def calibrate_thresholds(
    y_true: list[int] | np.ndarray,
    y_score: list[float] | np.ndarray,
    target_far: float = 0.05,
    target_frr: float = 0.05,
) -> dict:
    """Choose operating points on validation data.

    threshold_high: smallest score threshold for which validation FAR <= target_far.
    threshold_low:  largest score threshold for which validation FRR <= target_frr.
    Scores between the two thresholds are INCONCLUSIVE.

    If the targets overlap, both thresholds fall back to the equal-error-rate
    point, which is also derived from validation data.
    """
    y_true = np.asarray(y_true).astype(int)
    y_score = np.asarray(y_score, dtype=float)
    if len(y_true) < 2 or len(np.unique(y_true)) < 2:
        raise ValueError("Threshold calibration needs both classes in validation data")

    # Build candidate cut points between observed scores. This avoids degenerate
    # ROC thresholds when validation scores saturate at 0 or 1.
    uniq = np.unique(y_score)
    mids = (uniq[:-1] + uniq[1:]) / 2.0 if len(uniq) > 1 else np.array([], dtype=float)
    candidates = np.unique(
        np.clip(
            np.concatenate(([uniq[0] - 1e-6], mids, [uniq[-1] + 1e-6])),
            0.0,
            1.0,
        )
    )
    pos = y_true == 1
    neg = y_true == 0

    def rates(t: float) -> tuple[float, float]:
        pred = y_score >= t
        far = float(np.sum(pred & neg)) / max(int(np.sum(neg)), 1)
        fnr = float(np.sum((~pred) & pos)) / max(int(np.sum(pos)), 1)
        return far, fnr

    high_candidates = [float(t) for t in candidates if rates(float(t))[0] <= target_far]
    low_candidates = [float(t) for t in candidates if rates(float(t))[1] <= target_frr]
    if high_candidates and low_candidates:
        high = min(high_candidates)
        low = max(low_candidates)
        if low < high:
            return {
                "threshold_low": _safe(low),
                "threshold_high": _safe(high),
                "calibration_method": "validation_roc_far_frr",
                "target_far": target_far,
                "target_frr": target_frr,
            }

    # Fallback: operating point that equalizes FAR and FRR on validation data.
    scored = [(abs(rates(float(t))[0] - rates(float(t))[1]), abs(float(t) - 0.5), float(t)) for t in candidates]
    _, _, eer_threshold = min(scored)
    return {
        "threshold_low": _safe(eer_threshold),
        "threshold_high": _safe(eer_threshold),
        "calibration_method": "validation_eer_fallback",
        "target_far": target_far,
        "target_frr": target_frr,
        "note": "A single operating point is used when validation data do not support a separate INCONCLUSIVE band.",
    }


def fit_temperature(logits: list[float] | np.ndarray, y_true: list[int] | np.ndarray) -> float:
    """Fit a scalar temperature on validation logits (Platt scaling style)."""
    logits = np.asarray(logits, dtype=float)
    y_true = np.asarray(y_true, dtype=float)
    if len(logits) < 2 or len(np.unique(y_true)) < 2:
        return 1.0

    def loss(log_t: float) -> float:
        t = float(np.exp(log_t))
        z = np.clip(logits / t, -30.0, 30.0)
        p = 1.0 / (1.0 + np.exp(-z))
        eps = 1e-7
        nll = float(-np.mean(y_true * np.log(p + eps) + (1 - y_true) * np.log(1 - p + eps)))
        # Mild regularisation toward T=1 prevents collapse to extreme confidence
        # on small validation sets.
        return nll + 0.01 * log_t * log_t

    res = minimize_scalar(loss, bounds=(-0.693, 1.609), method="bounded")  # T in [0.5, 5.0]
    return float(np.exp(res.x)) if res.success else 1.0


def score_from_logits(logits: np.ndarray | list[float], temperature: float = 1.0) -> np.ndarray:
    z = np.clip(np.asarray(logits, dtype=float) / max(temperature, 1e-3), -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-z))
