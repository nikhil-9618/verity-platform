#!/usr/bin/env python3
"""Score labelled audio clips with the audio detector and print a summary.

Works with the PyTorch checkpoint (--runtime torch) or the exported ONNX graph
(--runtime onnx, the path the live server uses).

Input manifest: JSONL rows with {path, label} where label is 0/REAL for real
speech and 1/AI for synthetic speech. Paths are relative to the manifest folder
unless absolute.

Usage:
  .venv/bin/python scripts/audio_score_report.py \
      --manifest datasets/audio_v2/segments.jsonl --split test --runtime onnx
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def load_rows(manifest: Path, split: str | None) -> list[dict]:
    rows = []
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if split and row.get("split") != split:
            continue
        label = row["label"]
        row["is_ai"] = 1 if (label == 1 or str(label).upper() == "AI") else 0
        path = Path(row["path"])
        if not path.is_absolute():
            path = (manifest.parent / path).resolve()
            if not path.exists() and (ROOT / row["path"]).exists():
                path = (ROOT / row["path"]).resolve()
        row["abs_path"] = str(path)
        rows.append(row)
    return rows


def percentile(values: list[float], q: float) -> float:
    return float(np.percentile(np.asarray(values, dtype=float), q)) if values else float("nan")


def summarize(values: list[float], threshold_low: float, threshold_high: float) -> dict:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "median": round(float(np.median(values)), 4),
        "mean": round(float(np.mean(values)), 4),
        "p10": round(percentile(values, 10), 4),
        "p90": round(percentile(values, 90), 4),
        "min": round(float(np.min(values)), 4),
        "max": round(float(np.max(values)), 4),
        "above_threshold_high": int(sum(v >= threshold_high for v in values)),
        "at_or_below_threshold_low": int(sum(v <= threshold_low for v in values)),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--split", default=None)
    parser.add_argument("--runtime", choices=["torch", "onnx"], default="onnx")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    manifest = Path(args.manifest)
    rows = load_rows(manifest, args.split)
    if args.limit:
        rows = rows[: args.limit]
    if not rows:
        raise SystemExit("No rows to score")

    if args.runtime == "onnx":
        from ml.audio.inference_onnx import OnnxAudioDetector

        detector = OnnxAudioDetector("cnn_logmel")
    else:
        from ml.audio.inference import AudioDetector

        detector = AudioDetector("cnn_logmel")

    low = float(detector.threshold_low)
    high = float(detector.threshold_high)
    print(f"model={detector.metadata.get('model_version')} runtime={args.runtime} threshold_low={low} threshold_high={high}")

    real_scores: list[float] = []
    ai_scores: list[float] = []
    by_source: dict[str, list[float]] = {}
    for i, row in enumerate(rows, 1):
        result = detector.analyze_file(row["abs_path"])
        score = float(result["score"])
        (ai_scores if row["is_ai"] else real_scores).append(score)
        source = str(row.get("source_id") or row.get("system") or row.get("speaker") or "unknown")
        by_source.setdefault(source, []).append(score)
        if i % 200 == 0:
            print(f"  scored {i}/{len(rows)}", flush=True)

    out = {
        "real": summarize(real_scores, low, high),
        "synthetic": summarize(ai_scores, low, high),
        "by_source": {k: round(float(np.median(v)), 4) for k, v in sorted(by_source.items())},
    }
    if real_scores and ai_scores:
        from ml.shared.evaluation.metrics import compute_metrics

        labels = [0] * len(real_scores) + [1] * len(ai_scores)
        scores = real_scores + ai_scores
        metrics = compute_metrics(labels, scores, threshold=high)
        out["window_metrics"] = {
            k: metrics[k]
            for k in ("accuracy", "precision", "recall", "f1", "roc_auc", "eer", "eer_threshold", "far", "frr")
        }
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
