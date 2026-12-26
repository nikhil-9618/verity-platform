"""Train and calibrate an independent audio detector.

Example (development calibration corpus):
  python -m ml.audio.training.train_audio --manifest datasets/dev_calibration/audio/segments.jsonl \
      --arch cnn_logmel --epochs 12 --version dev-v0.1.0

Example (real benchmark data, once access is granted):
  python -m ml.audio.training.train_audio --manifest datasets/manifests/asvspoof2019_la.jsonl \
      --arch rawnet2 --epochs 30 --version asvspoof-la-v1.0.0 \
      --dataset-name "ASVspoof 2019 LA" --dataset-kind benchmark

Manifest: JSONL with {path, label (0 genuine / 1 spoof), source_id, split}.
Splits must be source/identity disjoint. This script refuses to train if any
source_id appears in more than one split.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from datetime import datetime, timezone
from pathlib import Path

import librosa
import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

from ml.audio.features.features import N_MELS, SAMPLE_RATE, log_mel_spectrogram, segment_for_model
from ml.audio.models.cnn_logmel import AudioCNN
from ml.audio.models.rawnet2 import RawNet2
from ml.audio.preprocessing.audio_io import decode_audio, normalize_waveform
from ml.shared.evaluation.metrics import calibrate_thresholds, compute_metrics, fit_temperature, score_from_logits
from ml.shared.inference.common import AUDIO_LIMITATIONS
from ml.shared.model_registry.registry import model_paths


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def binary_ce_with_smoothing(out: torch.Tensor, targets: torch.Tensor, smoothing: float) -> torch.Tensor:
    """Binary cross-entropy on the fake-vs-genuine logit with label smoothing."""
    logit = out[:, 1]
    target = targets.float() * (1.0 - smoothing) + 0.5 * smoothing
    return F.binary_cross_entropy_with_logits(logit, target)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            for key in ("path", "label", "source_id", "split"):
                if key not in row:
                    raise ValueError(f"Manifest row missing {key}")
            if int(row["label"]) not in (0, 1):
                raise ValueError("Labels must be 0 or 1")
            if row["split"] not in ("train", "val", "test"):
                raise ValueError("split must be train, val or test")
            rows.append(row)
    if not rows:
        raise ValueError("Manifest is empty")
    check_leakage(rows)
    return rows


def check_leakage(rows: list[dict]) -> None:
    """Refuse training when a source identity crosses split boundaries."""
    seen: dict[str, set[str]] = {}
    for row in rows:
        seen.setdefault(str(row["source_id"]), set()).add(str(row["split"]))
    leaked = {src: splits for src, splits in seen.items() if len(splits) > 1}
    if leaked:
        examples = ", ".join(f"{k}:{sorted(v)}" for k, v in list(leaked.items())[:5])
        raise ValueError(f"Source leakage detected across splits: {examples}")
    for split in ("train", "val", "test"):
        labels = {int(r["label"]) for r in rows if r["split"] == split}
        if split in ("train", "val") and labels != {0, 1}:
            raise ValueError(f"Split '{split}' must contain both classes, got {sorted(labels)}")


class AudioManifestDataset(Dataset):
    def __init__(
        self,
        rows: list[dict],
        arch: str,
        train: bool = False,
        channel_augment: bool = False,
        channel_probability: float = 0.4,
    ):
        self.rows = rows
        self.arch = arch
        self.train = train
        self.channel_augment = bool(channel_augment) and train
        self.channel_probability = channel_probability
        self.rng = np.random.default_rng(42)
        self.cache: list[tuple[np.ndarray, int]] | None = None
        if self.channel_augment:
            from scipy.signal import butter

            # Telephone/microphone-like channel: 300-3400 Hz band plus noise.
            self._channel_sos = butter(4, [300, 3400], btype="band", fs=SAMPLE_RATE, output="sos")

    def __len__(self) -> int:
        return len(self.rows)

    def _load_raw(self, path: str) -> np.ndarray:
        decoded = decode_audio(path, target_sr=SAMPLE_RATE, max_duration_seconds=30)
        x = normalize_waveform(decoded.samples)
        if self.arch == "cnn_logmel":
            return segment_for_model(x, 0, len(x), SAMPLE_RATE)
        return x

    def __getitem__(self, idx: int):
        row = self.rows[idx]
        if self.cache is None:
            self.cache = [self._load_raw(r["path"]) for r in self.rows]
        x = self.cache[idx].copy()
        if self.train and len(x) > 1024:
            # Light augmentation: gain, additive noise and circular time shift.
            x = x * float(self.rng.uniform(0.75, 1.0))
            if self.rng.random() < 0.5:
                snr_db = float(self.rng.uniform(20, 40))
                noise = self.rng.normal(0, 1, size=x.shape).astype(np.float32)
                signal_power = float(np.mean(x**2)) + 1e-8
                noise_power = signal_power / (10 ** (snr_db / 10))
                x = x + noise * np.sqrt(noise_power)
            shift = int(self.rng.integers(-800, 801))
            x = np.roll(x, shift).astype(np.float32)
            # Pitch shift (+/-3 semitones) and time stretch (0.5x-2x), each with p=0.3.
            if self.rng.random() < 0.3:
                steps = float(self.rng.uniform(-3.0, 3.0))
                x = librosa.effects.pitch_shift(y=x, sr=SAMPLE_RATE, n_steps=steps).astype(np.float32)
            if self.rng.random() < 0.3:
                rate = float(self.rng.uniform(0.5, 2.0))
                stretched = librosa.effects.time_stretch(y=x, rate=rate).astype(np.float32)
                if len(stretched) >= len(x):
                    x = stretched[: len(x)]
                else:
                    x = np.pad(stretched, (0, len(x) - len(stretched)))
            if self.channel_augment and self.rng.random() < self.channel_probability:
                # Real captures in this app go through a phone or laptop microphone,
                # so the model must see that channel during training too.
                from scipy.signal import sosfilt

                x = sosfilt(self._channel_sos, x).astype(np.float32)
                peak = float(np.max(np.abs(x))) + 1e-8
                x = x / peak * 0.6
                snr_db = float(self.rng.uniform(15, 35))
                signal_power = float(np.mean(x**2)) + 1e-8
                x = x + self.rng.normal(0, 1, size=x.shape).astype(np.float32) * np.sqrt(
                    signal_power / (10 ** (snr_db / 10))
                )

        label = int(row["label"])
        if self.arch == "cnn_logmel":
            spec = log_mel_spectrogram(x, SAMPLE_RATE, N_MELS)
            if self.train:
                # SpecAugment-style masking: hide short frequency/time bands.
                fill = float(np.mean(spec))
                for _ in range(2):
                    f = int(self.rng.integers(2, 9))
                    f0 = int(self.rng.integers(0, max(1, spec.shape[0] - f)))
                    spec[f0 : f0 + f, :] = fill
                for _ in range(2):
                    width = int(self.rng.integers(4, 18))
                    t0 = int(self.rng.integers(0, max(1, spec.shape[1] - width)))
                    spec[:, t0 : t0 + width] = fill
            return torch.from_numpy(spec)[None, :, :].float(), label
        target = 64_600
        if len(x) < target:
            x = np.pad(x, (0, target - len(x)))
        return torch.from_numpy(x[:target])[None, :].float(), label


def evaluate(model: torch.nn.Module, rows: list[dict], arch: str) -> tuple[np.ndarray, np.ndarray]:
    ds = AudioManifestDataset(rows, arch=arch, train=False)
    loader = DataLoader(ds, batch_size=16, shuffle=False)
    logits, labels = [], []
    model.eval()
    with torch.no_grad():
        for x, y in loader:
            out = model(x)
            logits.extend(out[:, 1].cpu().numpy().tolist())
            labels.extend(y.numpy().tolist())
    return np.asarray(labels, dtype=int), np.asarray(logits, dtype=float)


def train(args: argparse.Namespace) -> dict:
    set_seed(args.seed)
    manifest_path = Path(args.manifest)
    rows = load_manifest(manifest_path)
    root = manifest_path.parent

    def resolve(r: dict) -> dict:
        p = Path(r["path"])
        if not p.is_absolute():
            p = (root / p).resolve()
        return {**r, "path": str(p)}

    rows = [resolve(r) for r in rows]
    train_rows = [r for r in rows if r["split"] == "train"]
    val_rows = [r for r in rows if r["split"] == "val"]
    test_rows = [r for r in rows if r["split"] == "test"]
    if not test_rows:
        raise ValueError("Manifest needs a held-out test split")
    print(f"Audio training: arch={args.arch} train={len(train_rows)} val={len(val_rows)} test={len(test_rows)}")

    if args.arch == "cnn_logmel":
        model: torch.nn.Module = AudioCNN(n_mels=N_MELS, channels=(16, 32, 64, 128), dropout=0.35)
    elif args.arch == "rawnet2":
        model = RawNet2(num_classes=2, sample_rate=SAMPLE_RATE)
    else:
        raise ValueError("arch must be cnn_logmel or rawnet2")

    train_ds = AudioManifestDataset(
        train_rows, arch=args.arch, train=True, channel_augment=args.channel_augment
    )
    val_ds = AudioManifestDataset(val_rows, arch=args.arch, train=False)
    labels = [int(r["label"]) for r in train_rows]
    counts = np.bincount(labels, minlength=2)
    weights = [1.0 / max(counts[y], 1) for y in labels]
    sampler = WeightedRandomSampler(weights=weights, num_samples=len(weights), replacement=True)
    train_loader = DataLoader(train_ds, batch_size=args.batch_size, sampler=sampler)
    val_loader = DataLoader(val_ds, batch_size=16, shuffle=False)

    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    best_eer = float("inf")
    best_epoch = 0
    best_state = None
    stale_epochs = 0
    history = []
    for epoch in range(1, args.epochs + 1):
        model.train()
        total_loss, seen = 0.0, 0
        for x, y in train_loader:
            optimizer.zero_grad()
            out = model(x)
            loss = binary_ce_with_smoothing(out, y, args.label_smoothing)
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item()) * len(y)
            seen += len(y)
        model.eval()
        val_loss, val_seen = 0.0, 0
        val_labels: list[int] = []
        val_logits_epoch: list[float] = []
        with torch.no_grad():
            for x, y in val_loader:
                out = model(x)
                val_loss += float(binary_ce_with_smoothing(out, y, args.label_smoothing).item()) * len(y)
                val_seen += len(y)
                val_labels.extend(int(v) for v in y.cpu().numpy().tolist())
                val_logits_epoch.extend(float(v) for v in out[:, 1].cpu().numpy().tolist())
        tr_loss = total_loss / max(seen, 1)
        va_loss = val_loss / max(val_seen, 1)
        epoch_metrics = compute_metrics(
            np.asarray(val_labels, dtype=int),
            score_from_logits(np.asarray(val_logits_epoch, dtype=float), 1.0),
            threshold=0.5,
        )
        val_eer = float(epoch_metrics["eer"]) if epoch_metrics["eer"] is not None else 1.0
        history.append({"epoch": epoch, "train_loss": round(tr_loss, 5), "val_loss": round(va_loss, 5), "val_eer": round(val_eer, 5)})
        print(f"epoch {epoch:02d}/{args.epochs} train_loss={tr_loss:.4f} val_loss={va_loss:.4f} val_eer={val_eer:.4f}")
        if val_eer < best_eer - 1e-6:
            best_eer = val_eer
            best_epoch = epoch
            stale_epochs = 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            stale_epochs += 1
            if args.patience > 0 and stale_epochs >= args.patience and epoch < args.epochs:
                print(f"Early stopping at epoch {epoch}: validation EER did not improve for {args.patience} epochs.")
                break

    assert best_state is not None
    model.load_state_dict(best_state)

    y_val, val_logits = evaluate(model, val_rows, args.arch)
    y_test, test_logits = evaluate(model, test_rows, args.arch)
    temperature = fit_temperature(val_logits, y_val)
    val_scores = score_from_logits(val_logits, temperature)
    test_scores = score_from_logits(test_logits, temperature)

    thresholds = calibrate_thresholds(y_val, val_scores, target_far=args.target_far, target_frr=args.target_frr)
    threshold_high = float(thresholds["threshold_high"])
    val_metrics = compute_metrics(y_val, val_scores, threshold=threshold_high)
    test_metrics = compute_metrics(y_test, test_scores, threshold=threshold_high)
    print(f"val EER={val_metrics['eer']} ROC-AUC={val_metrics['roc_auc']} threshold_high={threshold_high}")
    print(f"test EER={test_metrics['eer']} ROC-AUC={test_metrics['roc_auc']} F1={test_metrics['f1']}")

    weights_path, metadata_path = model_paths("audio", args.arch, args.artifact_root)
    weights_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(best_state, weights_path)

    source_split = {
        "train": sorted({str(r["source_id"]) for r in train_rows}),
        "val": sorted({str(r["source_id"]) for r in val_rows}),
        "test": sorted({str(r["source_id"]) for r in test_rows}),
    }
    metadata = {
        "media_type": "audio",
        "architecture": args.arch,
        "model_version": args.version,
        "status": args.status,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset": args.dataset_name,
        "dataset_kind": args.dataset_kind,
        "manifest_file": str(manifest_path),
        "manifest_sha256": _sha256_file(manifest_path),
        "metrics_scope": (
            "Utterance/window-level metrics on the named benchmark manifest. Temperature and thresholds were fit on the "
            "validation split only; the test split is reported after training/selection."
            if args.dataset_kind == "benchmark"
            else "Segment-level metrics on the development calibration corpus. Not a deepfake benchmark result."
        ),
        "dataset_warning": (
            "Real datasets (ASVspoof 2019/2021, WaveFake) were not available. This checkpoint is a development "
            "calibration baseline for pipeline validation only. Do not present its metrics as real-world accuracy."
            if args.dataset_kind != "benchmark"
            else "Measured on the named benchmark split. Cross-dataset generalization is still required."
        ),
        "split_policy": "source/identity-disjoint splits; manifest checked for leakage",
        "source_splits": source_split,
        "input": (
            {
                "type": "log_mel",
                "sample_rate": SAMPLE_RATE,
                "input_channels": 1,
                "channels": [16, 32, 64, 128],
                "n_mels": N_MELS,
                "n_fft": 512,
                "win_length_samples": 400,
                "win_seconds": 0.025,
                "hop_length_samples": 160,
                "hop_seconds": 0.010,
                "segment_seconds": 2.0,
                "normalization": "DC removal then peak normalization to 0.95 on the waveform; log-mel dB top_db=80; no dataset mean/std normalization",
                "dropout": 0.35,
            }
            if args.arch == "cnn_logmel"
            else {
                "type": "raw_waveform",
                "sample_rate": SAMPLE_RATE,
                "channels": 1,
                "samples": 64_600,
                "normalization": "DC removal then peak normalization to 0.95 on the waveform; zero padding to 64,600 samples",
            }
        ),
        "threshold_low": thresholds["threshold_low"],
        "threshold_high": threshold_high,
        "temperature": round(temperature, 6),
        "calibration": thresholds,
        "score_is_calibrated_probability": False,
        "training": {
            "epochs": args.epochs,
            "epochs_completed": len(history),
            "best_epoch": best_epoch,
            "batch_size": args.batch_size,
            "optimizer": "AdamW",
            "learning_rate": args.lr,
            "weight_decay": args.weight_decay,
            "loss": "binary_cross_entropy_with_label_smoothing",
            "label_smoothing": args.label_smoothing,
            "seed": args.seed,
            "model_selection": "minimum_validation_eer",
            "early_stopping_patience": args.patience,
            "augmentation": {
                "pitch_shift_semitones": [-3.0, 3.0],
                "pitch_shift_probability": 0.3,
                "time_stretch_rate": [0.5, 2.0],
                "time_stretch_probability": 0.3,
                "gain": [0.75, 1.0],
                "additive_noise_snr_db": [20, 40],
                "circular_shift_samples": [-800, 800],
                "specaugment_masks": 2,
                "channel_simulation": (
                    {"band_hz": [300, 3400], "probability": 0.4, "additive_noise_snr_db": [15, 35]}
                    if args.channel_augment
                    else None
                ),
            },
            "history": history,
        },
        "validation_metrics": val_metrics,
        "test_metrics": test_metrics,
        "limitations": AUDIO_LIMITATIONS
        + (
            [
                "Development calibration corpus only: a small LibriSpeech validation subset and two Piper TTS voices. "
                "Speaker and generator diversity are far below ASVspoof or WaveFake.",
            ]
            if args.dataset_kind != "benchmark"
            else []
        ),
        "notes": args.notes,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Saved weights: {weights_path}")
    print(f"Saved metadata: {metadata_path}")
    return metadata


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train an independent audio deepfake detector")
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--arch", choices=["cnn_logmel", "rawnet2"], default="cnn_logmel")
    parser.add_argument("--artifact-root", default=None)
    parser.add_argument("--version", default="dev-v0.1.0")
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--label-smoothing", type=float, default=0.05)
    parser.add_argument("--patience", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--target-far", type=float, default=0.05)
    parser.add_argument("--target-frr", type=float, default=0.05)
    parser.add_argument("--status", default="DEVELOPMENT_CALIBRATION_ONLY")
    parser.add_argument("--dataset-name", default="LibriSpeech validation subset + Piper TTS (dev calibration corpus)")
    parser.add_argument("--dataset-kind", choices=["development_calibration", "benchmark"], default="development_calibration")
    parser.add_argument("--notes", default="")
    parser.add_argument(
        "--channel-augment",
        action="store_true",
        help="Add band-limited, noisy microphone-style copies during training",
    )
    return parser.parse_args()


if __name__ == "__main__":
    train(parse_args())
