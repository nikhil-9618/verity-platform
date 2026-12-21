"""Safe audio decoding for the independent audio pipeline.

WAV, FLAC and MP3 are decoded through libsndfile when possible. Other formats
(M4A/AAC) use an FFmpeg subprocess when FFmpeg is installed. The subprocess is
called with an argument list (no shell) and a hard timeout.
"""
from __future__ import annotations

import io
import math
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

TARGET_SAMPLE_RATE = 16_000


class AudioDecodeError(ValueError):
    """The file could not be decoded safely."""


@dataclass
class DecodedAudio:
    samples: np.ndarray
    sample_rate: int
    duration_seconds: float
    original_sample_rate: int
    original_channels: int
    decoder: str


def _to_mono(data: np.ndarray) -> np.ndarray:
    data = np.asarray(data, dtype=np.float32)
    if data.ndim == 2:
        data = data.mean(axis=1)
    return np.ascontiguousarray(data, dtype=np.float32)


def _resample(samples: np.ndarray, source_sr: int, target_sr: int) -> np.ndarray:
    if source_sr == target_sr:
        return samples
    # Imported here so a 16 kHz file does not load SciPy on a small host.
    from scipy.signal import resample_poly

    g = math.gcd(int(source_sr), int(target_sr))
    up, down = target_sr // g, source_sr // g
    out = resample_poly(samples, up, down).astype(np.float32)
    return np.ascontiguousarray(out)


def _ffmpeg_exe() -> str | None:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")


def _decode_with_ffmpeg(path: Path, target_sr: int, max_duration: float, timeout: float) -> np.ndarray:
    exe = _ffmpeg_exe()
    if not exe:
        raise AudioDecodeError("Decoder for this audio format is not installed (FFmpeg missing)")
    cmd = [
        exe,
        "-nostdin",
        "-v",
        "error",
        "-i",
        str(path),
        "-t",
        f"{max_duration + 0.25:.2f}",
        "-ac",
        "1",
        "-ar",
        str(target_sr),
        "-f",
        "f32le",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise AudioDecodeError("Audio decoding timed out") from exc
    except OSError as exc:
        raise AudioDecodeError(f"Audio decoder could not start: {exc}") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", errors="ignore").strip()[:300]
        raise AudioDecodeError(f"Audio decoding failed: {detail or 'unsupported or corrupt stream'}")
    if len(proc.stdout) > int((max_duration + 0.3) * target_sr * 4) + 16:
        raise AudioDecodeError("Audio exceeds the configured duration limit")
    samples = np.frombuffer(proc.stdout, dtype="<f4").astype(np.float32).copy()
    if samples.size == 0:
        raise AudioDecodeError("Audio stream contains no samples")
    return samples


def decode_audio(
    path: str | Path,
    target_sr: int = TARGET_SAMPLE_RATE,
    max_duration_seconds: float = 300.0,
    ffmpeg_timeout_seconds: float = 30.0,
) -> DecodedAudio:
    """Decode audio to mono float32 at target_sr. Enforces a duration limit."""
    path = Path(path)
    if not path.is_file():
        raise AudioDecodeError("Audio file does not exist")
    if target_sr <= 0 or max_duration_seconds <= 0:
        raise AudioDecodeError("Invalid decoder limits")

    original_sr = target_sr
    original_channels = 1
    decoder = "soundfile"
    try:
        with sf.SoundFile(str(path)) as handle:
            original_sr = int(handle.samplerate)
            original_channels = int(handle.channels)
            if original_sr <= 0 or original_channels <= 0:
                raise AudioDecodeError("Invalid audio metadata")
            if handle.frames and handle.frames / original_sr > max_duration_seconds + 0.01:
                raise AudioDecodeError("Audio exceeds the configured duration limit")
            data = handle.read(dtype="float32", always_2d=True)
        samples = _to_mono(data)
    except AudioDecodeError:
        raise
    except Exception as sf_error:
        # MP3/M4A or a libsndfile limitation: fall back to FFmpeg.
        try:
            samples = _decode_with_ffmpeg(path, target_sr, max_duration_seconds, ffmpeg_timeout_seconds)
            decoder = "ffmpeg"
        except AudioDecodeError as ffmpeg_error:
            raise AudioDecodeError(f"Unsupported or corrupt audio: {ffmpeg_error}") from sf_error

    if samples.size == 0:
        raise AudioDecodeError("Audio stream contains no samples")
    if not np.all(np.isfinite(samples)):
        raise AudioDecodeError("Audio contains invalid sample values")

    if decoder == "soundfile":
        if original_sr != target_sr:
            samples = _resample(samples, original_sr, target_sr)
    else:
        if len(samples) / max(target_sr, 1) > max_duration_seconds + 0.05:
            raise AudioDecodeError("Audio exceeds the configured duration limit")

    duration = len(samples) / float(target_sr)
    if duration <= 0:
        raise AudioDecodeError("Audio has zero duration")
    return DecodedAudio(
        samples=samples,
        sample_rate=target_sr,
        duration_seconds=round(duration, 4),
        original_sample_rate=original_sr,
        original_channels=original_channels,
        decoder=decoder,
    )


def normalize_waveform(samples: np.ndarray) -> np.ndarray:
    """Remove DC offset and peak-normalize while preserving silence."""
    x = np.asarray(samples, dtype=np.float32)
    if x.size == 0:
        return x
    x = x - float(np.mean(x))
    peak = float(np.max(np.abs(x)))
    if peak > 1e-6:
        x = x / peak * 0.95
    return x.astype(np.float32)


def wav_bytes(samples: np.ndarray, sample_rate: int = TARGET_SAMPLE_RATE) -> bytes:
    buffer = io.BytesIO()
    sf.write(buffer, np.asarray(samples, dtype=np.float32), sample_rate, format="WAV", subtype="PCM_16")
    return buffer.getvalue()


def decode_wav_bytes(payload: bytes, target_sr: int = TARGET_SAMPLE_RATE, max_seconds: float = 6.0) -> np.ndarray:
    """Decode a short in-memory real-time WAV window."""
    if not payload or len(payload) > 4_000_000:
        raise AudioDecodeError("Real-time audio window is empty or too large")
    try:
        data, sr = sf.read(io.BytesIO(payload), dtype="float32", always_2d=True)
    except Exception as exc:
        raise AudioDecodeError("Real-time audio window is not valid WAV data") from exc
    samples = _to_mono(data)
    if sr != target_sr:
        samples = _resample(samples, sr, target_sr)
    duration = len(samples) / float(target_sr)
    if duration > max_seconds + 0.25:
        raise AudioDecodeError("Real-time audio window exceeds the allowed duration")
    if len(samples) < int(0.25 * target_sr):
        raise AudioDecodeError("Real-time audio window is too short")
    return samples
