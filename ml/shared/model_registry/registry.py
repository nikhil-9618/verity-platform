"""Filesystem model registry.

Checkpoint files and metadata live outside the database. Each version has a
metadata JSON file and a weights file. Object storage (S3-compatible) can hold
the same layout in production; see docs/model-evaluation.md.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ARTIFACT_ROOT = ROOT / "ml" / "artifacts"

AUDIO_MODEL_FILES = {
    "aasist": ("audio/audio_aasist.pt", "audio/audio_aasist.metadata.json"),
    "cnn_logmel": ("audio/audio_cnn_logmel.pt", "audio/audio_cnn_logmel.metadata.json"),
    "rawnet2": ("audio/audio_rawnet2.pt", "audio/audio_rawnet2.metadata.json"),
}
VIDEO_MODEL_FILES = {
    "xception": ("video/video_xception.pt", "video/video_xception.metadata.json"),
    "efficientnet_b0": ("video/video_efficientnet_b0.pt", "video/video_efficientnet_b0.metadata.json"),
    "cnn_lstm": ("video/video_cnn_lstm.pt", "video/video_cnn_lstm.metadata.json"),
}

TOOLING_NOTE = " Manifest adapters and the evaluation protocol are in docs/BENCHMARK_PROTOCOL.md; no benchmark metrics are recorded yet."
AVAILABILITY_NOTES = {
    "asvspoof2019": "Not installed. Requires access agreement and a large download." + TOOLING_NOTE,
    "asvspoof2021": "Not installed. Requires access agreement and a large download." + TOOLING_NOTE,
    "wavefake": "Not installed. Public dataset download is not present in this workspace." + TOOLING_NOTE,
    "faceforensics++": "Not installed. Requires access request and license acceptance." + TOOLING_NOTE,
    "celeb-df": "Not installed. Requires license acceptance." + TOOLING_NOTE,
    "dfdc": "Not installed. Large dataset with access terms." + TOOLING_NOTE,
    "wilddeepfake": "Not installed. Access and licensing terms apply." + TOOLING_NOTE,
}


def artifact_root(override: str | None = None) -> Path:
    return Path(override) if override else DEFAULT_ARTIFACT_ROOT


def model_paths(media_type: str, architecture: str, root: str | None = None) -> tuple[Path, Path]:
    base = artifact_root(root)
    table = AUDIO_MODEL_FILES if media_type == "audio" else VIDEO_MODEL_FILES
    if architecture not in table:
        raise KeyError(f"Unknown {media_type} architecture: {architecture}")
    weights, metadata = table[architecture]
    return base / weights, base / metadata


def read_metadata(media_type: str, architecture: str, root: str | None = None) -> dict | None:
    _, meta_path = model_paths(media_type, architecture, root)
    if not meta_path.exists():
        return None
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def registry_summary(root: str | None = None) -> dict[str, Any]:
    """Return model status, metrics and dataset availability for the UI.

    This is descriptive metadata loaded from versioned artifact files. It never
    runs inference and never combines audio and video scores.
    """
    audio = []
    for arch in AUDIO_MODEL_FILES:
        weights, meta = model_paths("audio", arch, root)
        metadata = read_metadata("audio", arch, root)
        audio.append(_entry(arch, weights, meta, metadata))
    video = []
    for arch in VIDEO_MODEL_FILES:
        weights, meta = model_paths("video", arch, root)
        metadata = read_metadata("video", arch, root)
        video.append(_entry(arch, weights, meta, metadata))
    return {
        "audio": audio,
        "video": video,
        "datasets": AVAILABILITY_NOTES,
        "scientific_warning": (
            "A detector can score well on a familiar dataset and fail on real-world synthetic media. "
            "One published AASIST evaluation reports 0.83% EER on ASVspoof2019 LA and 43.01% EER on InTheWild. "
            "Do not read the development calibration metrics on this page as real-world accuracy."
        ),
        "separation_policy": (
            "Audio and video models are evaluated and served independently. No merged fake score exists."
        ),
    }


def _entry(arch: str, weights: Path, meta: Path, metadata: dict | None) -> dict:
    if metadata is None:
        return {
            "architecture": arch,
            "status": "NOT_AVAILABLE",
            "weights_present": weights.exists(),
            "metadata_present": meta.exists(),
        }
    return {
        "architecture": arch,
        "status": metadata.get("status", "UNKNOWN"),
        "model_version": metadata.get("model_version"),
        "trained_at": metadata.get("trained_at"),
        "dataset": metadata.get("dataset"),
        "dataset_kind": metadata.get("dataset_kind"),
        "weights_present": weights.exists(),
        "input": metadata.get("input"),
        "threshold_low": metadata.get("threshold_low"),
        "threshold_high": metadata.get("threshold_high"),
        "temperature": metadata.get("temperature"),
        "calibration": metadata.get("calibration"),
        "validation_metrics": metadata.get("validation_metrics"),
        "test_metrics": metadata.get("test_metrics"),
        "robustness": metadata.get("robustness", []),
        "limitations": metadata.get("limitations", []),
        "metrics_scope": metadata.get("metrics_scope"),
        "split_policy": metadata.get("split_policy"),
        "notes": metadata.get("notes"),
        "dataset_warning": metadata.get("dataset_warning"),
        "score_is_calibrated_probability": metadata.get("score_is_calibrated_probability"),
        "aggregation": metadata.get("aggregation"),
        "temporal_heuristics": metadata.get("temporal_heuristics"),
        "upstream_reported": metadata.get("upstream_reported"),
        "upstream_checkpoint": metadata.get("upstream_checkpoint"),
        "calibrated_at": metadata.get("calibrated_at"),
        "frame_level_validation_metrics": metadata.get("frame_level_validation_metrics"),
        "frame_level_test_metrics": metadata.get("frame_level_test_metrics"),
        "training": metadata.get("training"),
    }
