#!/usr/bin/env python3
"""Build a small development-corpus of face crops for the video pipeline.

IMPORTANT: This is not FaceForensics++, Celeb-DF, DFDC or WildDeepfake. All
crops come from one public NASA portrait (the scikit-image "astronaut" sample,
Eileen Collins) and synthetic image manipulations. It exists only to exercise
real face detection, real model training, calibration and video-level
aggregation when licensed video datasets are not available.

Identity/source-disjoint splitting is impossible with one source and is
explicitly disclosed in the model metadata. Production training scripts enforce
source and video-ID leakage checks.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.video.face_detection.detector import FaceDetector, align_face  # noqa: E402

OUT_SIZE = 160
WORK_SIZE = 224
SPLITS = {"train": (20, 20), "val": (5, 5), "test": (5, 5)}  # (real videos, fake videos)
FRAMES_PER_VIDEO = 5
FAKE_STYLES = ("local_blur", "face_warp", "swap_blend", "lowres_recompress")


def benign_frame(base: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    h, w = base.shape[:2]
    angle = float(rng.uniform(-3.5, 3.5))
    scale = float(rng.uniform(0.98, 1.03))
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale)
    img = cv2.warpAffine(base, matrix, (w, h), borderMode=cv2.BORDER_REFLECT)
    alpha = float(rng.uniform(0.9, 1.1))
    beta = float(rng.uniform(-12, 12))
    img = cv2.convertScaleAbs(img, alpha=alpha, beta=beta)
    if rng.random() < 0.5:
        img = cv2.GaussianBlur(img, (0, 0), float(rng.uniform(0.2, 0.7)))
    noise = rng.normal(0, float(rng.uniform(0.5, 3.0)), img.shape)
    img = np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    quality = int(rng.integers(75, 96))
    ok, enc = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if ok:
        img = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return cv2.resize(img, (OUT_SIZE, OUT_SIZE), interpolation=cv2.INTER_AREA)


def fake_frame(base: np.ndarray, rng: np.random.Generator, style: str) -> np.ndarray:
    h, w = base.shape[:2]
    img = base.copy()
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    if style == "local_blur":
        cx, cy = w * rng.uniform(0.44, 0.56), h * rng.uniform(0.46, 0.58)
        rx, ry = w * rng.uniform(0.24, 0.34), h * rng.uniform(0.28, 0.38)
        mask = (((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1.0).astype(np.float32)
        mask = cv2.GaussianBlur(mask, (0, 0), 9)[..., None]
        blur = cv2.GaussianBlur(img, (0, 0), float(rng.uniform(2.0, 3.6)))
        img = (blur * mask + img * (1 - mask)).astype(np.uint8)
        img = cv2.convertScaleAbs(img, alpha=float(rng.uniform(1.0, 1.12)), beta=float(rng.uniform(-14, 8)))
    elif style == "face_warp":
        amp = float(rng.uniform(2.6, 5.2))
        phase = float(rng.uniform(0, 6.28))
        center = np.exp(-(((xx - w / 2) / (w * 0.30)) ** 2 + ((yy - h / 2) / (h * 0.38)) ** 2))
        map_x = (xx + amp * np.sin(yy / 17.0 + phase) * center).astype(np.float32)
        map_y = (yy + amp * np.sin(xx / 15.0 + phase) * center).astype(np.float32)
        img = cv2.remap(img, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        img = cv2.convertScaleAbs(img, alpha=float(rng.uniform(0.92, 1.08)), beta=float(rng.uniform(-18, 18)))
    elif style == "swap_blend":
        donor = cv2.flip(base, 1)
        donor = cv2.GaussianBlur(donor, (0, 0), float(rng.uniform(2.0, 4.0)))
        donor = cv2.convertScaleAbs(donor, alpha=float(rng.uniform(0.86, 1.14)), beta=float(rng.uniform(-20, 20)))
        mask = (((xx - w * 0.5) / (w * 0.36)) ** 2 + ((yy - h * 0.52) / (h * 0.44)) ** 2 <= 1.0).astype(np.float32)
        mask = cv2.GaussianBlur(mask, (0, 0), 10)[..., None] * float(rng.uniform(0.45, 0.72))
        img = (donor * mask + img * (1 - mask)).astype(np.uint8)
    elif style == "lowres_recompress":
        small = cv2.resize(img, (int(rng.integers(42, 64)), int(rng.integers(42, 64))), interpolation=cv2.INTER_AREA)
        img = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
        img = cv2.GaussianBlur(img, (0, 0), float(rng.uniform(0.8, 1.8)))
        img = cv2.convertScaleAbs(img, alpha=float(rng.uniform(0.95, 1.15)), beta=float(rng.uniform(-20, 20)))
    else:
        raise ValueError(style)

    noise = rng.normal(0, float(rng.uniform(1.0, 5.0)), img.shape)
    img = np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    quality = int(rng.integers(45, 86)) if style != "lowres_recompress" else int(rng.integers(35, 65))
    ok, enc = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if ok:
        img = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return cv2.resize(img, (OUT_SIZE, OUT_SIZE), interpolation=cv2.INTER_AREA)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default=str(ROOT / "datasets" / "fixtures" / "video" / "astronaut.png"))
    parser.add_argument("--output", default=str(ROOT / "datasets" / "dev_calibration" / "video"))
    args = parser.parse_args()

    out_dir = Path(args.output)
    raw = cv2.imread(args.image)
    if raw is None:
        raise SystemExit(f"Cannot read base portrait: {args.image}")
    detector = FaceDetector()
    faces = detector.detect(raw)
    if not faces:
        raise SystemExit("Face detector did not find a face in the base portrait")
    base = align_face(raw, faces[0], output_size=WORK_SIZE, margin=0.26)
    if base is None:
        raise SystemExit("Face alignment failed")
    base_dir = out_dir / "base"
    base_dir.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(base_dir / "astronaut_face.png"), base)

    rng = np.random.default_rng(20261217)
    rows: list[dict] = []
    video_ids = {"real": [], "fake": []}
    for split, (n_real, n_fake) in SPLITS.items():
        for label, count, prefix in ((0, n_real, "real"), (1, n_fake, "fake")):
            for v in range(count):
                video_id = f"{prefix}_{split}_{v:03d}"
                video_ids["fake" if label else "real"].append(video_id)
                style = FAKE_STYLES[v % len(FAKE_STYLES)] if label == 1 else "none"
                for frame_idx in range(FRAMES_PER_VIDEO):
                    img = fake_frame(base, rng, style) if label == 1 else benign_frame(base, rng)
                    rel = Path("images") / split / prefix / f"{video_id}_{frame_idx:02d}.jpg"
                    target = out_dir / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    cv2.imwrite(str(target), img, [int(cv2.IMWRITE_JPEG_QUALITY), 96])
                    rows.append(
                        {
                            "path": str(rel),
                            "label": label,
                            "source_id": "astronaut_dev_single_identity",
                            "split": split,
                            "video_id": video_id,
                            "frame_index": frame_idx,
                            "manipulation": style,
                        }
                    )

    manifest_path = out_dir / "frames.jsonl"
    with manifest_path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")
    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "kind": "development_calibration",
        "warning": (
            "Single public-domain NASA portrait (scikit-image astronaut sample) with synthetic image manipulations. "
            "NOT FaceForensics++, Celeb-DF, DFDC or WildDeepfake. No identity-level split is possible. "
            "Metrics from this corpus are pipeline-validation numbers only."
        ),
        "image_size": OUT_SIZE,
        "frames_per_video": FRAMES_PER_VIDEO,
        "fake_styles": list(FAKE_STYLES),
        "counts": {
            split: {
                "frames": sum(1 for r in rows if r["split"] == split),
                "real_videos": sum(1 for r in rows if r["split"] == split and r["label"] == 0) // FRAMES_PER_VIDEO,
                "fake_videos": sum(1 for r in rows if r["split"] == split and r["label"] == 1) // FRAMES_PER_VIDEO,
            }
            for split in SPLITS
        },
        "base_image_source": "scikit-image astronaut sample (NASA public-domain portrait); https://github.com/scikit-image/scikit-image",
    }
    (out_dir / "manifest.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Wrote {len(rows)} frames for {sum(len(v) for v in video_ids.values())} development videos to {manifest_path}")


if __name__ == "__main__":
    main()
