"""Audio features used by the baseline and for forensic visualization.

Feature notes (do not overclaim):
- MFCCs summarize short-term spectral characteristics of speech.
- A Log-Mel spectrogram shows audio frequency energy over time.
- Synthetic speech can show unusual acoustic patterns, but there is no single
  feature that proves manipulation. These features are possible signals only.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from ml.shared.inference.common import finite_round

SAMPLE_RATE = 16_000
WIN_SECONDS = 2.0
HOP_SECONDS = 1.0
N_MELS = 64
N_FFT = 512
HOP_LENGTH = 160
WIN_LENGTH = 400


@lru_cache(maxsize=8)
def _mel_transform(sample_rate: int, n_mels: int):
    # Imported lazily: PyTorch costs about 530 MiB of memory, and the torch-free
    # ONNX runtime path must not load it.
    import torchaudio

    return torchaudio.transforms.MelSpectrogram(
        sample_rate=sample_rate,
        n_fft=N_FFT,
        win_length=WIN_LENGTH,
        hop_length=HOP_LENGTH,
        n_mels=n_mels,
        f_min=20.0,
        f_max=min(7_600.0, sample_rate / 2.0),
        power=2.0,
        center=True,
        pad_mode="reflect",
    )


@lru_cache(maxsize=8)
def _db_transform(top_db: int = 80):
    import torchaudio

    return torchaudio.transforms.AmplitudeToDB(stype="power", top_db=top_db)


def log_mel_spectrogram(samples: np.ndarray, sample_rate: int = SAMPLE_RATE, n_mels: int = N_MELS) -> np.ndarray:
    """Return a dB-scaled Log-Mel spectrogram with shape (n_mels, time)."""
    x = np.asarray(samples, dtype=np.float32)
    if x.ndim != 1:
        raise ValueError("log_mel_spectrogram expects a mono 1-D waveform")
    if x.size == 0:
        raise ValueError("log_mel_spectrogram expects a non-empty waveform")
    import torch

    with torch.no_grad():
        tensor = torch.from_numpy(np.ascontiguousarray(x))[None, :]
        mel = _mel_transform(sample_rate, n_mels)(tensor)
        db = _db_transform()(mel)
    return db[0].numpy().astype(np.float32)


def mfcc_features(
    samples: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    n_mfcc: int = 13,
) -> np.ndarray:
    """Return MFCCs with shape (n_mfcc, time) using Librosa."""
    import librosa

    x = np.asarray(samples, dtype=np.float32)
    if x.size < N_FFT:
        x = np.pad(x, (0, N_FFT - x.size))
    return librosa.feature.mfcc(
        y=x,
        sr=sample_rate,
        n_mfcc=n_mfcc,
        n_fft=WIN_LENGTH,
        hop_length=HOP_LENGTH,
        n_mels=N_MELS,
    ).astype(np.float32)


def mfcc_summary(samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> dict:
    coeffs = mfcc_features(samples, sample_rate)
    mean = coeffs.mean(axis=1)
    std = coeffs.std(axis=1)
    return {
        "n_mfcc": int(coeffs.shape[0]),
        "mean": [finite_round(v) for v in mean],
        "std": [finite_round(v) for v in std],
        "note": "Short-term spectral summary. Not a manipulation probability.",
    }


def window_bounds(
    total_samples: int,
    sample_rate: int = SAMPLE_RATE,
    *,
    win_seconds: float = WIN_SECONDS,
    hop_seconds: float = HOP_SECONDS,
    win_samples: int | None = None,
    hop_samples: int | None = None,
) -> list[tuple[int, int]]:
    """Return overlapping window bounds. Short recordings get one padded window."""
    win = int(win_samples) if win_samples else int(win_seconds * sample_rate)
    hop = int(hop_samples) if hop_samples else int(hop_seconds * sample_rate)
    if total_samples <= win:
        return [(0, total_samples)]
    starts = list(range(0, total_samples - win + 1, hop))
    last_end = starts[-1] + win
    if last_end < total_samples and starts[-1] != total_samples - win:
        starts.append(total_samples - win)
    return [(s, s + win) for s in starts]


def segment_for_model(
    samples: np.ndarray,
    start: int,
    end: int,
    sample_rate: int = SAMPLE_RATE,
    *,
    win_seconds: float = WIN_SECONDS,
    target_samples: int | None = None,
    tile_pad: bool = False,
) -> np.ndarray:
    """Crop and pad/truncate a window to the fixed model input length."""
    win = int(target_samples) if target_samples else int(win_seconds * sample_rate)
    chunk = np.asarray(samples[start:end], dtype=np.float32)
    if len(chunk) < win:
        if tile_pad and len(chunk) > 0:
            reps = win // len(chunk) + 1
            chunk = np.tile(chunk, reps)[:win]
        else:
            chunk = np.pad(chunk, (0, win - len(chunk)))
    return chunk[:win].astype(np.float32)


def waveform_payload(samples: np.ndarray, sample_rate: int = SAMPLE_RATE, buckets: int = 480) -> dict:
    """Min/max envelope for a browser waveform without sending every sample."""
    x = np.asarray(samples, dtype=np.float32)
    if x.size == 0:
        return {"duration": 0.0, "buckets": [], "sample_rate": sample_rate}
    n = min(buckets, max(1, x.size))
    edges = np.linspace(0, x.size, n + 1, dtype=int)
    points = []
    for i in range(n):
        a, b = int(edges[i]), int(edges[i + 1])
        if b <= a:
            continue
        seg = x[a:b]
        points.append(
            {
                "t": round(((a + b) / 2.0) / sample_rate, 4),
                "min": finite_round(float(seg.min()), 4),
                "max": finite_round(float(seg.max()), 4),
            }
        )
    return {"duration": round(x.size / sample_rate, 4), "sample_rate": sample_rate, "buckets": points}


def spectrogram_payload(mel_db: np.ndarray, duration: float, max_time_bins: int = 240) -> dict:
    """Downsample a Log-Mel spectrogram for visualization; keep dB scale metadata."""
    arr = np.asarray(mel_db, dtype=np.float32)
    n_mels, n_frames = arr.shape
    if n_frames > max_time_bins:
        edges = np.linspace(0, n_frames, max_time_bins + 1, dtype=int)
        arr = np.stack([arr[:, int(edges[i]) : max(int(edges[i + 1]), int(edges[i]) + 1)].mean(axis=1) for i in range(max_time_bins)], axis=1)
    db_min, db_max = float(np.min(arr)), float(np.max(arr))
    span = max(db_max - db_min, 1e-6)
    normalized = np.clip((arr - db_min) / span, 0.0, 1.0)
    return {
        "mel_bins": int(normalized.shape[0]),
        "time_bins": int(normalized.shape[1]),
        "duration_seconds": round(float(duration), 4),
        "db_min": round(db_min, 3),
        "db_max": round(db_max, 3),
        "values": [[round(float(v), 4) for v in row] for row in normalized],
        "scale": "minmax_per_recording",
        "note": "Log-Mel energy, min-max normalized per recording for display.",
    }


def peak_limit_for_display(samples: np.ndarray, sample_rate: int) -> list[dict]:
    payload = waveform_payload(samples, sample_rate=16000, buckets=360)
    return payload["buckets"]
