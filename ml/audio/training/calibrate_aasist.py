"""Calibrate the official AASIST (ASVspoof 2019 LA) checkpoint on local data.

The official 0.30M-parameter AASIST checkpoint is released under the MIT licence
by NAVER Corp. / clovaai and redistributed by
SpeechAntiSpoofingBenchmarks/AASIST (see ml/audio/models/AASIST_LICENSE.txt).
Weights are not retrained here. Validation data fits a temperature and the
two decision thresholds; the held-out test split is only used for reporting.

For a real study, point --raw-root at the ASVspoof evaluation / WaveFake audio
with the same two-folder layout, or use the benchmark manifest tooling.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.audio.inference import AASIST_CONFIG  # noqa: E402
from ml.audio.models.aasist import Model as AASISTNet  # noqa: E402
from ml.audio.preprocessing.audio_io import decode_audio, normalize_waveform  # noqa: E402
from ml.shared.evaluation.metrics import (  # noqa: E402
    calibrate_thresholds,
    compute_metrics,
    fit_temperature,
    score_from_logits,
)
from ml.shared.model_registry.registry import model_paths  # noqa: E402

TARGET = 64_600
HOP = 32_000
SAMPLE_RATE = 16_000
SILENCE_RMS = 0.001

AASIST_LIMITATIONS = [
    "Modern synthetic speech can be acoustically convincing. A low score does not prove that audio is genuine.",
    "AASIST is trained on ASVspoof 2019 LA. Upstream evaluation reports 0.83% EER in-domain but 12.35% on ASVspoof2021 LA, 17.04% on ASVspoof2021 DF, 43.01% on InTheWild and 51.05% on CD-ADD. Cross-dataset performance is much weaker.",
    "Audio classification is not identity verification. A cloned voice can imitate a real person.",
    "The local thresholds were calibrated on a small development corpus, not on a deployment population. Recalibrate on representative data before operational use.",
    "Real-time windows shorter than 64,600 samples are repeated to fill the input, unlike the upstream evaluation protocol.",
    "Background noise, compression, microphones and unseen synthesis systems change scores.",
]

UPSTREAM_REPORTED = {
    "source": "https://huggingface.co/SpeechAntiSpoofingBenchmarks/AASIST (model card, accessed 2026-12-17); checkpoint from clovaai/aasist, MIT licence",
    "evaluation_protocol": "official checkpoint, deterministic first-64600-sample window, see upstream model card",
    "results": [
        {"dataset": "ASVspoof2019_LA", "relation": "in-domain", "eer_percent": 0.83, "n_trials": 71237},
        {"dataset": "ASVspoof2021_LA", "relation": "cross-dataset", "eer_percent": 12.35, "n_trials": 181566},
        {"dataset": "ASVspoof2021_DF", "relation": "cross-dataset", "eer_percent": 17.04, "n_trials": 611829},
        {"dataset": "InTheWild", "relation": "cross-dataset", "eer_percent": 43.01, "n_trials": 31779},
        {"dataset": "CD-ADD", "relation": "cross-dataset", "eer_percent": 51.05, "n_trials": 20786},
    ],
}


def infer_source(path: Path) -> str:
    stem = path.stem
    m = re.match(r"ls_(\d+)_", stem)
    if m:
        return f"librispeech:spk:{m.group(1)}"
    m = re.match(r"tts_([a-z]+)_", stem)
    if m:
        return f"tts:{m.group(1)}"
    return f"file:{stem}"


def collect_windows(raw_root: Path) -> dict[str, list[dict]]:
    data: dict[str, list[dict]] = {"train": [], "val": [], "test": []}
    for split in data:
        split_dir = raw_root / split
        if not split_dir.is_dir():
            continue
        for path in sorted(split_dir.iterdir()):
            if path.suffix.lower() not in (".wav", ".flac", ".mp3", ".m4a"):
                continue
            decoded = decode_audio(path, target_sr=SAMPLE_RATE, max_duration_seconds=60)
            samples = normalize_waveform(decoded.samples)
            label = 1 if path.name.lower().startswith("tts_") else 0
            source = infer_source(path)
            n = len(samples)
            if n < TARGET:
                starts = [0]
            else:
                starts = list(range(0, n - TARGET + 1, HOP))
                if starts[-1] != n - TARGET:
                    starts.append(n - TARGET)
            for start in starts:
                chunk = samples[start : start + TARGET]
                if len(chunk) < TARGET:
                    reps = TARGET // len(chunk) + 1
                    chunk = np.tile(chunk, reps)[:TARGET]
                if float(np.sqrt(np.mean(chunk**2))) < SILENCE_RMS:
                    continue
                data[split].append(
                    {
                        "samples": chunk.astype(np.float32),
                        "label": label,
                        "source_id": source,
                        "file": path.name,
                        "start": round(start / SAMPLE_RATE, 3),
                        "end": round((start + TARGET) / SAMPLE_RATE, 3),
                    }
                )
    return data


def predict(net: torch.nn.Module, rows: list[dict], batch_size: int = 8) -> np.ndarray:
    out: list[float] = []
    net.eval()
    with torch.no_grad():
        for i in range(0, len(rows), batch_size):
            batch = np.stack([r["samples"] for r in rows[i : i + batch_size]])
            _, logits = net(torch.from_numpy(batch))
            # Upstream: logits[:, 1] is bona fide. Negate for the 'manipulated' score.
            out.extend((-logits[:, 1]).cpu().numpy().tolist())
    return np.asarray(out, dtype=float)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-root", default=str(ROOT / "datasets" / "dev_calibration" / "audio" / "raw"))
    parser.add_argument("--artifact-root", default=None)
    parser.add_argument("--version", default="aasist-asvspoof2019la-official-dev-v0.1.0")
    parser.add_argument("--target-far", type=float, default=0.05)
    parser.add_argument("--target-frr", type=float, default=0.05)
    parser.add_argument("--json-out", default=str(ROOT / "ml" / "artifacts" / "audio" / "aasist_eval_windows.json"))
    args = parser.parse_args()

    torch.manual_seed(42)
    np.random.seed(42)
    data = collect_windows(Path(args.raw_root))
    for split, rows in data.items():
        srcs = sorted({r["source_id"] for r in rows})
        labels = [r["label"] for r in rows]
        print(f"{split}: windows={len(rows)} genuine={labels.count(0)} spoof={labels.count(1)} sources={srcs}")
    overlap = set(r["source_id"] for r in data["train"]) & set(r["source_id"] for r in data["test"])
    overlap |= set(r["source_id"] for r in data["val"]) & set(r["source_id"] for r in data["test"])
    if overlap:
        raise SystemExit(f"Source overlap across splits: {sorted(overlap)}")
    if not data["val"] or not data["test"]:
        raise SystemExit("Need val and test raw data")

    weights_path, metadata_path = model_paths("audio", "aasist", args.artifact_root)
    net = AASISTNet(AASIST_CONFIG)
    state = torch.load(str(weights_path), map_location="cpu", weights_only=True)
    state = state.get("state_dict", state) if isinstance(state, dict) else state
    net.load_state_dict(state, strict=True)

    val_logits = predict(net, data["val"])
    test_logits = predict(net, data["test"])
    y_val = np.asarray([r["label"] for r in data["val"]], dtype=int)
    y_test = np.asarray([r["label"] for r in data["test"]], dtype=int)
    temperature = fit_temperature(val_logits, y_val)
    val_scores = score_from_logits(val_logits, temperature)
    test_scores = score_from_logits(test_logits, temperature)
    thresholds = calibrate_thresholds(y_val, val_scores, target_far=args.target_far, target_frr=args.target_frr)
    threshold_high = float(thresholds["threshold_high"])
    val_metrics = compute_metrics(y_val, val_scores, threshold=threshold_high)
    test_metrics = compute_metrics(y_test, test_scores, threshold=threshold_high)
    print(f"validation threshold_high={threshold_high} EER={val_metrics['eer']} ROC-AUC={val_metrics['roc_auc']}")
    print(f"test EER={test_metrics['eer']} ROC-AUC={test_metrics['roc_auc']} F1={test_metrics['f1']}")

    _, metadata_path = model_paths("audio", "aasist", args.artifact_root)
    metadata_path.parent.mkdir(parents=True, exist_ok=True)
    metadata = {
        "media_type": "audio",
        "architecture": "aasist",
        "model_version": args.version,
        "status": "PRETRAINED_ASVSPOOF2019_LA_LOCAL_CALIBRATION",
        "upstream_checkpoint": "AASIST.pth (clovaai/aasist, MIT licence, redistributed by SpeechAntiSpoofingBenchmarks/AASIST)",
        "trained_at": "upstream release (ASVspoof 2019 LA training; no retraining in this project)",
        "calibrated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": "ASVspoof 2019 LA (pretrained). Local calibration: LibriSpeech + Piper TTS development corpus.",
        "dataset_kind": "pretrained_benchmark_checkpoint_dev_calibrated",
        "metrics_scope": (
            "Local validation/test metrics use 4.04-second windows from the small development calibration corpus "
            "(unseen LibriSpeech speakers and unseen Piper voices). This is a local cross-dataset check, not ASVspoof evaluation."
        ),
        "dataset_warning": (
            "The official checkpoint was trained on ASVspoof 2019 LA, which is not redistributed here. Local thresholds "
            "come from a tiny development corpus. Upstream cross-dataset EER degrades sharply (InTheWild 43.01%). "
            "Do not present validation scores as real-world accuracy."
        ),
        "split_policy": "source-disjoint: LibriSpeech speakers and Piper voices differ between train/val/test",
        "source_splits": {split: sorted({r["source_id"] for r in rows}) for split, rows in data.items()},
        "window_calibration": {"samples": TARGET, "hop_samples": HOP, "seconds": round(TARGET / SAMPLE_RATE, 4)},
        "input": {
            "type": "raw_waveform",
            "sample_rate": SAMPLE_RATE,
            "samples": TARGET,
            "window_samples": TARGET,
            "hop_samples": HOP,
            "window_seconds": round(TARGET / SAMPLE_RATE, 4),
            "hop_seconds": round(HOP / SAMPLE_RATE, 4),
            "tile_pad": True,
            "score_direction": "manipulated logit = -(bona fide logit)",
        },
        "threshold_low": thresholds["threshold_low"],
        "threshold_high": threshold_high,
        "temperature": round(temperature, 6),
        "calibration": thresholds,
        "score_is_calibrated_probability": False,
        "validation_metrics": val_metrics,
        "test_metrics": test_metrics,
        "upstream_reported": UPSTREAM_REPORTED,
        "limitations": AASIST_LIMITATIONS,
        "notes": "AASIST compared against CNN Log-Mel baseline on the same development corpus. No weights were fine-tuned.",
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json_out).write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Saved metadata: {metadata_path}")


if __name__ == "__main__":
    main()
