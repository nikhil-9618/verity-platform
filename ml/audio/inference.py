"""Independent audio deepfake detector inference.

This module never reads video results and never computes a combined score.
Scores are model outputs mapped through thresholds calibrated on validation
data. The shipped development checkpoint is clearly labelled as such.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch

from ml.audio.features.features import (
    N_MELS,
    SAMPLE_RATE,
    log_mel_spectrogram,
    mfcc_summary,
    segment_for_model,
    spectrogram_payload,
    waveform_payload,
    window_bounds,
)
from ml.audio.models.aasist import Model as AASISTNet
from ml.audio.models.cnn_logmel import AudioCNN
from ml.audio.models.rawnet2 import RawNet2
from ml.audio.preprocessing.audio_io import AudioDecodeError, decode_audio, normalize_waveform
from ml.shared.inference.common import (
    AUDIO_LIMITATIONS,
    ModelNotAvailable,
    classify_score,
    elapsed_ms,
    finite_round,
    load_metadata,
)
from ml.shared.model_registry.registry import model_paths

MIN_AUDIO_SECONDS = 0.8
SILENCE_RMS = 1e-4

AASIST_CONFIG = {
    "architecture": "AASIST",
    "nb_samp": 64600,
    "first_conv": 128,
    "filts": [70, [1, 32], [32, 32], [32, 64], [64, 64]],
    "gat_dims": [64, 32],
    "pool_ratios": [0.5, 0.7, 0.5, 0.5],
    "temperatures": [2.0, 2.0, 100.0, 100.0],
}


class AudioDetector:
    def __init__(self, architecture: str | None = None, artifact_root: str | None = None):
        self.architecture = architecture or os.getenv("AUDIO_MODEL_ARCH", "cnn_logmel")
        if self.architecture not in ("aasist", "cnn_logmel", "rawnet2"):
            raise ModelNotAvailable(f"Unsupported audio architecture: {self.architecture}")
        self.artifact_root = artifact_root
        self.weights_path, self.metadata_path = model_paths("audio", self.architecture, artifact_root)
        self.metadata = load_metadata(self.metadata_path)
        if not self.weights_path.exists():
            raise ModelNotAvailable(f"Audio model weights not found for {self.architecture}")
        self.threshold_low = float(self.metadata["threshold_low"])
        self.threshold_high = float(self.metadata["threshold_high"])
        self.temperature = float(self.metadata.get("temperature", 1.0))
        self.model_version = str(self.metadata.get("model_version", "unknown"))
        self.model_status = str(self.metadata.get("status", "UNKNOWN"))
        self._lock = threading.Lock()
        input_cfg = self.metadata.get("input", {})
        self.target_samples = int(input_cfg.get("samples", 32_000))
        self.window_samples = int(input_cfg.get("window_samples", self.target_samples))
        self.hop_samples = int(input_cfg.get("hop_samples", max(1, self.window_samples // 2)))
        self.tile_pad = bool(input_cfg.get("tile_pad", False))
        self.model = self._build_model()
        try:
            state = torch.load(str(self.weights_path), map_location="cpu", weights_only=True)
            self.model.load_state_dict(state)
        except Exception as exc:
            raise ModelNotAvailable(f"Audio model checkpoint could not be loaded: {exc}") from exc
        self.model.eval()

    def _build_model(self) -> torch.nn.Module:
        if self.architecture == "aasist":
            return AASISTNet(AASIST_CONFIG)
        if self.architecture == "cnn_logmel":
            channels = tuple(self.metadata.get("input", {}).get("channels", [16, 32, 64, 128]))
            return AudioCNN(n_mels=N_MELS, channels=channels)
        if self.architecture == "rawnet2":
            return RawNet2(num_classes=2, sample_rate=SAMPLE_RATE)
        raise ModelNotAvailable(f"Unsupported audio architecture: {self.architecture}")

    def _pad_chunk(self, chunk: np.ndarray) -> np.ndarray:
        target = self.target_samples
        chunk = np.asarray(chunk, dtype=np.float32)
        if len(chunk) < target:
            if self.tile_pad and len(chunk) > 0:
                reps = target // len(chunk) + 1
                chunk = np.tile(chunk, reps)
            else:
                chunk = np.pad(chunk, (0, target - len(chunk)))
        return chunk[:target].astype(np.float32)

    def _model_inputs(self, chunks: list[np.ndarray]) -> torch.Tensor:
        if self.architecture == "cnn_logmel":
            specs = [log_mel_spectrogram(c, SAMPLE_RATE, N_MELS) for c in chunks]
            return torch.from_numpy(np.stack(specs)[:, None, :, :]).float()
        batch = [self._pad_chunk(c) for c in chunks]
        stacked = torch.from_numpy(np.stack(batch)).float()
        # AASIST takes (B, T) and adds the channel dimension internally.
        if self.architecture == "aasist":
            return stacked
        return stacked[:, None, :]

    def _predict_logits(self, chunks: list[np.ndarray], batch_size: int = 16) -> np.ndarray:
        """Return logits for the 'manipulated' class."""
        if not chunks:
            return np.array([], dtype=float)
        outputs: list[np.ndarray] = []
        with self._lock, torch.no_grad():
            for i in range(0, len(chunks), batch_size):
                batch = self._model_inputs(chunks[i : i + batch_size])
                out = self.model(batch)
                if self.architecture == "aasist":
                    # Upstream index 1 is the bona fide logit; negate for 'manipulated'.
                    fake_logits = -out[1][:, 1]
                else:
                    fake_logits = out[:, 1]
                outputs.append(fake_logits.cpu().numpy())
        return np.concatenate(outputs).astype(float)

    def _score_from_logits(self, logits: np.ndarray) -> np.ndarray:
        z = np.clip(logits / max(self.temperature, 1e-3), -30.0, 30.0)
        return 1.0 / (1.0 + np.exp(-z))

    def info(self) -> dict:
        return {
            "architecture": self.architecture,
            "model_version": self.model_version,
            "model_status": self.model_status,
            "dataset": self.metadata.get("dataset"),
            "dataset_kind": self.metadata.get("dataset_kind"),
            "threshold_low": self.threshold_low,
            "threshold_high": self.threshold_high,
            "temperature": self.temperature,
            "score_is_calibrated_probability": bool(self.metadata.get("score_is_calibrated_probability", False)),
        }

    def score_window(self, samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> dict[str, Any]:
        """Score one already-decoded window (used by real-time analysis).

        No data is stored. Windows shorter than MIN_AUDIO_SECONDS or silent
        windows return INCONCLUSIVE.
        """
        start = time.perf_counter()
        x = normalize_waveform(np.asarray(samples, dtype=np.float32))
        duration = len(x) / float(sample_rate)
        if duration < MIN_AUDIO_SECONDS:
            return {
                "classification": "INCONCLUSIVE",
                "score": None,
                "reason": "Audio window is too short for a model result.",
                "provisional": True,
                "processing_ms": elapsed_ms(start),
                **self.info(),
            }
        rms = float(np.sqrt(np.mean(np.square(x)))) if len(x) else 0.0
        if rms < SILENCE_RMS:
            return {
                "classification": "INCONCLUSIVE",
                "score": None,
                "reason": "Audio window has insufficient signal.",
                "provisional": True,
                "processing_ms": elapsed_ms(start),
                **self.info(),
            }
        chunk = self._pad_chunk(x)
        logits = self._predict_logits([chunk])
        score = float(self._score_from_logits(logits)[0])
        classification = classify_score(score, self.threshold_low, self.threshold_high)
        return {
            "classification": classification,
            "score": round(score, 4),
            "logit": round(float(logits[0]), 4),
            "reason": "Single-window model output. Provisional until enough evidence is available.",
            "provisional": True,
            "processing_ms": elapsed_ms(start),
            **self.info(),
        }

    def analyze_file(
        self,
        path: str,
        max_duration_seconds: float = 300.0,
        artifact_dir: str | None = None,
    ) -> dict[str, Any]:
        """Decode and analyze a complete audio file. Raises AudioDecodeError on bad input."""
        started = time.perf_counter()
        decoded = decode_audio(path, target_sr=SAMPLE_RATE, max_duration_seconds=max_duration_seconds)
        samples = normalize_waveform(decoded.samples)
        duration = float(decoded.duration_seconds)
        rms = float(np.sqrt(np.mean(np.square(samples)))) if len(samples) else 0.0

        mel_db = log_mel_spectrogram(samples, SAMPLE_RATE, N_MELS)
        waveform = waveform_payload(samples, SAMPLE_RATE)
        spectrogram = spectrogram_payload(mel_db, duration)
        mfcc = mfcc_summary(samples, SAMPLE_RATE)

        flags: list[str] = []
        segments: list[dict[str, Any]] = []
        evidence: list[dict[str, Any]] = []
        score: float | None = None
        classification = "INCONCLUSIVE"

        if duration < MIN_AUDIO_SECONDS:
            flags.append("SHORT_AUDIO_INCONCLUSIVE")
            reason = "Recording is shorter than the minimum duration for a model result."
        elif rms < SILENCE_RMS:
            flags.append("INSUFFICIENT_SIGNAL")
            reason = "Recording is silent or has too little signal."
        else:
            bounds = window_bounds(
                len(samples),
                SAMPLE_RATE,
                win_samples=self.window_samples,
                hop_samples=self.hop_samples,
            )
            chunks = [
                segment_for_model(
                    samples,
                    a,
                    b,
                    SAMPLE_RATE,
                    target_samples=self.target_samples,
                    tile_pad=self.tile_pad,
                )
                for a, b in bounds
            ]
            logits = self._predict_logits(chunks)
            scores = self._score_from_logits(logits)
            score = float(np.mean(scores))
            classification = classify_score(score, self.threshold_low, self.threshold_high)
            for idx, ((a, b), seg_score, seg_logit) in enumerate(zip(bounds, scores, logits)):
                seg_score = float(seg_score)
                seg_class = classify_score(seg_score, self.threshold_low, self.threshold_high)
                start_s = round(a / SAMPLE_RATE, 3)
                end_s = round(b / SAMPLE_RATE, 3)
                seg = {
                    "index": idx,
                    "start_seconds": start_s,
                    "end_seconds": end_s,
                    "score": round(seg_score, 4),
                    "logit": finite_round(seg_logit),
                    "classification": seg_class,
                }
                segments.append(seg)
                if seg_score >= self.threshold_high:
                    evidence.append(
                        {
                            "type": "AUDIO_SEGMENT",
                            "label": "SUSPICIOUS",
                            "start_seconds": start_s,
                            "end_seconds": end_s,
                            "score": round(seg_score, 4),
                            "description": (
                                f"Audio window {idx} scored above the validation-calibrated "
                                f"suspicious threshold ({self.threshold_high:.3f})."
                            ),
                            "metadata": {"window_index": idx, "model_version": self.model_version},
                        }
                    )
            reason = "Mean score of overlapping 2-second windows, classified with validation-calibrated thresholds."

        suspicious_timestamps = [
            {"start_seconds": e["start_seconds"], "end_seconds": e["end_seconds"], "score": e["score"]}
            for e in evidence
            if e["type"] == "AUDIO_SEGMENT"
        ]

        artifacts: list[dict[str, str]] = []
        if artifact_dir:
            art = _render_audio_evidence(
                Path(artifact_dir),
                samples,
                SAMPLE_RATE,
                mel_db,
                suspicious_timestamps,
                duration,
            )
            if art:
                artifacts.append({"kind": "AUDIO_SPECTROGRAM", "relative_path": art})

        return {
            "media_type": "audio",
            "classification": classification,
            "score": round(score, 4) if score is not None else None,
            "reason": reason,
            "score_interpretation": (
                "Model score for the 'manipulated' class after validation temperature scaling. "
                "It is a decision score, not proof and not a forensic certainty."
            ),
            "score_is_calibrated_probability": bool(self.metadata.get("score_is_calibrated_probability", False)),
            "threshold_low": self.threshold_low,
            "threshold_high": self.threshold_high,
            "window_seconds": round(self.window_samples / SAMPLE_RATE, 4),
            "hop_seconds": round(self.hop_samples / SAMPLE_RATE, 4),
            "aggregation": (
                f"mean of overlapping {self.window_samples / SAMPLE_RATE:.2f}-second windows "
                f"({self.hop_samples / SAMPLE_RATE:.2f}-second hop)"
            ),
            "model_version": self.model_version,
            "architecture": self.architecture,
            "model_status": self.model_status,
            "dataset": self.metadata.get("dataset"),
            "dataset_kind": self.metadata.get("dataset_kind"),
            "duration_seconds": duration,
            "sample_rate": SAMPLE_RATE,
            "original_sample_rate": decoded.original_sample_rate,
            "original_channels": decoded.original_channels,
            "decoder": decoded.decoder,
            "processing_ms": elapsed_ms(started),
            "segments": segments,
            "suspicious_timestamps": suspicious_timestamps,
            "evidence": evidence,
            "artifacts": artifacts,
            "features": {
                "log_mel": {"n_mels": int(mel_db.shape[0]), "frames": int(mel_db.shape[1]), "note": "Log-Mel spectrogram: frequency energy over time."},
                "mfcc": mfcc,
            },
            "waveform": waveform,
            "spectrogram": spectrogram,
            "flags": flags,
            "limitations": list(self.metadata.get("limitations") or AUDIO_LIMITATIONS),
        }


def _render_audio_evidence(
    artifact_dir: Path,
    samples: np.ndarray,
    sample_rate: int,
    mel_db: np.ndarray,
    suspicious: list[dict],
    duration: float,
) -> str | None:
    """Render a private spectrogram + suspicious-interval overlay as PNG."""
    try:
        artifact_dir.mkdir(parents=True, exist_ok=True)
        width, height = 1000, 360
        top, spec_h = 56, 260
        canvas = np.full((height, width, 3), 12, dtype=np.uint8)
        spec = mel_db[::-1, :]
        y_edges = np.linspace(0, spec.shape[0], spec_h + 1).astype(int)
        x_edges = np.linspace(0, spec.shape[1], width + 1).astype(int)
        small = np.zeros((spec_h, width), dtype=np.float32)
        for r in range(spec_h):
            y0, y1 = y_edges[r], max(y_edges[r + 1], y_edges[r] + 1)
            for c in range(width):
                x0, x1 = x_edges[c], max(x_edges[c + 1], x_edges[c] + 1)
                small[r, c] = spec[y0:y1, x0:x1].mean()
        lo, hi = float(small.min()), float(small.max())
        norm = np.clip((small - lo) / max(hi - lo, 1e-6), 0, 1)
        spec_img = cv2.applyColorMap((norm * 255).astype(np.uint8), cv2.COLORMAP_MAGMA)
        canvas[top : top + spec_h, :] = spec_img

        # Waveform strip below the spectrogram.
        wave_top, wave_h = top + spec_h + 12, 26
        mid = wave_top + wave_h // 2
        n = min(width, len(samples))
        if n > 1:
            idx = np.linspace(0, len(samples) - 1, n).astype(int)
            vals = np.clip(samples[idx], -1, 1)
            for c in range(n):
                h = int(abs(vals[c]) * (wave_h // 2))
                cv2.line(canvas, (c, mid - h), (c, mid + h), (80, 200, 190), 1)

        cv2.putText(
            canvas,
            f"AUDIO FORENSIC VIEW | Log-Mel spectrogram | duration {duration:.2f}s | {len(suspicious)} suspicious window(s)",
            (12, 22),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            (220, 230, 240),
            1,
            cv2.LINE_AA,
        )
        cv2.putText(canvas, "high frequency", (8, top + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (240, 240, 240), 1, cv2.LINE_AA)
        cv2.putText(canvas, "low frequency", (8, top + spec_h - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (240, 240, 240), 1, cv2.LINE_AA)
        for item in suspicious:
            x0 = int((item["start_seconds"] / max(duration, 1e-6)) * (width - 1))
            x1 = int((item["end_seconds"] / max(duration, 1e-6)) * (width - 1))
            cv2.rectangle(canvas, (x0, top), (max(x1, x0 + 1), top + spec_h - 1), (60, 60, 255), 2)
        cv2.putText(
            canvas,
            "MODEL OUTPUT - NOT PROOF OF MANIPULATION. Development calibration model; see limitations.",
            (12, height - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.38,
            (150, 190, 230),
            1,
            cv2.LINE_AA,
        )
        out = artifact_dir / "spectrogram.png"
        cv2.imwrite(str(out), canvas)
        return out.name
    except Exception:
        return None
