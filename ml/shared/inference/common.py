"""Helpers shared by independent audio and video inference."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

LABELS = ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE", "ERROR")

AUDIO_LIMITATIONS = [
    "Modern synthetic speech can be acoustically convincing. A low score does not prove that audio is genuine.",
    "This development calibration model was not trained on ASVspoof 2019/2021 or WaveFake. See model performance for its status.",
    "Audio classification is not identity verification. A cloned voice can imitate a real person.",
    "Background noise, compression, microphones and unseen synthesis systems can change scores.",
    "Segment results are model outputs, not proof of manipulation.",
]

VIDEO_LIMITATIONS = [
    "A deepfake-free video does not establish identity or authorization.",
    "This development calibration model was not trained on FaceForensics++, Celeb-DF, DFDC or WildDeepfake. See model performance for its status.",
    "A single suspicious frame is not proof that the whole video is manipulated. Video classification uses the median face-frame score.",
    "Face detection failure, small faces, occlusion, heavy compression and low resolution lead to INCONCLUSIVE or unreliable results.",
    "Temporal inconsistency flags are heuristic indicators, not a validated probability of manipulation.",
]


class ModelNotAvailable(RuntimeError):
    """Raised when a requested model checkpoint is missing or invalid."""


def classify_score(score: float | None, threshold_low: float, threshold_high: float) -> str:
    """Map a model score to a class using validation-derived thresholds.

    If validation produces a single operating point (low == high), there is no
    INCONCLUSIVE band: scores at or above the point are SUSPICIOUS, the rest are
    GENUINE. If low < high, scores between them are INCONCLUSIVE.
    """
    if score is None:
        return "INCONCLUSIVE"
    if threshold_low >= threshold_high:
        return "SUSPICIOUS" if score >= threshold_high else "GENUINE"
    if score >= threshold_high:
        return "SUSPICIOUS"
    if score <= threshold_low:
        return "GENUINE"
    return "INCONCLUSIVE"


def classify_provisional(
    score: float | None,
    threshold_low: float,
    threshold_high: float,
    margin: float = 0.0,
) -> str:
    """Classify one live window or frame with a grey zone around the threshold.

    Live capture adds codec, lighting and room-noise differences that the file
    calibration corpus does not contain. A score close to the operating point is
    not enough evidence for an alert, so the neutral band grows by margin.
    """
    margin = max(0.0, float(margin))
    return classify_score(score, float(threshold_low) - margin, float(threshold_high) + margin)


def load_metadata(path: Path) -> dict:
    path = Path(path)
    if not path.exists():
        raise ModelNotAvailable(f"Model metadata not found: {path.name}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ModelNotAvailable(f"Model metadata cannot be read: {exc}") from exc


def timed() -> float:
    return time.perf_counter()


def elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000.0, 2)


def finite_round(value: Any, digits: int = 4) -> float | None:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return round(value, digits)
