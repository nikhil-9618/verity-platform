"""Real-time audio window processing (independent streaming audio pipeline)."""
from __future__ import annotations

import base64
import binascii
import math
import time

import numpy as np
from scipy.signal import resample_poly

from ml.audio.preprocessing.audio_io import normalize_waveform
from ml.shared.inference.common import classify_provisional

TARGET_SR = 16_000


class StreamInputError(ValueError):
    """A client message could not be processed as a valid stream input."""


def _decode_pcm16_base64(value) -> np.ndarray:
    if not isinstance(value, str) or not value:
        raise StreamInputError("audio message needs a non-empty pcm16_base64 field")
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise StreamInputError("pcm16_base64 is not valid base64") from exc
    if len(raw) < 2 or len(raw) % 2 != 0:
        raise StreamInputError("PCM16 payload must contain complete 16-bit samples")
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


class AudioStreamProcessor:
    """Process successive overlapping audio windows.

    No raw audio is written to disk or to the database. Each call returns a
    provisional, timestamped model result.
    """

    def __init__(self, detector, sample_rate: int = TARGET_SR, max_bytes: int = 1_000_000, margin: float = 0.0):
        self.detector = detector
        self.sample_rate = sample_rate
        self.max_bytes = max_bytes
        self.margin = max(0.0, float(margin))
        self.windows_processed = 0
        self.invalid_windows = 0

    def ready_info(self) -> dict:
        return {
            "mode": "audio",
            "provisional": True,
            "storage": "Live audio is not recorded or stored by default.",
            "sample_rate": self.sample_rate,
            "target_window_seconds": 2.0,
            "provisional_margin": self.margin,
            "model": self.detector.info(),
        }

    def process(self, message: dict, fallback_timestamp_ms: int, dropped: int = 0) -> dict:
        started = time.perf_counter()
        pcm = _decode_pcm16_base64(message.get("pcm16_base64"))
        if len(pcm) * 2 > self.max_bytes:
            raise StreamInputError("Audio window is too large")
        client_sr = message.get("sample_rate", self.sample_rate)
        try:
            client_sr = int(client_sr)
        except (TypeError, ValueError) as exc:
            raise StreamInputError("sample_rate must be an integer") from exc
        if client_sr < 4000 or client_sr > 96000:
            raise StreamInputError("sample_rate is out of range")
        if client_sr != self.sample_rate:
            g = math.gcd(client_sr, self.sample_rate)
            pcm = resample_poly(pcm, self.sample_rate // g, client_sr // g).astype(np.float32)
        if len(pcm) < int(0.1 * self.sample_rate):
            raise StreamInputError("Audio window is too short")
        if len(pcm) > int(6.0 * self.sample_rate):
            raise StreamInputError("Audio window exceeds 6 seconds")
        samples = normalize_waveform(pcm)

        timestamp_ms = _safe_timestamp_ms(message.get("timestamp_ms"), fallback_timestamp_ms)
        window_seconds = round(len(samples) / self.sample_rate, 3)
        result = self.detector.score_window(samples, self.sample_rate)
        self.windows_processed += 1
        if result.get("classification") == "INCONCLUSIVE" and result.get("score") is None:
            self.invalid_windows += 1
        classification = classify_provisional(
            result.get("score"),
            float(self.detector.threshold_low),
            float(self.detector.threshold_high),
            self.margin,
        )
        if classification == "SUSPICIOUS":
            alert_state = "PROVISIONAL_SUSPICIOUS"
        elif classification == "GENUINE":
            alert_state = "PROVISIONAL_GENUINE"
        else:
            alert_state = "INCONCLUSIVE"
        latency = round((time.perf_counter() - started) * 1000.0, 2)
        start_ms = max(0, timestamp_ms - int(window_seconds * 1000))
        return {
            "type": "audio_result",
            "timestamp_ms": timestamp_ms,
            "window_start_ms": start_ms,
            "window_seconds": window_seconds,
            "classification": classification,
            "score": result.get("score"),
            "score_interpretation": "Single-window model output. Provisional; short windows are not conclusive evidence.",
            "score_is_calibrated_probability": bool(result.get("score_is_calibrated_probability", False)),
            "threshold_low": result.get("threshold_low"),
            "threshold_high": result.get("threshold_high"),
            "provisional": True,
            "provisional_margin": self.margin,
            "alert_state": alert_state,
            "sufficient_evidence": result.get("score") is not None,
            "reason": result.get("reason", ""),
            "model_version": result.get("model_version"),
            "architecture": result.get("architecture"),
            "model_status": result.get("model_status"),
            "latency_ms": latency,
            "inference_ms": result.get("processing_ms"),
            "backpressure_dropped": int(dropped),
            "window_index": self.windows_processed - 1,
            "note": (
                "Real-time window result. No audio is stored. Treat alerts as provisional. "
                f"A score within {self.margin:.2f} of the threshold stays INCONCLUSIVE."
            ),
        }


def _safe_timestamp_ms(value, fallback: int) -> int:
    try:
        ts = int(value)
    except (TypeError, ValueError):
        ts = int(fallback)
    return max(0, min(ts, 86_400_000))
