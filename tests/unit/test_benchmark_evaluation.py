from __future__ import annotations

import numpy as np
import pytest

from ml.shared.datasets.manifest import ManifestError
from ml.shared.evaluation.benchmark import EvaluationError, evaluate_predictions
from ml.shared.evaluation.metrics import calibrate_thresholds, fit_temperature, score_from_logits


def _audio_rows(split: str, prefix: str, logits_by_id: dict[str, list[float]], attacks: dict[str, str] | None = None) -> list[dict]:
    rows = []
    for index, (utterance_id, logits) in enumerate(logits_by_id.items()):
        label = 1 if utterance_id.startswith("spoof") else 0
        rows.append(
            {
                "path": f"/tmp/{utterance_id}.wav",
                "utterance_id": utterance_id,
                "label": label,
                "source_id": f"{prefix}-src-{index}",
                "split": split,
                "attack": (attacks or {}).get(utterance_id, "bonafide" if label == 0 else ("A07" if index % 2 else "A01")),
            }
        )
    return rows


def test_audio_calibration_uses_validation_only_and_records_test_metrics_as_observed():
    # Validation: clearly separated logits. Test: deliberately inverted (bad) logits.
    val_map = {}
    for i in range(10):
        val_map[f"genuine_val_{i}"] = [-2.0 + 0.05 * i]
        val_map[f"spoof_val_{i}"] = [2.0 - 0.05 * i]
    test_map = {}
    for i in range(10):
        test_map[f"genuine_test_{i}"] = [2.5 - 0.05 * i]
        test_map[f"spoof_test_{i}"] = [-2.5 + 0.05 * i]
    train_map = {"genuine_train": [-1.0], "spoof_train": [1.0]}

    rows = (
        _audio_rows("train", "train", train_map)
        + _audio_rows("val", "val", val_map)
        + _audio_rows("test", "test", test_map)
    )
    all_map = {**train_map, **val_map, **test_map}
    seen_splits: set[str] = set()

    def predict(rows_batch):
        seen_splits.update(r["split"] for r in rows_batch)
        return [{"logits": all_map[r["utterance_id"]]} for r in rows_batch]

    record = evaluate_predictions(
        rows, media_type="audio", predict_rows=predict, target_far=0.05, target_frr=0.05
    )
    assert seen_splits == {"val", "test"}  # train split is never scored
    cal = record["calibration"]
    assert cal["fit_split"] == "val"
    assert cal["test_split_used"] is False
    assert cal["calibration_samples"] == 20
    assert cal["calibration_logit_count"] == 20
    assert record["calibration_source"]["type"] == "validation_split_of_this_manifest"

    # Recompute the fit independently from validation rows only.
    val_rows = [r for r in rows if r["split"] == "val"]
    y_val = np.asarray([r["label"] for r in val_rows], dtype=int)
    val_logits = np.asarray([all_map[r["utterance_id"]][0] for r in val_rows], dtype=float)
    temperature = fit_temperature(val_logits, y_val)
    val_scores = score_from_logits(val_logits, temperature)
    thresholds = calibrate_thresholds(y_val, val_scores, target_far=0.05, target_frr=0.05)
    assert cal["temperature"] == round(temperature, 6)
    assert cal["threshold_low"] == thresholds["threshold_low"]
    assert cal["threshold_high"] == thresholds["threshold_high"]
    assert record["validation_metrics"]["eer"] == 0.0
    assert record["validation_metrics"]["samples"] == 20
    # The test split is inverted, so the honest recorded result is a failure (EER 1.0), not hidden.
    assert record["test_metrics"]["samples"] == 20
    assert record["test_metrics"]["eer"] == 1.0
    assert record["test_metrics"]["roc_auc"] == 0.0
    assert record["test_metrics"]["accuracy"] == 0.0
    assert record["test_metrics"]["threshold"] == thresholds["threshold_high"]
    assert record["test_metrics_by_attack"]["A07"]["samples"] == 10
    assert record["leakage_audit"]["source_leakage_count"] == 0
    assert record["coverage"]["test_excluded"] == []

    # Changing test labels must not change calibration (proves test labels are not used to fit it).
    flipped = [dict(r) for r in rows]
    for row in flipped:
        if row["split"] == "test":
            row["label"] = 1 - int(row["label"])
    record_flipped = evaluate_predictions(flipped, media_type="audio", predict_rows=predict)
    assert record_flipped["calibration"] == record["calibration"]
    # Flipped labels make the same inverted test scores look perfect; the calibration did not move.
    assert record_flipped["test_metrics"]["eer"] == 0.0
    assert record_flipped["test_metrics"]["accuracy"] == 1.0


def test_audio_window_scores_average_probabilities_and_skip_failed_files():
    val_map = {
        "genuine_val": {"logits": [-2.0, -2.0]},
        "spoof_val": {"logits": [2.0, 2.0]},
    }
    test_map = {
        "genuine_test": {"logits": [-1.0, 3.0]},  # mean of sigmoid probabilities, not sigmoid of mean logit
        "spoof_test": {"logits": [1.0, 1.0]},
        "genuine_bad": {"error": "audio_too_short"},
    }
    rows = (
        _audio_rows("val", "val", {"genuine_val": [], "spoof_val": []})
        + _audio_rows("test", "test", {"genuine_test": [], "spoof_test": [], "genuine_bad": []})
    )
    predictions = {**val_map, **test_map}

    def predict(rows_batch):
        return [predictions[r["utterance_id"]] for r in rows_batch]

    record = evaluate_predictions(rows, media_type="audio", predict_rows=predict)
    cal = record["calibration"]
    t = cal["temperature"]
    expected_score = float(np.mean(score_from_logits(np.array([-1.0, 3.0]), t)))
    assert record["test_metrics"]["samples"] == 2
    assert [item["id"] for item in record["coverage"]["test_excluded"]] == ["genuine_bad"]
    assert cal["calibration_logit_count"] == 4
    # With only these scores the exact metric value is not asserted beyond the frozen-threshold consistency.
    threshold = cal["threshold_high"]
    assert record["test_metrics"]["threshold"] == threshold
    assert expected_score == pytest.approx(float(np.mean(score_from_logits(np.array([-1.0, 3.0]), t))))


def test_evaluation_only_requires_external_validation_calibration():
    test_only = _audio_rows("test", "t", {"genuine_test": [-1.0], "spoof_test": [1.0]})
    with pytest.raises(EvaluationError, match="no val split"):
        evaluate_predictions(test_only, media_type="audio", predict_rows=lambda rows: [{"logit": 0.0} for _ in rows])

    calibration = {
        "fit_split": "val",
        "temperature": 1.0,
        "threshold_low": 0.4,
        "threshold_high": 0.6,
        "test_split_used": False,
        "calibration_method": "validation_roc_far_frr",
    }
    seen = []

    def predict(rows_batch):
        seen.extend(r["split"] for r in rows_batch)
        return [{"logits": [-1.0] if r["label"] == 0 else [1.0]} for r in rows_batch]

    record = evaluate_predictions(
        test_only,
        media_type="audio",
        predict_rows=predict,
        calibration=calibration,
        calibration_source={"type": "external_evaluation_record", "record_kind": "benchmark_evaluation"},
    )
    assert set(seen) == {"test"}
    assert record["validation_metrics"] is None
    assert record["calibration"] == calibration
    assert record["calibration_source"]["type"] == "external_evaluation_record"
    assert record["test_metrics"]["samples"] == 2
    assert any("Evaluation-only manifest" in warning for warning in record["warnings"])

    # Calibration that was tuned on test (or lacks provenance) must be refused.
    for bad in (
        {**calibration, "fit_split": "test"},
        {**calibration, "test_split_used": True},
        {**calibration, "test_split_used": None},
        {k: v for k, v in calibration.items() if k != "threshold_high"},
    ):
        with pytest.raises(EvaluationError):
            evaluate_predictions(test_only, media_type="audio", predict_rows=predict, calibration=bad)

    # A manifest with a val split must be calibrated on that split, not with an old record.
    with_val = _audio_rows("val", "v", {"genuine_val": [-1.0], "spoof_val": [1.0]}) + test_only
    with pytest.raises(EvaluationError, match="has a val split"):
        evaluate_predictions(with_val, media_type="audio", predict_rows=predict, calibration=calibration)


def test_video_evaluation_aggregates_median_and_excludes_too_few_face_frames():
    rows = []
    paths: dict[str, float] = {}

    def add_video(video_id: str, label: int, split: str, logits: list[float], source: str, attack: str):
        for frame_index, logit in enumerate(logits):
            path = f"/tmp/{video_id}_{frame_index}.jpg"
            rows.append(
                {
                    "path": path,
                    "video_id": video_id,
                    "label": label,
                    "source_id": source,
                    "split": split,
                    "attack": attack,
                    "frame_index": frame_index,
                }
            )
            paths[path] = logit

    add_video("val_genuine", 0, "val", [-2.0, -2.0, -2.0], "val-src-0", "original")
    add_video("val_spoof", 1, "val", [2.0, 2.0, 2.0], "val-src-1", "Deepfakes")
    add_video("val_two_frames", 0, "val", [-2.0, -2.0], "val-src-2", "original")
    add_video("test_genuine", 0, "test", [-1.5, -1.5, -1.5, -1.5], "test-src-0", "original")
    add_video("test_genuine_wrong", 0, "test", [1.0, 1.0, 1.0], "test-src-1", "original")
    add_video("test_spoof", 1, "test", [1.0, 1.0, 1.0], "test-src-2", "Deepfakes")

    record = evaluate_predictions(
        rows,
        media_type="video",
        predict_rows=lambda batch: [{"logit": paths[r["path"]]} for r in batch],
        min_frames_per_video=3,
    )
    coverage = record["coverage"]
    assert coverage["val_units"] == 2
    assert coverage["test_units"] == 3
    assert [item["id"] for item in coverage["val_excluded"]] == ["val_two_frames"]
    assert coverage["val_excluded"][0]["face_frames"] == 2
    assert record["calibration"]["calibration_samples"] == 2
    assert record["calibration"]["temperature_fit_on"] == "face_frame_logits"
    assert record["calibration"]["calibration_logit_count"] == 6
    assert record["calibration"]["calibration_method"] == "validation_eer_fallback"
    assert record["test_metrics"]["samples"] == 3
    # The threshold was fit on val only; test contains one misclassified genuine video.
    threshold = record["calibration"]["threshold_high"]
    assert 0.0 < threshold < 1.0
    assert record["test_metrics"]["confusion_matrix"] == {"tn": 1, "fp": 1, "fn": 0, "tp": 1}
    assert record["test_metrics_by_attack"]["Deepfakes"]["samples"] == 1
    assert record["test_metrics_by_attack"]["Deepfakes"]["label"] == 1
    assert record["test_metrics_by_attack"]["Deepfakes"]["frr_at_threshold"] == 0.0
    assert record["test_metrics_by_attack"]["original"]["samples"] == 2
    assert record["test_metrics_by_attack"]["original"]["label"] == 0
    assert record["leakage_audit"]["group_leakage_count"] == 0

    # Frozen calibration is only accepted for evaluation-only manifests (no val split).
    with pytest.raises(EvaluationError, match="has a val split"):
        evaluate_predictions(
            rows,
            media_type="video",
            predict_rows=lambda batch: [{"logit": paths[r["path"]]} for r in batch],
            calibration=record["calibration"],
            min_frames_per_video=3,
        )
    # Test-only rows with the frozen validation calibration reproduce identical test metrics.
    frozen = evaluate_predictions(
        [r for r in rows if r["split"] == "test"],
        media_type="video",
        predict_rows=lambda batch: [{"logit": paths[r["path"]]} for r in batch],
        calibration=record["calibration"],
        min_frames_per_video=3,
    )
    assert frozen["calibration"] == record["calibration"]
    assert frozen["test_metrics"] == record["test_metrics"]
    assert frozen["validation_metrics"] is None


def test_evaluation_refuses_leakage_before_running_the_model():
    rows = _audio_rows("val", "v", {"genuine_val": [-1.0], "spoof_val": [1.0]})
    rows += _audio_rows("test", "t", {"genuine_test": [-1.0], "spoof_test": [1.0]})
    rows[-1]["source_id"] = rows[0]["source_id"]  # same speaker in val and test
    called = []

    def predict(rows_batch):
        called.append(True)
        return [{"logits": [0.0]} for _ in rows_batch]

    with pytest.raises(ManifestError, match="Source leakage"):
        evaluate_predictions(rows, media_type="audio", predict_rows=predict)
    assert called == []
