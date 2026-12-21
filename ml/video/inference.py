"""Independent video deepfake detector inference.

No audio result is read or combined here. Frame scores are model outputs,
aggregated to a video-level score by median over sampled face frames. A single
suspicious frame never makes the whole video SUSPICIOUS.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ml.shared.inference.common import (
    VIDEO_LIMITATIONS,
    ModelNotAvailable,
    classify_score,
    elapsed_ms,
    finite_round,
    load_metadata,
)
from ml.shared.model_registry.registry import model_paths
from ml.video.face_detection.detector import FaceDetector, align_face
from ml.video.preprocessing.video_io import probe_video, sample_frames

MIN_FACE_FRAMES = 3
DEFAULT_TEMPORAL_JUMP = 0.45
DEFAULT_TEMPORAL_IOU = 0.25


class VideoDetector:
    """PyTorch video detector (needs the torch package)."""

    runtime = "torch"

    def __init__(self, architecture: str | None = None, artifact_root: str | None = None):
        self.architecture = architecture or os.getenv("VIDEO_MODEL_ARCH", "xception")
        if self.architecture not in ("xception", "efficientnet_b0"):
            raise ModelNotAvailable(
                f"Video architecture '{self.architecture}' is not a frame classifier. "
                "Use xception or efficientnet_b0 for file analysis."
            )
        self.artifact_root = artifact_root
        self.weights_path, self.metadata_path = model_paths("video", self.architecture, artifact_root)
        self.metadata = load_metadata(self.metadata_path)
        if not self.weights_path.exists():
            raise ModelNotAvailable(f"Video model weights not found for {self.architecture}")
        self._init_from_metadata()
        self.face_detector = FaceDetector()
        self.model = self._build_model()
        try:
            torch = self._torch()
            state = torch.load(str(self.weights_path), map_location="cpu", weights_only=True)
            state = state.get("state_dict", state) if isinstance(state, dict) else state
            self.model.load_state_dict(state)
        except Exception as exc:
            raise ModelNotAvailable(f"Video model checkpoint could not be loaded: {exc}") from exc
        self.model.eval()

    def _init_from_metadata(self) -> None:
        input_cfg = self.metadata.get("input", {})
        self.image_size = int(input_cfg.get("image_size", 160))
        self.mean = np.asarray(input_cfg.get("mean", [0.485, 0.456, 0.406]), dtype=np.float32)
        self.std = np.asarray(input_cfg.get("std", [0.229, 0.224, 0.225]), dtype=np.float32)
        self.width_scale = float(input_cfg.get("width_scale", 0.25))
        self.threshold_low = float(self.metadata["threshold_low"])
        self.threshold_high = float(self.metadata["threshold_high"])
        self.temperature = float(self.metadata.get("temperature", 1.0))
        self.model_version = str(self.metadata.get("model_version", "unknown"))
        self.model_status = str(self.metadata.get("status", "UNKNOWN"))
        self.temporal_jump = float(self.metadata.get("temporal_heuristics", {}).get("score_jump_threshold", DEFAULT_TEMPORAL_JUMP))
        self.temporal_iou = float(self.metadata.get("temporal_heuristics", {}).get("face_box_iou_threshold", DEFAULT_TEMPORAL_IOU))
        self._lock = threading.Lock()

    @staticmethod
    def _torch():
        import torch

        return torch

    def _no_grad(self):
        return self._torch().no_grad()

    def _build_model(self):
        if self.architecture == "xception":
            from ml.video.models.xception import XceptionNet

            return XceptionNet(num_classes=2, width_scale=self.width_scale, dropout=0.2)
        if self.architecture == "efficientnet_b0":
            from ml.video.models.efficientnet import build_efficientnet_b0

            return build_efficientnet_b0(num_classes=2, dropout=0.2)
        raise ModelNotAvailable(f"Unsupported video architecture: {self.architecture}")

    def info(self) -> dict:
        return {
            "runtime": self.runtime,
            "architecture": self.architecture,
            "model_version": self.model_version,
            "model_status": self.model_status,
            "dataset": self.metadata.get("dataset"),
            "dataset_kind": self.metadata.get("dataset_kind"),
            "threshold_low": self.threshold_low,
            "threshold_high": self.threshold_high,
            "temperature": self.temperature,
            "image_size": self.image_size,
            "width_scale": self.width_scale,
            "face_detector": self.face_detector.backend,
            "score_is_calibrated_probability": bool(self.metadata.get("score_is_calibrated_probability", False)),
        }

    def _prepare_batch(self, crops: list[np.ndarray]) -> np.ndarray:
        tensors = []
        for crop in crops:
            rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
            resized = cv2.resize(rgb, (self.image_size, self.image_size), interpolation=cv2.INTER_AREA)
            arr = resized.astype(np.float32) / 255.0
            arr = (arr - self.mean) / self.std
            tensors.append(np.transpose(arr, (2, 0, 1)))
        return np.stack(tensors).astype(np.float32)

    def _predict_crops(self, crops: list[np.ndarray], batch_size: int = 8) -> tuple[np.ndarray, np.ndarray]:
        if not crops:
            return np.array([], dtype=float), np.array([], dtype=float)
        torch = self._torch()
        logits_out: list[np.ndarray] = []
        with self._lock, self._no_grad():
            for i in range(0, len(crops), batch_size):
                batch = torch.from_numpy(self._prepare_batch(crops[i : i + batch_size])).float()
                logits = self.model(batch)[:, 1]
                logits_out.append(logits.detach().cpu().numpy())
        logits = np.concatenate(logits_out).astype(float)
        z = np.clip(logits / max(self.temperature, 1e-3), -30.0, 30.0)
        scores = 1.0 / (1.0 + np.exp(-z))
        return logits, scores

    def score_crop(self, crop_bgr: np.ndarray) -> dict[str, Any]:
        started = time.perf_counter()
        logits, scores = self._predict_crops([crop_bgr])
        score = float(scores[0]) if len(scores) else None
        return {
            "score": round(score, 4) if score is not None else None,
            "logit": finite_round(logits[0]) if len(logits) else None,
            "classification": classify_score(score, self.threshold_low, self.threshold_high),
            "processing_ms": elapsed_ms(started),
        }

    def analyze_frame(self, frame_bgr: np.ndarray, timestamp_ms: int | None = None) -> dict[str, Any]:
        """Analyze one frame (used by real-time video). The result is provisional."""
        started = time.perf_counter()
        faces = self.face_detector.detect(frame_bgr, max_faces=3)
        base = {**self.info(), "provisional": True}
        if not faces:
            return {
                **base,
                "classification": "INCONCLUSIVE",
                "score": None,
                "face_detected": False,
                "reason": "No face detected in this frame.",
                "timestamp_ms": timestamp_ms,
                "processing_ms": elapsed_ms(started),
            }
        face = faces[0]
        crop = align_face(frame_bgr, face, output_size=self.image_size)
        if crop is None:
            return {
                **base,
                "classification": "INCONCLUSIVE",
                "score": None,
                "face_detected": True,
                "face_box": face.normalized_box(),
                "reason": "Face crop could not be aligned.",
                "timestamp_ms": timestamp_ms,
                "processing_ms": elapsed_ms(started),
            }
        scored = self.score_crop(crop)
        return {
            **base,
            "classification": scored["classification"],
            "score": scored["score"],
            "logit": scored["logit"],
            "face_detected": True,
            "face_box": face.normalized_box(),
            "face_confidence": finite_round(face.confidence),
            "face_backend": face.backend,
            "reason": "Single-frame model output. Provisional; one frame is not conclusive.",
            "timestamp_ms": timestamp_ms,
            "processing_ms": elapsed_ms(started),
        }

    def analyze_file(
        self,
        path: str,
        max_duration_seconds: float = 120.0,
        sample_interval_seconds: float = 0.5,
        max_frames: int = 60,
        artifact_dir: str | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        meta = probe_video(path, max_duration_seconds=max_duration_seconds)
        samples, effective_interval = sample_frames(path, meta, sample_interval_seconds, max_frames)

        timeline: list[dict[str, Any]] = []
        crops: list[np.ndarray | None] = []
        crop_positions: list[int] = []
        for sample in samples:
            frame = sample["frame"]
            faces = self.face_detector.detect(frame, max_faces=3)
            entry = {
                "timestamp_seconds": sample["timestamp_seconds"],
                "frame_index": sample["frame_index"],
                "face_detected": bool(faces),
                "face_confidence": None,
                "face_box": None,
                "face_backend": None,
                "score": None,
                "logit": None,
                "classification": "INCONCLUSIVE",
            }
            if faces:
                face = faces[0]
                entry["face_confidence"] = finite_round(face.confidence)
                entry["face_box"] = face.normalized_box()
                entry["face_backend"] = face.backend
                crop = align_face(frame, face, output_size=self.image_size)
                if crop is not None:
                    crops.append(crop)
                    crop_positions.append(len(timeline))
            timeline.append(entry)

        logits, scores = self._predict_crops(crops)
        for j, pos in enumerate(crop_positions):
            score = float(scores[j])
            timeline[pos]["score"] = round(score, 4)
            timeline[pos]["logit"] = finite_round(logits[j])
            timeline[pos]["classification"] = classify_score(score, self.threshold_low, self.threshold_high)

        scored = [e for e in timeline if e["score"] is not None]
        flags: list[str] = []
        reasons: list[str] = []
        aggregate_score: float | None = None
        classification = "INCONCLUSIVE"

        if not scored:
            flags.append("NO_FACE_DETECTED")
            reasons.append("No analyzable face was detected in the sampled frames.")
        elif len(scored) < MIN_FACE_FRAMES:
            aggregate_score = float(np.median([e["score"] for e in scored]))
            flags.append("INSUFFICIENT_FACE_FRAMES")
            reasons.append(
                f"Only {len(scored)} face frame(s) were analyzable; at least {MIN_FACE_FRAMES} are required for a video-level classification."
            )
        else:
            aggregate_score = float(np.median([e["score"] for e in scored]))
            classification = classify_score(aggregate_score, self.threshold_low, self.threshold_high)
            reasons.append(
                "Video-level score is the median of calibrated face-frame scores. "
                "A single suspicious frame cannot make the whole video SUSPICIOUS."
            )

        suspicious_frames = [e for e in timeline if e["score"] is not None and e["score"] >= self.threshold_high]
        suspicious_timestamps = [
            {"timestamp_seconds": e["timestamp_seconds"], "frame_index": e["frame_index"], "score": e["score"]}
            for e in suspicious_frames
        ]
        if len(scored) >= MIN_FACE_FRAMES and len(suspicious_frames) == 1 and classification != "SUSPICIOUS":
            flags.append("SINGLE_SUSPICIOUS_FRAME_NOT_CONCLUSIVE")

        temporal = _temporal_analysis(scored, self.temporal_jump, self.temporal_iou)
        evidence: list[dict[str, Any]] = []
        for e in suspicious_frames:
            evidence.append(
                {
                    "type": "VIDEO_FRAME",
                    "label": "SUSPICIOUS",
                    "start_seconds": e["timestamp_seconds"],
                    "end_seconds": e["timestamp_seconds"],
                    "frame_index": e["frame_index"],
                    "score": e["score"],
                    "description": (
                        f"Sampled frame at {e['timestamp_seconds']:.2f}s scored above the validation-calibrated "
                        f"suspicious threshold ({self.threshold_high:.3f}). One frame is not proof of video manipulation."
                    ),
                    "metadata": {
                        "face_box_normalized": e["face_box"],
                        "face_confidence": e["face_confidence"],
                        "face_backend": e["face_backend"],
                    },
                }
            )
        for ev in temporal["events"]:
            evidence.append(ev)

        artifacts: list[dict[str, Any]] = []
        if artifact_dir:
            artifacts = _render_video_evidence(Path(artifact_dir), samples, timeline, suspicious_frames, classification)

        if effective_interval != sample_interval_seconds:
            flags.append("SAMPLING_INTERVAL_INCREASED_FOR_FRAME_LIMIT")

        return {
            "media_type": "video",
            "classification": classification,
            "score": round(aggregate_score, 4) if aggregate_score is not None else None,
            "reason": " ".join(reasons),
            "score_interpretation": (
                "Median face-frame score for the 'manipulated' class after validation temperature scaling. "
                "It is a decision score, not proof of manipulation."
            ),
            "score_is_calibrated_probability": bool(self.metadata.get("score_is_calibrated_probability", False)),
            "aggregation": f"median of calibrated face-frame scores; minimum {MIN_FACE_FRAMES} face frames",
            "threshold_low": self.threshold_low,
            "threshold_high": self.threshold_high,
            "model_version": self.model_version,
            "architecture": self.architecture,
            "runtime": self.runtime,
            "model_status": self.model_status,
            "dataset": self.metadata.get("dataset"),
            "dataset_kind": self.metadata.get("dataset_kind"),
            "processing_ms": elapsed_ms(started),
            "video": {
                "duration_seconds": meta.duration_seconds,
                "fps": meta.fps,
                "frame_count": meta.frame_count,
                "width": meta.width,
                "height": meta.height,
                "sampled_frames": len(samples),
                "face_frames": len(scored),
                "sampling_interval_seconds": effective_interval,
                "max_frames": max_frames,
                "face_detector": self.face_detector.backend,
            },
            "timeline": timeline,
            "frame_classifications": timeline,
            "suspicious_frames": suspicious_frames,
            "suspicious_timestamps": suspicious_timestamps,
            "temporal_consistency": temporal,
            "evidence": evidence,
            "artifacts": artifacts,
            "flags": flags,
            "limitations": list(self.metadata.get("limitations") or VIDEO_LIMITATIONS),
        }


def _iou(a: dict, b: dict) -> float | None:
    if not a or not b:
        return None
    ax1, ay1 = a["x"], a["y"]
    ax2, ay2 = a["x"] + a["w"], a["y"] + a["h"]
    bx1, by1 = b["x"], b["y"]
    bx2, by2 = b["x"] + b["w"], b["y"] + b["h"]
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    union = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / union if union > 0 else None


def _temporal_analysis(scored: list[dict], jump_threshold: float, iou_threshold: float) -> dict:
    """Heuristic temporal consistency check, separate from the frame model."""
    events: list[dict[str, Any]] = []
    jumps: list[float] = []
    low_iou = 0
    for prev, cur in zip(scored, scored[1:]):
        if prev["score"] is None or cur["score"] is None:
            continue
        delta = abs(float(cur["score"]) - float(prev["score"]))
        jumps.append(delta)
        iou = _iou(prev["face_box"], cur["face_box"])
        jumped = delta >= jump_threshold
        shifted = iou is not None and iou < iou_threshold
        if shifted:
            low_iou += 1
        if jumped or shifted:
            parts = []
            if jumped:
                parts.append(f"frame score changed by {delta:.2f} (heuristic flag threshold {jump_threshold:.2f})")
            if shifted:
                parts.append(f"face box IoU dropped to {iou:.2f} (heuristic flag threshold {iou_threshold:.2f})")
            events.append(
                {
                    "type": "TEMPORAL_INCONSISTENCY",
                    "label": "REVIEW",
                    "start_seconds": prev["timestamp_seconds"],
                    "end_seconds": cur["timestamp_seconds"],
                    "score": cur["score"],
                    "description": "Temporal consistency flag: " + "; ".join(parts) + ". Heuristic indicator, not proof.",
                    "metadata": {
                        "score_delta": round(delta, 4),
                        "face_box_iou": round(iou, 4) if iou is not None else None,
                        "heuristic": True,
                    },
                }
            )
    mean_delta = float(np.mean(jumps)) if jumps else 0.0
    return {
        "method": "score_jump_and_face_box_jitter_heuristic",
        "model_based": False,
        "heuristic_thresholds": {"score_jump": jump_threshold, "face_box_iou": iou_threshold},
        "mean_abs_score_delta": round(mean_delta, 4),
        "consistency_index": round(max(0.0, min(1.0, 1.0 - mean_delta)), 4),
        "box_shift_events": low_iou,
        "compared_pairs": len(jumps),
        "events": events,
        "note": (
            "Consistency index = 1 - mean absolute consecutive score change. It is a descriptive heuristic, "
            "not a validated probability. No CNN-LSTM temporal checkpoint is installed by default."
        ),
    }


def _annotated_frame(frame: np.ndarray, entry: dict, threshold_high: float) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]
    box = entry.get("face_box")
    if box:
        x1, y1 = int(box["x"] * w), int(box["y"] * h)
        x2, y2 = int((box["x"] + box["w"]) * w), int((box["y"] + box["h"]) * h)
        color = (0, 60, 255) if entry["classification"] == "SUSPICIOUS" else (60, 200, 220)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
    label = entry["classification"]
    score = "n/a" if entry["score"] is None else f"{entry['score']:.2f}"
    text = f"t={entry['timestamp_seconds']:.2f}s {label} {score}"
    cv2.rectangle(out, (0, 0), (min(w, 8 + 9 * len(text)), 24), (8, 12, 20), -1)
    cv2.putText(out, text, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (235, 240, 245), 1, cv2.LINE_AA)
    return out


def _render_video_evidence(
    artifact_dir: Path,
    samples: list[dict],
    timeline: list[dict],
    suspicious_frames: list[dict],
    classification: str,
) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    try:
        artifact_dir.mkdir(parents=True, exist_ok=True)
        by_ts = {e["timestamp_seconds"]: e for e in timeline}
        for entry in suspicious_frames[:8]:
            sample = next((s for s in samples if s["frame_index"] == entry["frame_index"]), None)
            if sample is None:
                continue
            img = _annotated_frame(sample["frame"], entry, 0.0)
            name = f"frame_{entry['frame_index']:06d}.jpg"
            cv2.imwrite(str(artifact_dir / name), img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            entry["artifact_name"] = name
            artifacts.append(
                {
                    "kind": "VIDEO_FRAME",
                    "relative_path": name,
                    "frame_index": entry["frame_index"],
                    "timestamp_seconds": entry["timestamp_seconds"],
                    "classification": entry["classification"],
                }
            )

        # Timeline montage: sampled frames with face boxes, chosen evenly.
        picks = samples[:8] if len(samples) <= 8 else [samples[int(i)] for i in np.linspace(0, len(samples) - 1, 8).astype(int)]
        thumbs = []
        for s in picks:
            entry = by_ts.get(s["timestamp_seconds"])
            if entry is None:
                continue
            img = _annotated_frame(s["frame"], entry, 0.0)
            tw = 224
            th = max(1, int(img.shape[0] * tw / img.shape[1]))
            thumbs.append(cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA))
        if thumbs:
            th = min(t.shape[0] for t in thumbs)
            thumbs = [cv2.resize(t, (224, th)) for t in thumbs]
            cols = 4
            rows = (len(thumbs) + cols - 1) // cols
            montage = np.full((rows * th + 34, cols * 224, 3), 12, dtype=np.uint8)
            for i, t in enumerate(thumbs):
                r, c = divmod(i, cols)
                montage[34 + r * th : 34 + (r + 1) * th, c * 224 : (c + 1) * 224] = t
            cv2.putText(
                montage,
                f"VIDEO SAMPLE TIMELINE | video={classification} | MODEL OUTPUT - NOT PROOF OF MANIPULATION",
                (10, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (225, 235, 245),
                1,
                cv2.LINE_AA,
            )
            cv2.imwrite(str(artifact_dir / "timeline_montage.jpg"), montage, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            artifacts.append(
                {
                    "kind": "VIDEO_TIMELINE",
                    "relative_path": "timeline_montage.jpg",
                    "classification": classification,
                }
            )
    except Exception:
        return artifacts
    return artifacts
