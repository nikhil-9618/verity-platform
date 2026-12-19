"""Reproducible benchmark evaluation with validation-only calibration.

Protocol:
1. Load a manifest produced by ``ml.shared.datasets.prepare``. It is checked for
   split leakage before any model runs.
2. Score the val and test rows with the real model for the selected architecture.
3. Fit the temperature and the two decision thresholds on the VAL split only.
   (For evaluation-only datasets such as ASVspoof 2021, pass a frozen calibration
   from a previous validation run with ``--calibration-json``; never fit on test.)
4. Apply the frozen calibration to the TEST split and record the metrics exactly
   as observed, including poor or inverted results.

The result is a JSON record with manifest/weights hashes, split counts, the
calibration provenance and validation/test metrics (plus per-attack metrics).
Audio and video are evaluated by separate commands and are never merged.

Usage:
  python -m ml.shared.evaluation.benchmark --media-type audio --arch aasist \
      --manifest datasets/manifests/asvspoof2019_la.jsonl --out ml/artifacts/evaluations/asvspoof2019_la_aasist.json

  # evaluation-only dataset calibrated on ASVspoof 2019 dev:
  python -m ml.shared.evaluation.benchmark --media-type audio --arch aasist \
      --manifest datasets/manifests/asvspoof2021_la_eval.jsonl \
      --calibration-json ml/artifacts/evaluations/asvspoof2019_la_aasist.json
"""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.shared.datasets.manifest import (  # noqa: E402
    ManifestError,
    load_manifest,
    manifest_sha256,
    summarize_rows,
    validate_rows,
)
from ml.shared.evaluation.metrics import (  # noqa: E402
    calibrate_thresholds,
    compute_metrics,
    fit_temperature,
)

DEFAULT_TARGET_FAR = 0.05
DEFAULT_TARGET_FRR = 0.05
DEFAULT_MIN_FRAMES_PER_VIDEO = 3


class EvaluationError(ValueError):
    """Raised when evaluation inputs or calibration violate the protocol."""


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        value = out.stdout.strip()
        return value or None
    except Exception:  # noqa: BLE001
        return None


def _versions() -> dict[str, str]:
    versions = {"python": platform.python_version(), "numpy": np.__version__}
    try:
        import torch

        versions["torch"] = torch.__version__
    except Exception:  # noqa: BLE001
        pass
    return versions


def _sigmoid(value: float) -> float:
    z = float(np.clip(value, -30.0, 30.0))
    return float(1.0 / (1.0 + np.exp(-z)))


def _unit_scores(units: list[dict], media_type: str, temperature: float) -> np.ndarray:
    """Aggregate unit logits to deployed-style decision scores.

    audio: mean over windows of sigmoid(logit / T) - same as AudioDetector.analyze_file.
    video: sigmoid(median frame logit / T) - equals median of frame sigmoid scores.
    """
    t = max(float(temperature), 1e-3)
    scores: list[float] = []
    for unit in units:
        logits = np.asarray(unit["logits"], dtype=float)
        if media_type == "audio":
            probs = 1.0 / (1.0 + np.exp(-np.clip(logits / t, -30.0, 30.0)))
            scores.append(float(np.mean(probs)))
        else:
            scores.append(_sigmoid(float(np.median(logits)) / t))
    return np.asarray(scores, dtype=float)


def _score_split(
    rows: list[dict],
    *,
    media_type: str,
    predict_rows: Callable[[list[dict]], list[dict]],
    min_frames_per_video: int,
) -> tuple[list[dict], list[dict]]:
    """Run the model and turn predictions into calibration units.

    Returns (units, excluded). Audio units are recordings; video units are
    video_ids with at least ``min_frames_per_video`` scored face frames.
    """
    if not rows:
        return [], []
    predictions = predict_rows(rows)
    if len(predictions) != len(rows):
        raise EvaluationError(
            f"predict_rows returned {len(predictions)} predictions for {len(rows)} rows"
        )
    excluded: list[dict] = []
    if media_type == "audio":
        units: list[dict] = []
        for row, pred in zip(rows, predictions):
            pred = pred or {}
            raw_logits = pred.get("logits")
            if raw_logits is None:
                raw_logits = [pred.get("logit")] if pred.get("logit") is not None else []
            logits: list[float] = []
            for value in raw_logits:
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    continue
                if np.isfinite(value):
                    logits.append(value)
            identifier = str(row.get("utterance_id") or Path(row["path"]).name)
            if not logits:
                excluded.append(
                    {"id": identifier, "reason": pred.get("error") or "no usable model score"}
                )
                continue
            units.append(
                {
                    "id": identifier,
                    "label": int(row["label"]),
                    "logits": logits,
                    "attack": str(row.get("attack") or "unknown"),
                    "source_id": str(row["source_id"]),
                }
            )
        return units, excluded

    # Video: one unit per video_id, at least min_frames_per_video scored face crops.
    grouped: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for row, pred in zip(rows, predictions):
        video_id = str(row.get("video_id") or Path(row["path"]).stem)
        if video_id not in grouped:
            grouped[video_id] = {
                "label": int(row["label"]),
                "attack": str(row.get("attack") or "unknown"),
                "source_id": str(row["source_id"]),
                "logits": [],
                "failed_frames": 0,
            }
            order.append(video_id)
        pred = pred or {}
        logit = pred.get("logit")
        if logit is None or not np.isfinite(float(logit)):
            grouped[video_id]["failed_frames"] += 1
            continue
        grouped[video_id]["logits"].append(float(logit))
    units = []
    for video_id in order:
        entry = grouped[video_id]
        if len(entry["logits"]) < min_frames_per_video:
            excluded.append(
                {
                    "id": video_id,
                    "reason": f"fewer than {min_frames_per_video} scored face frames",
                    "face_frames": len(entry["logits"]),
                    "failed_frames": entry["failed_frames"],
                }
            )
            continue
        units.append(
            {
                "id": video_id,
                "label": entry["label"],
                "logits": entry["logits"],
                "attack": entry["attack"],
                "source_id": entry["source_id"],
                "face_frames": len(entry["logits"]),
            }
        )
    return units, excluded


def _labels(units: list[dict]) -> np.ndarray:
    return np.asarray([int(u["label"]) for u in units], dtype=int)


def _metrics_by_attack(
    units: list[dict], scores: np.ndarray, threshold: float
) -> dict[str, dict[str, Any]] | None:
    attacks = sorted({u.get("attack") for u in units if u.get("attack")})
    if not attacks or attacks == ["unknown"]:
        return None
    result: dict[str, dict[str, Any]] = {}
    labels = _labels(units)
    for attack in attacks:
        mask = np.asarray([u.get("attack") == attack for u in units], dtype=bool)
        attack_labels = labels[mask]
        attack_scores = scores[mask]
        if len(attack_labels) == 0:
            continue
        if len(np.unique(attack_labels)) < 2:
            predicted_positive = attack_scores >= threshold
            if int(attack_labels[0]) == 0:
                result[attack] = {
                    "samples": int(len(attack_labels)),
                    "label": 0,
                    "far_at_threshold": round(float(np.mean(predicted_positive)), 6),
                    "note": "Genuine-only group: ROC AUC/EER are undefined; this is the false-accept rate at the frozen validation threshold.",
                }
            else:
                result[attack] = {
                    "samples": int(len(attack_labels)),
                    "label": 1,
                    "frr_at_threshold": round(float(np.mean(~predicted_positive)), 6),
                    "note": "Spoof-only attack group: ROC AUC/EER are undefined; this is the false-reject rate (missed detections) at the frozen validation threshold.",
                }
            continue
        metrics = compute_metrics(attack_labels, attack_scores, threshold=threshold)
        metrics.pop("roc", None)
        result[attack] = metrics
    return result


def evaluate_predictions(
    rows: list[dict],
    *,
    media_type: str,
    predict_rows: Callable[[list[dict]], list[dict]],
    calibration: dict | None = None,
    calibration_source: dict | None = None,
    target_far: float = DEFAULT_TARGET_FAR,
    target_frr: float = DEFAULT_TARGET_FRR,
    min_frames_per_video: int = DEFAULT_MIN_FRAMES_PER_VIDEO,
) -> dict[str, Any]:
    """Calibrate on val only and score test; pure function for tests and reuse."""
    if media_type not in ("audio", "video"):
        raise EvaluationError("media_type must be 'audio' or 'video'")
    if not 0.0 <= target_far <= 1.0 or not 0.0 <= target_frr <= 1.0:
        raise EvaluationError("target_far and target_frr must be between 0 and 1")

    rows = [dict(r) for r in rows]
    val_rows = [r for r in rows if r.get("split") == "val"]
    test_rows = [r for r in rows if r.get("split") == "test"]
    group_field = "video_id" if media_type == "video" else None
    required_classes = ("val", "test") if val_rows else ("test",)
    audit = validate_rows(
        rows,
        require_val=bool(val_rows),
        require_test=True,
        require_both_classes=required_classes,
        group_field=group_field,
    )
    if not test_rows:
        raise EvaluationError("Manifest has no test rows")

    if calibration is not None and val_rows:
        raise EvaluationError(
            "Manifest has a val split. Calibration must be fit on that val split; "
            "do not pass an external calibration when val rows exist."
        )
    if calibration is None and not val_rows:
        raise EvaluationError(
            "Manifest has no val split (evaluation-only dataset). Pass a frozen calibration "
            "record from a separate validation run with --calibration-json."
        )

    val_units, val_excluded = _score_split(
        val_rows, media_type=media_type, predict_rows=predict_rows, min_frames_per_video=min_frames_per_video
    )
    test_units, test_excluded = _score_split(
        test_rows, media_type=media_type, predict_rows=predict_rows, min_frames_per_video=min_frames_per_video
    )
    if not test_units:
        raise EvaluationError("No scoreable test items remain after excluding failures")
    if val_rows and not val_units:
        raise EvaluationError("No scoreable val items remain after excluding failures")

    warnings: list[str] = []
    if calibration is None:
        y_val = _labels(val_units)
        cal_logits = np.concatenate([np.asarray(u["logits"], dtype=float) for u in val_units])
        cal_labels = np.repeat(
            y_val, np.asarray([len(u["logits"]) for u in val_units], dtype=int)
        )
        temperature = float(fit_temperature(cal_logits, cal_labels))
        val_scores = _unit_scores(val_units, media_type, temperature)
        thresholds = calibrate_thresholds(
            y_val, val_scores, target_far=target_far, target_frr=target_frr
        )
        calibration = {
            "fit_split": "val",
            "temperature": round(temperature, 6),
            "temperature_fit_on": "window_logits" if media_type == "audio" else "face_frame_logits",
            "threshold_low": thresholds["threshold_low"],
            "threshold_high": thresholds["threshold_high"],
            "calibration_method": thresholds["calibration_method"],
            "target_far": target_far,
            "target_frr": target_frr,
            "calibration_samples": int(len(val_units)),
            "calibration_label_0": int(np.sum(y_val == 0)),
            "calibration_label_1": int(np.sum(y_val == 1)),
            "calibration_logit_count": int(len(cal_logits)),
            "test_split_used": False,
            "score_is_calibrated_probability": False,
            "validation_scores_frozen": True,
        }
        if "note" in thresholds:
            calibration["note"] = thresholds["note"]
        source = {"type": "validation_split_of_this_manifest", "fit_split": "val"}
    else:
        for key in ("fit_split", "temperature", "threshold_low", "threshold_high"):
            if key not in calibration or calibration[key] is None:
                raise EvaluationError(f"External calibration is missing '{key}'")
        if calibration.get("fit_split") != "val":
            raise EvaluationError(
                "External calibration must come from a val split (fit_split='val'); never calibrate on test data"
            )
        if calibration.get("test_split_used") is not False:
            raise EvaluationError(
                "External calibration must record test_split_used=false; refusing potentially test-tuned thresholds"
            )
        source = calibration_source or {"type": "external_validation_calibration"}
        warnings.append(
            "Evaluation-only manifest: test metrics use frozen calibration from a separate validation split."
        )

    threshold_low = float(calibration["threshold_low"])
    threshold_high = float(calibration["threshold_high"])
    if not (0.0 <= threshold_low <= threshold_high <= 1.0):
        raise EvaluationError("Calibration thresholds must satisfy 0 <= low <= high <= 1")

    test_labels = _labels(test_units)
    test_scores = _unit_scores(test_units, media_type, float(calibration["temperature"]))
    test_metrics = compute_metrics(test_labels, test_scores, threshold=threshold_high)

    validation_metrics = None
    if val_units and calibration.get("fit_split") == "val" and calibration_source is None:
        validation_metrics = compute_metrics(
            _labels(val_units),
            _unit_scores(val_units, media_type, float(calibration["temperature"])),
            threshold=threshold_high,
        )

    return {
        "leakage_audit": audit,
        "calibration": calibration,
        "calibration_source": source,
        "validation_metrics": validation_metrics,
        "test_metrics": test_metrics,
        "test_metrics_by_attack": _metrics_by_attack(test_units, test_scores, threshold_high),
        "coverage": {
            "val_rows": len(val_rows),
            "val_units": len(val_units),
            "val_excluded": val_excluded,
            "test_rows": len(test_rows),
            "test_units": len(test_units),
            "test_excluded": test_excluded,
            "minimum_face_frames_per_video": min_frames_per_video if media_type == "video" else None,
        },
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Model scorers (real inference, no synthetic fallbacks)
# ---------------------------------------------------------------------------


def make_audio_scorer(detector: Any) -> Callable[[list[dict]], list[dict]]:
    from ml.audio.features.features import SAMPLE_RATE, segment_for_model, window_bounds
    from ml.audio.inference import MIN_AUDIO_SECONDS, SILENCE_RMS
    from ml.audio.preprocessing.audio_io import decode_audio, normalize_waveform

    def score_rows(rows: list[dict]) -> list[dict]:
        results: list[dict | None] = [None] * len(rows)
        # Small batches: AASIST activations for long windows are memory heavy.
        batch_chunks: list[np.ndarray] = []
        batch_sizes: list[tuple[int, int]] = []

        def flush() -> None:
            if not batch_chunks:
                return
            logits = np.asarray(detector._predict_logits(batch_chunks), dtype=float).ravel()
            if len(logits) != len(batch_chunks):
                raise EvaluationError("Audio model returned an unexpected number of window logits")
            offset = 0
            for item_idx, size in batch_sizes:
                part = logits[offset : offset + size]
                offset += size
                results[item_idx] = {"logits": [float(v) for v in part]}
            batch_chunks.clear()
            batch_sizes.clear()

        for idx, row in enumerate(rows):
            try:
                decoded = decode_audio(row["path"], target_sr=SAMPLE_RATE, max_duration_seconds=300.0)
            except Exception as exc:  # noqa: BLE001
                results[idx] = {"error": f"audio_decode_error: {exc}"}
                continue
            samples = normalize_waveform(decoded.samples)
            duration = float(decoded.duration_seconds)
            rms = float(np.sqrt(np.mean(np.square(samples)))) if len(samples) else 0.0
            if duration < MIN_AUDIO_SECONDS:
                results[idx] = {"error": "audio_too_short"}
                continue
            if rms < SILENCE_RMS:
                results[idx] = {"error": "audio_silent"}
                continue
            bounds = window_bounds(
                len(samples),
                SAMPLE_RATE,
                win_samples=detector.window_samples,
                hop_samples=detector.hop_samples,
            )
            chunks = [
                segment_for_model(
                    samples,
                    start,
                    end,
                    SAMPLE_RATE,
                    target_samples=detector.target_samples,
                    tile_pad=detector.tile_pad,
                )
                for start, end in bounds
            ]
            batch_chunks.extend(chunks)
            batch_sizes.append((idx, len(chunks)))
            if len(batch_chunks) >= 4:
                flush()
        flush()
        return [item if item is not None else {"error": "unscored"} for item in results]

    return score_rows


def make_video_scorer(detector: Any) -> Callable[[list[dict]], list[dict]]:
    import cv2

    def score_rows(rows: list[dict]) -> list[dict]:
        results: list[dict | None] = [None] * len(rows)
        pending: list[tuple[int, np.ndarray]] = []
        for idx, row in enumerate(rows):
            image = cv2.imread(row["path"], cv2.IMREAD_COLOR)
            if image is None:
                results[idx] = {"error": "face_crop_read_error"}
                continue
            pending.append((idx, image))
        for start in range(0, len(pending), 32):
            group = pending[start : start + 32]
            crops = [image for _, image in group]
            logits, _scores = detector._predict_crops(crops, batch_size=16)
            for (idx, _), logit in zip(group, np.asarray(logits, dtype=float).ravel()):
                results[idx] = {"logit": float(logit)}
        return [item if item is not None else {"error": "unscored"} for item in results]

    return score_rows


# ---------------------------------------------------------------------------
# CLI wrapper
# ---------------------------------------------------------------------------


def _safe_name(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in value)


def _load_dataset_meta(manifest_path: Path, meta_arg: str | None) -> dict[str, Any]:
    meta_path = Path(meta_arg).resolve() if meta_arg else Path(str(manifest_path) + ".meta.json")
    if meta_path.is_file():
        try:
            return json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise EvaluationError(f"Dataset meta file is not valid JSON: {meta_path} ({exc})") from exc
    return {"dataset": {"id": manifest_path.stem}, "notes": ["No <manifest>.meta.json file found; provenance is limited to the manifest hash."]}


def _load_external_calibration(path: str) -> tuple[dict, dict]:
    record_path = Path(path).resolve()
    if not record_path.is_file():
        raise EvaluationError(f"Calibration record not found: {record_path}")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    calibration = record.get("calibration")
    if not isinstance(calibration, dict):
        raise EvaluationError(f"{record_path} has no calibration section")
    source = {
        "type": "external_evaluation_record",
        "record_file": str(record_path),
        "record_kind": record.get("kind"),
        "dataset": (record.get("dataset") or {}).get("id"),
        "manifest_sha256": (record.get("manifest") or {}).get("sha256"),
        "model": (record.get("model") or {}).get("architecture"),
    }
    return calibration, source


def evaluate_manifest(
    manifest_path: str | Path,
    *,
    media_type: str,
    arch: str,
    artifact_root: str | None = None,
    out_path: str | Path | None = None,
    calibration_json: str | None = None,
    dataset_meta: str | None = None,
    target_far: float = DEFAULT_TARGET_FAR,
    target_frr: float = DEFAULT_TARGET_FRR,
    min_frames_per_video: int = DEFAULT_MIN_FRAMES_PER_VIDEO,
    update_metadata: bool = False,
    command: list[str] | None = None,
) -> tuple[dict[str, Any], Path]:
    manifest_file = Path(manifest_path).resolve()
    from ml.shared.model_registry.registry import artifact_root as artifact_root_fn

    rows = load_manifest(manifest_file, check_files=True)
    manifest_sha = manifest_sha256(manifest_file)
    ds_meta = _load_dataset_meta(manifest_file, dataset_meta)
    dataset = ds_meta.get("dataset") or {"id": manifest_file.stem}

    external_calibration = None
    calibration_source = None
    if calibration_json:
        external_calibration, calibration_source = _load_external_calibration(calibration_json)

    if media_type == "audio":
        from ml.audio.inference import AudioDetector

        default_artifact_root = artifact_root_fn(artifact_root)
        detector = AudioDetector(arch, artifact_root)
        predict_rows = make_audio_scorer(detector)
        weights_path = detector.weights_path
        metadata_path = detector.metadata_path
        model_info = {
            "media_type": "audio",
            "architecture": arch,
            **detector.info(),
            "weights_file": str(weights_path),
            "weights_sha256": _sha256_file(weights_path),
            "model_metadata_status": detector.metadata.get("status"),
            "model_metadata_dataset": detector.metadata.get("dataset"),
        }
    elif media_type == "video":
        from ml.video.inference import VideoDetector

        default_artifact_root = artifact_root_fn(artifact_root)
        detector = VideoDetector(arch, artifact_root)
        predict_rows = make_video_scorer(detector)
        weights_path = detector.weights_path
        metadata_path = detector.metadata_path
        model_info = {
            "media_type": "video",
            "architecture": arch,
            **detector.info(),
            "weights_file": str(weights_path),
            "weights_sha256": _sha256_file(weights_path),
            "model_metadata_status": detector.metadata.get("status"),
            "model_metadata_dataset": detector.metadata.get("dataset"),
        }
    else:
        raise EvaluationError("media_type must be 'audio' or 'video'")

    result = evaluate_predictions(
        rows,
        media_type=media_type,
        predict_rows=predict_rows,
        calibration=external_calibration,
        calibration_source=calibration_source,
        target_far=target_far,
        target_frr=target_frr,
        min_frames_per_video=min_frames_per_video,
    )

    created_at = _iso_now()
    record: dict[str, Any] = {
        "schema_version": 1,
        "kind": "benchmark_evaluation",
        "created_at": created_at,
        "media_type": media_type,
        "dataset": dataset,
        "dataset_meta": {
            "split_policy": ds_meta.get("split_policy"),
            "notes": ds_meta.get("notes", []),
            "source_files": ds_meta.get("source_files", []),
            "calibration_requirement": ds_meta.get("calibration_requirement"),
            "skipped_video_count": ds_meta.get("skipped_video_count"),
        },
        "manifest": {
            "file": str(manifest_file),
            "sha256": manifest_sha,
            "row_count": len(rows),
            "summary": summarize_rows(rows),
        },
        "model": model_info,
        "protocol": {
            "calibration_split": "val",
            "threshold_fit_split": result["calibration"].get("fit_split", "val"),
            "temperature_fit_split": "val",
            "test_split_used_for_calibration_or_selection": False,
            "label_convention": "label 0 = bona fide/genuine, label 1 = spoof/manipulated; label 1 is the positive class",
            "operating_point": "threshold_high from validation calibration; scores in (threshold_low, threshold_high) are INCONCLUSIVE when threshold_low < threshold_high",
            "aggregation": (
                "mean over overlapping windows of sigmoid(window_logit / temperature), then threshold_high"
                if media_type == "audio"
                else f"median over face-frame scores per video_id; minimum {min_frames_per_video} scored face frames"
            ),
            "calibration_source": result["calibration_source"],
            "test_metrics_policy": (
                "Test metrics are computed from the frozen validation calibration and reported as observed, "
                "including poor, inverted or inconclusive results. Test labels never set temperature or thresholds."
            ),
        },
        "calibration": result["calibration"],
        "calibration_source": result["calibration_source"],
        "leakage_audit": result["leakage_audit"],
        "validation_metrics": result["validation_metrics"],
        "test_metrics": result["test_metrics"],
        "test_metrics_by_attack": result["test_metrics_by_attack"],
        "coverage": result["coverage"],
        "warnings": [
            "No threshold or temperature was fitted on the test split.",
            "Report the test metrics together with the dataset, split policy, calibration provenance and limitations.",
            *result["warnings"],
        ],
        "reproducibility": {
            "git_commit": _git_commit(),
            "versions": _versions(),
            "command": command if command is not None else sys.argv,
        },
    }

    if out_path is None:
        base = default_artifact_root
        dataset_slug = _safe_name(str(dataset.get("id", manifest_file.stem)))
        arch_slug = _safe_name(str(arch))
        version_slug = _safe_name(str(model_info.get("model_version") or "unversioned"))
        out_file = base / "evaluations" / f"{dataset_slug}_{arch_slug}_{version_slug}.json"
    else:
        out_file = Path(out_path).resolve()
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    record["record_file"] = str(out_file)

    if update_metadata:
        _apply_calibration_to_metadata(metadata_path, record, out_file, calibration_source)

    return record, out_file


def _sha256_file(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _apply_calibration_to_metadata(
    metadata_path: Path, record: dict[str, Any], out_file: Path, calibration_source: dict | None
) -> None:
    """Opt-in: write validation-fit calibration and recorded metrics into model metadata."""
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    calibration = record["calibration"]
    metadata.update(
        {
            "threshold_low": calibration["threshold_low"],
            "threshold_high": calibration["threshold_high"],
            "temperature": calibration["temperature"],
            "calibration": calibration,
            "validation_metrics": record.get("validation_metrics"),
            "test_metrics": record.get("test_metrics"),
            "calibrated_at": record["created_at"],
            "status": "BENCHMARK_CALIBRATED",
            "benchmark_evaluation": {
                "record_file": str(out_file),
                "dataset": (record.get("dataset") or {}).get("id"),
                "dataset_name": (record.get("dataset") or {}).get("name"),
                "manifest_sha256": record["manifest"]["sha256"],
                "evaluated_at": record["created_at"],
                "test_metrics_summary": {
                    key: (record.get("test_metrics") or {}).get(key)
                    for key in ("samples", "threshold", "accuracy", "roc_auc", "eer", "far", "frr")
                },
                "calibration_source": calibration_source or record.get("calibration_source"),
            },
        }
    )
    warnings = list(metadata.get("limitations") or [])
    note = (
        f"Thresholds and temperature were recalibrated on the validation split of {metadata['benchmark_evaluation']['dataset_name']} "
        f"({out_file.name}). Test metrics are recorded in the evaluation record."
    )
    if note not in warnings:
        warnings.append(note)
    metadata["limitations"] = warnings
    metadata_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate a model on a prepared benchmark manifest")
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--media-type", choices=["audio", "video"], required=True)
    parser.add_argument("--arch", required=True, help="Audio: aasist, cnn_logmel, rawnet2. Video: xception, efficientnet_b0.")
    parser.add_argument("--artifact-root", default=None)
    parser.add_argument("--calibration-json", default=None, help="Frozen validation calibration record (only for manifests without a val split)")
    parser.add_argument("--dataset-meta", default=None, help="Dataset meta JSON (default: <manifest>.meta.json)")
    parser.add_argument("--out", default=None)
    parser.add_argument("--target-far", type=float, default=DEFAULT_TARGET_FAR)
    parser.add_argument("--target-frr", type=float, default=DEFAULT_TARGET_FRR)
    parser.add_argument("--min-frames-per-video", type=int, default=DEFAULT_MIN_FRAMES_PER_VIDEO)
    parser.add_argument(
        "--update-metadata",
        action="store_true",
        help="Also write the validation-fit calibration and recorded metrics into the model metadata file (opt-in).",
    )
    args = parser.parse_args(argv)
    try:
        record, out_file = evaluate_manifest(
            args.manifest,
            media_type=args.media_type,
            arch=args.arch,
            artifact_root=args.artifact_root,
            out_path=args.out,
            calibration_json=args.calibration_json,
            dataset_meta=args.dataset_meta,
            target_far=args.target_far,
            target_frr=args.target_frr,
            min_frames_per_video=args.min_frames_per_video,
            update_metadata=args.update_metadata,
            command=[sys.executable, "-m", "ml.shared.evaluation.benchmark", *(argv if argv is not None else sys.argv[1:])],
        )
    except (EvaluationError, ManifestError, FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    cal = record["calibration"]
    test = record["test_metrics"]
    print(f"Wrote evaluation record: {out_file}")
    print(
        f"Calibration (fit_split={cal['fit_split']}, test_split_used={cal.get('test_split_used')}): "
        f"temperature={cal['temperature']} threshold_low={cal['threshold_low']} threshold_high={cal['threshold_high']} "
        f"method={cal.get('calibration_method')}"
    )
    if record.get("validation_metrics"):
        val = record["validation_metrics"]
        print(
            f"Validation: samples={val['samples']} accuracy={val['accuracy']} ROC-AUC={val['roc_auc']} "
            f"EER={val['eer']} FAR={val['far']} FRR={val['frr']}"
        )
    print(
        f"Test (frozen calibration): samples={test['samples']} accuracy={test['accuracy']} ROC-AUC={test['roc_auc']} "
        f"EER={test['eer']} FAR={test['far']} FRR={test['frr']} F1={test['f1']}"
    )
    if test.get("eer") is not None and test["eer"] >= 0.4:
        print("NOTE: Test EER is poor/high. This value is recorded and reported as observed; do not omit it.")
    if record.get("test_metrics_by_attack"):
        print(f"Per-attack test metrics: {len(record['test_metrics_by_attack'])} groups (see record)")
    if record["coverage"].get("test_excluded"):
        print(f"Excluded test items: {len(record['coverage']['test_excluded'])} (see record coverage)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
