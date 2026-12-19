"""Train and calibrate an independent frame-level video detector.

Manifest JSONL: {path, label (0 genuine/1 manipulated), source_id, split,
video_id, frame_index}. Production manifests must have source-disjoint splits.
The single-source development corpus requires --allow-single-source-dev.

Example:
  python -m ml.video.training.train_video --manifest datasets/dev_calibration/video/frames.jsonl \
      --arch xception --width-scale 0.25 --image-size 160 --epochs 8 \
      --allow-single-source-dev --version dev-v0.1.0

Benchmark (after license access):
  python -m ml.video.training.train_video --manifest datasets/manifests/ffpp_xception_faces.jsonl \
      --arch xception --image-size 299 --epochs 20 --dataset-kind benchmark
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

from ml.shared.evaluation.metrics import calibrate_thresholds, compute_metrics, fit_temperature, score_from_logits
from ml.shared.inference.common import VIDEO_LIMITATIONS
from ml.shared.model_registry.registry import model_paths
from ml.video.models.efficientnet import build_efficientnet_b0
from ml.video.models.xception import XceptionNet

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def binary_ce_with_smoothing(out: torch.Tensor, targets: torch.Tensor, smoothing: float) -> torch.Tensor:
    """Binary cross-entropy on the fake-vs-genuine logit with soft labels and smoothing."""
    logit = out[:, 1]
    target = targets.float() * (1.0 - smoothing) + 0.5 * smoothing
    return F.binary_cross_entropy_with_logits(logit, target)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path: Path, allow_single_source_dev: bool) -> list[dict]:
    rows: list[dict] = []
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
            row["path"] = str((path.parent / row["path"]).resolve()) if not Path(row["path"]).is_absolute() else row["path"]
            if not Path(row["path"]).is_file():
                raise FileNotFoundError(row["path"])
            rows.append(row)
    if not rows:
        raise ValueError("Manifest is empty")
    sources: dict[str, set[str]] = {}
    videos: dict[str, set[str]] = {}
    for r in rows:
        sources.setdefault(str(r["source_id"]), set()).add(r["split"])
        if r.get("video_id"):
            videos.setdefault(str(r["video_id"]), set()).add(r["split"])
    leaked_sources = {k: sorted(v) for k, v in sources.items() if len(v) > 1}
    leaked_videos = {k: sorted(v) for k, v in videos.items() if len(v) > 1}
    if leaked_videos:
        raise ValueError(f"Video leakage across splits: {list(leaked_videos.items())[:5]}")
    if leaked_sources and not allow_single_source_dev:
        raise ValueError(f"Source leakage across splits: {list(leaked_sources.items())[:5]}")
    for split in ("train", "val"):
        labels = {int(r["label"]) for r in rows if r["split"] == split}
        if labels != {0, 1}:
            raise ValueError(f"Split '{split}' must contain both classes, got {sorted(labels)}")
    return rows


class FaceCropDataset(Dataset):
    def __init__(self, rows: list[dict], image_size: int, train: bool = False):
        self.rows = rows
        self.image_size = image_size
        self.train = train
        self.mean = np.asarray(IMAGENET_MEAN, dtype=np.float32)
        self.std = np.asarray(IMAGENET_STD, dtype=np.float32)
        self.rng = np.random.default_rng(42)

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, idx: int):
        row = self.rows[idx]
        img = cv2.imread(row["path"], cv2.IMREAD_COLOR)
        if img is None:
            raise RuntimeError(f"Could not read image: {row['path']}")
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        img = cv2.resize(img, (self.image_size, self.image_size), interpolation=cv2.INTER_AREA)
        if self.train and self.rng.random() < 0.5:
            img = cv2.flip(img, 1)
        if self.train and self.rng.random() < 0.4:
            gain = float(self.rng.uniform(0.92, 1.08))
            img = np.clip(img.astype(np.float32) * gain, 0, 255).astype(np.uint8)
        arr = img.astype(np.float32) / 255.0
        arr = (arr - self.mean) / self.std
        tensor = torch.from_numpy(np.transpose(arr, (2, 0, 1))).float()
        return tensor, int(row["label"])


def predict(model: torch.nn.Module, rows: list[dict], image_size: int) -> tuple[np.ndarray, np.ndarray]:
    ds = FaceCropDataset(rows, image_size=image_size, train=False)
    loader = DataLoader(ds, batch_size=16, shuffle=False)
    logits, labels = [], []
    model.eval()
    with torch.no_grad():
        for x, y in loader:
            logits.extend(model(x)[:, 1].cpu().numpy().tolist())
            labels.extend(y.numpy().tolist())
    return np.asarray(labels, dtype=int), np.asarray(logits, dtype=float)


def aggregate_by_video(rows: list[dict], scores: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    groups: dict[str, list[tuple[float, int]]] = {}
    for row, score in zip(rows, scores):
        groups.setdefault(str(row.get("video_id") or f"frame:{row['path']}"), []).append((float(score), int(row["label"])))
    labels, medians = [], []
    for items in groups.values():
        labels.append(items[0][1])
        medians.append(float(np.median([s for s, _ in items])))
    return np.asarray(labels, dtype=int), np.asarray(medians, dtype=float)


def train(args: argparse.Namespace) -> dict:
    set_seed(args.seed)
    manifest_path = Path(args.manifest)
    rows = load_manifest(manifest_path, allow_single_source_dev=args.allow_single_source_dev)
    train_rows = [r for r in rows if r["split"] == "train"]
    val_rows = [r for r in rows if r["split"] == "val"]
    test_rows = [r for r in rows if r["split"] == "test"]
    if not test_rows:
        raise ValueError("Manifest needs a held-out test split")
    print(f"Video training: arch={args.arch} image={args.image_size} train={len(train_rows)} val={len(val_rows)} test={len(test_rows)}")

    if args.arch == "xception":
        model: torch.nn.Module = XceptionNet(num_classes=2, width_scale=args.width_scale, dropout=0.2)
        input_cfg = {
            "type": "face_crop",
            "image_size": args.image_size,
            "width_scale": args.width_scale,
            "mean": IMAGENET_MEAN,
            "std": IMAGENET_STD,
            "color": "RGB",
        }
    elif args.arch == "efficientnet_b0":
        model = build_efficientnet_b0(num_classes=2, dropout=0.2)
        input_cfg = {
            "type": "face_crop",
            "image_size": args.image_size,
            "width_scale": 1.0,
            "mean": IMAGENET_MEAN,
            "std": IMAGENET_STD,
            "color": "RGB",
        }
    else:
        raise ValueError("arch must be xception or efficientnet_b0")

    train_ds = FaceCropDataset(train_rows, args.image_size, train=True)
    val_ds = FaceCropDataset(val_rows, args.image_size, train=False)
    labels = [int(r["label"]) for r in train_rows]
    counts = np.bincount(labels, minlength=2)
    weights = [1.0 / max(counts[y], 1) for y in labels]
    sampler = WeightedRandomSampler(weights=weights, num_samples=len(weights), replacement=True)
    train_loader = DataLoader(train_ds, batch_size=args.batch_size, sampler=sampler)
    val_loader = DataLoader(val_ds, batch_size=16, shuffle=False)

    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    best_auc = -1.0
    best_epoch = 0
    best_state = None
    stale_epochs = 0
    history: list[dict] = []
    for epoch in range(1, args.epochs + 1):
        model.train()
        total_loss, seen = 0.0, 0
        for x, y in train_loader:
            optimizer.zero_grad()
            y_soft = y.float()
            if args.mixup_alpha > 0:
                lam = float(np.random.beta(args.mixup_alpha, args.mixup_alpha))
                perm = torch.randperm(x.size(0))
                x = lam * x + (1.0 - lam) * x[perm]
                y_soft = lam * y_soft + (1.0 - lam) * y_soft[perm]
            out = model(x)
            loss = binary_ce_with_smoothing(out, y_soft, args.label_smoothing)
            loss.backward()
            optimizer.step()
            total_loss += float(loss.item()) * len(y)
            seen += len(y)
        model.eval()
        val_loss, val_seen = 0.0, 0
        val_labels_epoch: list[int] = []
        val_logits_epoch: list[float] = []
        with torch.no_grad():
            for x, y in val_loader:
                out = model(x)
                val_loss += float(binary_ce_with_smoothing(out, y.float(), args.label_smoothing).item()) * len(y)
                val_seen += len(y)
                val_labels_epoch.extend(int(v) for v in y.cpu().numpy().tolist())
                val_logits_epoch.extend(float(v) for v in out[:, 1].cpu().numpy().tolist())
        tr, va = total_loss / max(seen, 1), val_loss / max(val_seen, 1)
        epoch_scores = score_from_logits(np.asarray(val_logits_epoch, dtype=float), 1.0)
        y_epoch_video, scores_epoch_video = aggregate_by_video(val_rows, epoch_scores)
        epoch_metrics = compute_metrics(y_epoch_video, scores_epoch_video, threshold=0.5)
        val_auc = float(epoch_metrics["roc_auc"]) if epoch_metrics["roc_auc"] is not None else -1.0
        history.append({"epoch": epoch, "train_loss": round(tr, 5), "val_loss": round(va, 5), "val_video_auc": round(val_auc, 5)})
        print(f"epoch {epoch:02d}/{args.epochs} train_loss={tr:.4f} val_loss={va:.4f} val_video_auc={val_auc:.4f}")
        if val_auc > best_auc + 1e-6:
            best_auc = val_auc
            best_epoch = epoch
            stale_epochs = 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            stale_epochs += 1
            if args.patience > 0 and stale_epochs >= args.patience and epoch < args.epochs:
                print(f"Early stopping at epoch {epoch}: validation video AUC did not improve for {args.patience} epochs.")
                break

    assert best_state is not None
    model.load_state_dict(best_state)
    y_val_frames, val_logits = predict(model, val_rows, args.image_size)
    y_test_frames, test_logits = predict(model, test_rows, args.image_size)
    temperature = fit_temperature(val_logits, y_val_frames)
    val_scores = score_from_logits(val_logits, temperature)
    test_scores = score_from_logits(test_logits, temperature)

    # Video-level calibration follows the deployed aggregation: median score across frames.
    y_val_video, val_video_scores = aggregate_by_video(val_rows, val_scores)
    y_test_video, test_video_scores = aggregate_by_video(test_rows, test_scores)
    thresholds = calibrate_thresholds(y_val_video, val_video_scores, target_far=args.target_far, target_frr=args.target_frr)
    threshold_high = float(thresholds["threshold_high"])
    val_video_metrics = compute_metrics(y_val_video, val_video_scores, threshold=threshold_high)
    test_video_metrics = compute_metrics(y_test_video, test_video_scores, threshold=threshold_high)
    test_frame_metrics = compute_metrics(y_test_frames, test_scores, threshold=threshold_high)
    val_frame_metrics = compute_metrics(y_val_frames, val_scores, threshold=threshold_high)
    print(
        f"video-level val EER={val_video_metrics['eer']} test EER={test_video_metrics['eer']} "
        f"ROC-AUC={test_video_metrics['roc_auc']} threshold_high={threshold_high}"
    )
    print(f"frame-level test accuracy={test_frame_metrics['accuracy']} EER={test_frame_metrics['eer']}")

    weights_path, metadata_path = model_paths("video", args.arch, args.artifact_root)
    weights_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(best_state, weights_path)
    metadata = {
        "media_type": "video",
        "architecture": args.arch,
        "model_version": args.version,
        "status": args.status,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset": args.dataset_name,
        "dataset_kind": args.dataset_kind,
        "manifest_file": str(manifest_path),
        "manifest_sha256": _sha256_file(manifest_path),
        "metrics_scope": (
            "Video-level metrics aggregate frame scores by median per video_id, matching deployed file analysis. "
            + (
                "Development corpus only: one NASA portrait, synthetic crops, no identity-level split."
                if args.allow_single_source_dev or args.dataset_kind != "benchmark"
                else "Benchmark manifest evaluation."
            )
        ),
        "dataset_warning": (
            "Real datasets (FaceForensics++, Celeb-DF, DFDC, WildDeepfake) were not available. "
            "This checkpoint and its metrics are for pipeline validation only and are not evidence of real-world deepfake detection."
            if args.dataset_kind != "benchmark"
            else "Measured on the named benchmark split. Cross-dataset evaluation (for example FF++ to Celeb-DF) is still required."
        ),
        "split_policy": (
            "video_id-disjoint; single source identity (development only)"
            if args.allow_single_source_dev
            else "source_id-disjoint and video_id-disjoint"
        ),
        "input": input_cfg,
        "threshold_low": thresholds["threshold_low"],
        "threshold_high": threshold_high,
        "temperature": round(temperature, 6),
        "calibration": thresholds,
        "score_is_calibrated_probability": False,
        "aggregation": "median of calibrated face-frame scores; minimum 3 face frames",
        "temporal_heuristics": {"score_jump_threshold": 0.45, "face_box_iou_threshold": 0.25},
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
            "mixup_alpha": args.mixup_alpha,
            "seed": args.seed,
            "model_selection": "maximum_validation_video_roc_auc",
            "early_stopping_patience": args.patience,
            "transfer_learning": "from scratch; no ImageNet-pretrained weights were used in this workspace",
            "aggregation_for_selection": "median frame score per video_id",
            "augmentation": {"horizontal_flip_probability": 0.5, "gain": [0.92, 1.08], "gain_probability": 0.4, "mixup_alpha": args.mixup_alpha},
            "history": history,
        },
        "validation_metrics": val_video_metrics,
        "test_metrics": test_video_metrics,
        "frame_level_test_metrics": test_frame_metrics,
        "frame_level_validation_metrics": val_frame_metrics,
        "limitations": VIDEO_LIMITATIONS
        + (
            [
                "Development calibration corpus: all face crops come from one identity and synthetic image edits. "
                "Metrics will not transfer to real deepfake videos.",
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
    parser = argparse.ArgumentParser(description="Train an independent video deepfake frame detector")
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--arch", choices=["xception", "efficientnet_b0"], default="xception")
    parser.add_argument("--artifact-root", default=None)
    parser.add_argument("--image-size", type=int, default=160)
    parser.add_argument("--width-scale", type=float, default=0.25)
    parser.add_argument("--version", default="dev-v0.1.0")
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--label-smoothing", type=float, default=0.05)
    parser.add_argument("--mixup-alpha", type=float, default=0.2)
    parser.add_argument("--patience", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--target-far", type=float, default=0.1)
    parser.add_argument("--target-frr", type=float, default=0.1)
    parser.add_argument("--status", default="DEVELOPMENT_CALIBRATION_ONLY")
    parser.add_argument("--dataset-name", default="Single-subject NASA portrait + synthetic manipulations (dev calibration corpus)")
    parser.add_argument("--dataset-kind", choices=["development_calibration", "benchmark"], default="development_calibration")
    parser.add_argument("--allow-single-source-dev", action="store_true")
    parser.add_argument("--notes", default="XceptionNet frame classifier for video pipeline validation.")
    return parser.parse_args()


if __name__ == "__main__":
    train(parse_args())
