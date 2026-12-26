"""Real-time video frame processing with rolling provisional aggregation."""
from __future__ import annotations

import base64
import binascii
import time
from collections import deque
from typing import Any

import cv2
import numpy as np

from ml.shared.inference.common import classify_provisional
from realtime.audio_stream import StreamInputError, _safe_timestamp_ms


def _decode_image_base64(value) -> bytes:
    if not isinstance(value, str) or not value:
        raise StreamInputError("video_frame message needs a non-empty image_base64 field")
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise StreamInputError("image_base64 is not valid base64") from exc
    if not raw or len(raw) > 900_000:
        raise StreamInputError("Frame is empty or too large")
    return raw


def _iou(a: dict | None, b: dict | None) -> float | None:
    if not a or not b:
        return None
    ax1, ay1 = a["x"], a["y"]
    ax2, ay2 = a["x"] + a["w"], a["y"] + a["h"]
    bx1, by1 = b["x"], b["y"]
    bx2, by2 = b["x"] + b["w"], b["y"] + b["h"]
    iw, ih = max(0.0, min(ax2, bx2) - max(ax1, bx1)), max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = iw * ih
    union = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / union if union > 0 else None


class VideoStreamProcessor:
    """Analyze sampled live frames. Frames are held briefly in memory only."""

    def __init__(self, detector, min_frames: int = 5, max_history: int = 30, margin: float = 0.0):
        self.detector = detector
        self.margin = max(0.0, float(margin))
        self.min_frames = max(1, int(min_frames))
        self.history: deque[dict[str, Any]] = deque(maxlen=max(1, int(max_history)))
        self.total_frames = 0

    def ready_info(self) -> dict:
        return {
            "mode": "video",
            "provisional": True,
            "storage": "Live video frames are not recorded or stored by default.",
            "min_face_frames_for_stream_result": self.min_frames,
            "rolling_history_frames": self.history.maxlen,
            "provisional_margin": self.margin,
            "model": self.detector.info(),
        }

    def process(self, message: dict, fallback_timestamp_ms: int, dropped: int = 0) -> dict:
        started = time.perf_counter()
        raw = _decode_image_base64(message.get("image_base64"))
        frame = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None or frame.ndim != 3:
            raise StreamInputError("Frame could not be decoded as an image")
        h, w = frame.shape[:2]
        if h > 2160 or w > 3840 or h < 32 or w < 32:
            raise StreamInputError("Frame dimensions are outside allowed limits")
        timestamp_ms = _safe_timestamp_ms(message.get("timestamp_ms"), fallback_timestamp_ms)
        result = self.detector.analyze_frame(frame, timestamp_ms)
        self.total_frames += 1

        entry = {
            "timestamp_ms": timestamp_ms,
            "score": result.get("score"),
            "classification": result.get("classification"),
            "face_detected": bool(result.get("face_detected")),
            "face_box": result.get("face_box"),
        }
        self.history.append(entry)
        valid = [e for e in self.history if e["face_detected"] and e["score"] is not None]
        sufficient = len(valid) >= self.min_frames
        median_score = float(np.median([e["score"] for e in valid])) if valid else None
        threshold_low = float(self.detector.threshold_low)
        threshold_high = float(self.detector.threshold_high)
        if sufficient and median_score is not None:
            stream_classification = classify_provisional(median_score, threshold_low, threshold_high, self.margin)
        else:
            stream_classification = "INCONCLUSIVE"

        temporal_alert = False
        temporal_note = ""
        if len(valid) >= 2:
            prev, cur = valid[-2], valid[-1]
            jump_threshold = float(getattr(self.detector, "temporal_jump", 0.45))
            iou_threshold = float(getattr(self.detector, "temporal_iou", 0.25))
            score_delta = abs(float(cur["score"]) - float(prev["score"]))
            iou = _iou(prev.get("face_box"), cur.get("face_box"))
            if score_delta >= jump_threshold:
                temporal_alert = True
                temporal_note = f"Frame score changed by {score_delta:.2f} between the last two face frames. Heuristic flag, not proof."
            elif iou is not None and iou < iou_threshold:
                temporal_alert = True
                temporal_note = f"Face box IoU dropped to {iou:.2f} between the last two frames. Heuristic flag, not proof."

        latency = round((time.perf_counter() - started) * 1000.0, 2)
        per_frame_class = classify_provisional(result.get("score"), threshold_low, threshold_high, self.margin)
        alert_state = "PROVISIONAL_SUSPICIOUS" if per_frame_class == "SUSPICIOUS" else ("PROVISIONAL_GENUINE" if per_frame_class == "GENUINE" else "INCONCLUSIVE")
        return {
            "type": "video_result",
            "timestamp_ms": timestamp_ms,
            "frame_index": self.total_frames - 1,
            "classification": per_frame_class,
            "score": result.get("score"),
            "provisional": True,
            "provisional_margin": self.margin,
            "alert_state": alert_state,
            "face_detected": bool(result.get("face_detected")),
            "face_box": result.get("face_box"),
            "face_confidence": result.get("face_confidence"),
            "reason": result.get("reason", ""),
            "stream": {
                "total_frames": self.total_frames,
                "face_frames_in_window": len(valid),
                "min_face_frames": self.min_frames,
                "median_score": round(median_score, 4) if median_score is not None else None,
                "classification": stream_classification,
                "sufficient_evidence": sufficient,
                "window_size": self.history.maxlen,
                "temporal_alert": temporal_alert,
                "temporal_note": temporal_note,
                "provisional": True,
            },
            "model_version": result.get("model_version"),
            "architecture": result.get("architecture"),
            "model_status": result.get("model_status"),
            "threshold_low": result.get("threshold_low"),
            "threshold_high": result.get("threshold_high"),
            "latency_ms": latency,
            "inference_ms": result.get("processing_ms"),
            "backpressure_dropped": int(dropped),
            "note": (
                "Real-time frame result. No frames are stored. A single frame and a short window are not conclusive. "
                f"A score within {self.margin:.2f} of the threshold stays INCONCLUSIVE."
            ),
        }
