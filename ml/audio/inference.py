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

import numpy as np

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
from ml.audio.preprocessing.audio_io import decode_audio, normalize_waveform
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
    """PyTorch audio detector (needs the torch package)."""

    runtime = "torch"

    def __init__(self, architecture: str | None = None, artifact_root: str | None = None):
        self.architecture = architecture or os.getenv("AUDIO_MODEL_ARCH", "cnn_logmel")
        if self.architecture not in ("aasist", "cnn_logmel", "rawnet2"):
            raise ModelNotAvailable(f"Unsupported audio architecture: {self.architecture}")
        self.artifact_root = artifact_root
        self.weights_path, self.metadata_path = model_paths("audio", self.architecture, artifact_root)
        self.metadata = load_metadata(self.metadata_path)
        if not self.weights_path.exists():
            raise ModelNotAvailable(f"Audio model weights not found for {self.architecture}")
        self._init_from_metadata()
        self.model = self._build_model()
        try:
            torch = self._torch()
            state = torch.load(str(self.weights_path), map_location="cpu", weights_only=True)
            self.model.load_state_dict(state)
        except Exception as exc:
            raise ModelNotAvailable(f"Audio model checkpoint could not be loaded: {exc}") from exc
        self.model.eval()

    def _init_from_metadata(self) -> None:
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

    @staticmethod
    def _torch():
        import torch

        return torch

    def _no_grad(self):
        return self._torch().no_grad()

    def _log_mel(self, samples: np.ndarray) -> np.ndarray:
        return log_mel_spectrogram(samples, SAMPLE_RATE, N_MELS)

    def _mfcc_summary(self, samples: np.ndarray) -> dict:
        return mfcc_summary(samples, SAMPLE_RATE)

    def _build_model(self):
        if self.architecture == "aasist":
            from ml.audio.models.aasist import Model as AASISTNet

            return AASISTNet(AASIST_CONFIG)
        if self.architecture == "cnn_logmel":
            from ml.audio.models.cnn_logmel import AudioCNN

            channels = tuple(self.metadata.get("input", {}).get("channels", [16, 32, 64, 128]))
            return AudioCNN(n_mels=N_MELS, channels=channels)
        if self.architecture == "rawnet2":
            from ml.audio.models.rawnet2 import RawNet2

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

    def _model_inputs(self, chunks: list[np.ndarray]):
        torch = self._torch()
        if self.architecture == "cnn_logmel":
            specs = [self._log_mel(c) for c in chunks]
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
        with self._lock, self._no_grad():
            for i in range(0, len(chunks), batch_size):
                batch = self._model_inputs(chunks[i : i + batch_size])
                out = self.model(batch)
                if self.architecture == "aasist":
                    # Upstream index 1 is the bona fide logit; negate for 'manipulated'.
                    fake_logits = -out[1][:, 1]
                else:
                    fake_logits = out[:, 1]
                outputs.append(fake_logits.detach().cpu().numpy())
        return np.concatenate(outputs).astype(float)

    def _score_from_logits(self, logits: np.ndarray) -> np.ndarray:
        z = np.clip(logits / max(self.temperature, 1e-3), -30.0, 30.0)
        return 1.0 / (1.0 + np.exp(-z))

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

        mel_db = self._log_mel(samples)
        waveform = waveform_payload(samples, SAMPLE_RATE)
        spectrogram = spectrogram_payload(mel_db, duration)
        mfcc = self._mfcc_summary(samples)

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
            "runtime": self.runtime,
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
    """Render a private spectrogram + suspicious-interval overlay as PNG.

    Pillow is used instead of OpenCV so an audio-only job on a small host does
    not load the large OpenCV native library.
    """
    from PIL import Image, ImageDraw

    try:
        artifact_dir.mkdir(parents=True, exist_ok=True)
        width, height = 1000, 360
        top, spec_h = 56, 260
        image = Image.new("RGB", (width, height), (12, 12, 14))
        draw = ImageDraw.Draw(image)

        spec = np.asarray(mel_db[::-1, :], dtype=np.float32)
        x_old = np.linspace(0.0, 1.0, spec.shape[1])
        x_new = np.linspace(0.0, 1.0, width)
        rows = np.stack([np.interp(x_new, x_old, spec[r]) for r in range(spec.shape[0])])
        y_old = np.linspace(0.0, 1.0, spec.shape[0])
        y_new = np.linspace(0.0, 1.0, spec_h)
        small = np.stack([np.interp(y_new, y_old, rows[:, c]) for c in range(width)], axis=1)
        lo, hi = float(small.min()), float(small.max())
        norm = np.clip((small - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
        spec_img = Image.fromarray(_colorize(norm)).resize((width, spec_h), Image.BILINEAR)
        image.paste(spec_img, (0, top))

        # Waveform strip below the spectrogram.
        wave_top, wave_h = top + spec_h + 12, 26
        mid = wave_top + wave_h // 2
        n = min(width, len(samples))
        if n > 1:
            idx = np.linspace(0, len(samples) - 1, n).astype(int)
            vals = np.clip(samples[idx], -1, 1)
            for c in range(n):
                h = int(abs(float(vals[c])) * (wave_h // 2))
                draw.line([(c, mid - h), (c, mid + h)], fill=(80, 200, 190))

        draw.text(
            (12, 10),
            f"AUDIO FORENSIC VIEW | Log-Mel spectrogram | duration {duration:.2f}s | {len(suspicious)} suspicious window(s)",
            fill=(220, 230, 240),
        )
        draw.text((8, top + 4), "high frequency", fill=(240, 240, 240))
        draw.text((8, top + spec_h - 16), "low frequency", fill=(240, 240, 240))
        for item in suspicious:
            x0 = int((item["start_seconds"] / max(duration, 1e-6)) * (width - 1))
            x1 = int((item["end_seconds"] / max(duration, 1e-6)) * (width - 1))
            draw.rectangle([x0, top, max(x1, x0 + 1), top + spec_h - 1], outline=(250, 80, 80), width=2)
        draw.text(
            (12, height - 18),
            "MODEL OUTPUT - NOT PROOF OF MANIPULATION. Development calibration model; see limitations.",
            fill=(150, 190, 230),
        )
        out = artifact_dir / "spectrogram.png"
        image.save(out, "PNG")
        return out.name
    except Exception:
        return None


def _colorize(norm: np.ndarray) -> np.ndarray:
    """Map a 0..1 array to an RGB image with a magma-like gradient (NumPy only)."""
    stops = np.array(
        [
            [0.0, 0.0, 4.0],
            [40.0, 11.0, 84.0],
            [101.0, 21.0, 110.0],
            [159.0, 42.0, 99.0],
            [212.0, 72.0, 66.0],
            [245.0, 125.0, 21.0],
            [250.0, 193.0, 39.0],
            [252.0, 253.0, 191.0],
        ],
        dtype=np.float32,
    )
    idx = np.clip(norm, 0.0, 1.0) * (len(stops) - 1)
    low = np.floor(idx).astype(int)
    high = np.minimum(low + 1, len(stops) - 1)
    frac = (idx - low)[..., None]
    rgb = stops[low] * (1.0 - frac) + stops[high] * frac
    return rgb.astype(np.uint8)
