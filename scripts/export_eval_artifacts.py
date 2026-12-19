#!/usr/bin/env python3
"""Export preprocessing configs, training configs and evaluation CSVs from model metadata.

Usage:
  python scripts/export_eval_artifacts.py --artifact-root ml/artifacts
  python scripts/export_eval_artifacts.py --artifact-root ml/artifacts/production

For each available model in the artifact root, this writes:
- a preprocessing JSON file next to the weights;
- a training config JSON file next to the weights;
- a metrics CSV file under docs/evaluation/.

Metrics come only from the model metadata written by a real training or
calibration run. Missing models and unavailable benchmark datasets are skipped.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.shared.model_registry.registry import (  # noqa: E402
    AUDIO_MODEL_FILES,
    VIDEO_MODEL_FILES,
    model_paths,
)

SCALAR_METRICS = (
    "samples",
    "threshold",
    "accuracy",
    "precision",
    "recall",
    "f1",
    "far",
    "frr",
    "roc_auc",
    "average_precision",
    "eer",
    "eer_threshold",
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _metric_rows(metadata: dict, metrics: dict | None, split: str) -> list[dict]:
    if not isinstance(metrics, dict):
        return []
    rows = []
    dataset = metadata.get("dataset", "")
    for key in SCALAR_METRICS:
        if key not in metrics:
            continue
        value = metrics.get(key)
        rows.append(
            {
                "dataset": dataset,
                "split": split,
                "metric": key,
                "value": "" if value is None else value,
                "threshold": metrics.get("threshold", ""),
                "samples": metrics.get("samples", ""),
            }
        )
    return rows


def export_root(artifact_root: str | None, eval_dir: Path) -> list[Path]:
    eval_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for media_type, table in (("audio", AUDIO_MODEL_FILES), ("video", VIDEO_MODEL_FILES)):
        for arch in table:
            weights_path, metadata_path = model_paths(media_type, arch, artifact_root)
            if not metadata_path.exists() or not weights_path.exists():
                continue
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            version = str(metadata.get("model_version", "unknown"))
            prefix = f"{media_type}_{arch}-{version}"

            preprocess = {
                "media_type": media_type,
                "architecture": arch,
                "model_version": version,
                "input": metadata.get("input", {}),
                "aggregation": metadata.get("aggregation"),
                "window_calibration": metadata.get("window_calibration"),
                "preprocess": metadata.get("preprocessing"),
            }
            preprocess_path = weights_path.parent / f"{prefix}-preprocess.json"
            _write_json(preprocess_path, preprocess)
            written.append(preprocess_path)

            training = dict(metadata.get("training") or {})
            train_config = {
                "media_type": media_type,
                "architecture": arch,
                "model_version": version,
                "status": metadata.get("status"),
                "dataset": metadata.get("dataset"),
                "dataset_kind": metadata.get("dataset_kind"),
                "manifest_sha256": metadata.get("manifest_sha256"),
                **training,
            }
            train_path = weights_path.parent / f"{prefix}-train.json"
            _write_json(train_path, train_config)
            written.append(train_path)

            rows: list[dict] = []
            rows.extend(_metric_rows(metadata, metadata.get("validation_metrics"), "validation"))
            rows.extend(_metric_rows(metadata, metadata.get("test_metrics"), "test"))
            rows.extend(_metric_rows(metadata, metadata.get("frame_level_validation_metrics"), "validation_frame_level"))
            rows.extend(_metric_rows(metadata, metadata.get("frame_level_test_metrics"), "test_frame_level"))
            if rows:
                csv_path = eval_dir / f"{prefix}-eval.csv"
                with csv_path.open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(
                        handle,
                        fieldnames=["dataset", "split", "metric", "value", "threshold", "samples"],
                    )
                    writer.writeheader()
                    writer.writerows(rows)
                written.append(csv_path)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Export model configs and evaluation CSV files")
    parser.add_argument("--artifact-root", default=None)
    parser.add_argument("--eval-dir", default=str(ROOT / "docs" / "evaluation"))
    args = parser.parse_args()
    written = export_root(args.artifact_root, Path(args.eval_dir))
    for path in written:
        print(f"wrote {path}")
    if not written:
        print("No model artifacts found.")


if __name__ == "__main__":
    main()
