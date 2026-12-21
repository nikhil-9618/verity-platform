"""Log-Mel spectrogram in pure NumPy.

This is the torch-free copy of ``ml.audio.features.features.log_mel_spectrogram``.
It uses the same parameters: n_fft=512, win_length=400 (Hann, periodic, zero
padded to 512), hop_length=160, power=2, 64 HTK mels from 20 Hz to 7600 Hz at
16 kHz, centered reflect padding and a dB scale with top_db=80. The parity test
in ``tests/ml/test_onnx_runtime.py`` checks the two implementations against
each other.
"""
from __future__ import annotations

import numpy as np

N_MELS = 64
N_FFT = 512
WIN_LENGTH = 400
HOP_LENGTH = 160
F_MIN = 20.0
F_MAX = 7600.0
AMIN = 1e-10
TOP_DB = 80.0


def _hann_periodic(n: int) -> np.ndarray:
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n, dtype=np.float64) / n)


def _hz_to_mel(freq: np.ndarray) -> np.ndarray:
    return 2595.0 * np.log10(1.0 + freq / 700.0)


def _mel_to_hz(mel: np.ndarray) -> np.ndarray:
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def mel_filterbank(
    sample_rate: int = 16_000,
    n_mels: int = N_MELS,
    n_fft: int = N_FFT,
    f_min: float = F_MIN,
    f_max: float | None = F_MAX,
) -> np.ndarray:
    """Return the HTK triangular filterbank with shape (n_fft // 2 + 1, n_mels)."""
    f_max = min(float(f_max if f_max is not None else sample_rate / 2.0), sample_rate / 2.0)
    all_freqs = np.linspace(0.0, sample_rate / 2.0, 1 + n_fft // 2)
    m_pts = np.linspace(_hz_to_mel(np.array(f_min)), _hz_to_mel(np.array(f_max)), n_mels + 2)
    f_pts = _mel_to_hz(m_pts)
    bank = np.zeros((all_freqs.size, n_mels), dtype=np.float32)
    for i in range(n_mels):
        lower, center, upper = f_pts[i], f_pts[i + 1], f_pts[i + 2]
        down = (all_freqs - lower) / max(center - lower, 1e-12)
        up = (upper - all_freqs) / max(upper - center, 1e-12)
        bank[:, i] = np.clip(np.minimum(down, up), 0.0, None)
    return bank


def _stft_power(x: np.ndarray, n_fft: int, win_length: int, hop_length: int) -> np.ndarray:
    pad = n_fft // 2
    if x.size <= pad:
        signal = np.pad(x, (pad, pad), mode="constant")
    else:
        signal = np.pad(x, (pad, pad), mode="reflect")
    window_full = np.zeros(n_fft, dtype=np.float64)
    left = (n_fft - win_length) // 2
    window_full[left : left + win_length] = _hann_periodic(win_length)
    n_frames = 1 + (signal.size - n_fft) // hop_length
    if n_frames <= 0:
        n_frames = 1
    frames = np.lib.stride_tricks.as_strided(
        signal,
        shape=(n_frames, n_fft),
        strides=(signal.strides[0] * hop_length, signal.strides[0]),
        writeable=False,
    )
    spec = np.fft.rfft(frames * window_full, n=n_fft, axis=1)
    return np.abs(spec).astype(np.float32) ** 2


def _dct_ortho(features: np.ndarray, n_out: int) -> np.ndarray:
    """Orthonormal DCT-II along axis 0, computed with NumPy only."""
    n = features.shape[0]
    k = np.arange(n_out)[:, None]
    t = np.arange(n)[None, :]
    matrix = np.cos(np.pi * k * (2 * t + 1) / (2.0 * n)) * np.sqrt(2.0 / n)
    matrix[0, :] /= np.sqrt(2.0)
    return matrix @ features


def mfcc_summary_numpy(
    samples: np.ndarray,
    sample_rate: int = 16_000,
    n_mfcc: int = 13,
) -> dict:
    """Short-term spectral summary without librosa (keeps the small-host path light).

    This is the DCT of the same dB Log-Mel spectrogram used for the model. It is
    a descriptive display value, not a manipulation probability.
    """
    mel_db = log_mel_spectrogram_numpy(samples, sample_rate=16_000, n_mels=N_MELS)
    coeffs = _dct_ortho(mel_db, n_mfcc)
    from ml.shared.inference.common import finite_round

    return {
        "n_mfcc": int(coeffs.shape[0]),
        "mean": [finite_round(float(v)) for v in coeffs.mean(axis=1)],
        "std": [finite_round(float(v)) for v in coeffs.std(axis=1)],
        "note": "Short-term spectral summary (DCT of the Log-Mel spectrogram). Not a manipulation probability.",
    }


def log_mel_spectrogram_numpy(
    samples: np.ndarray,
    sample_rate: int = 16_000,
    n_mels: int = N_MELS,
) -> np.ndarray:
    """Return a dB-scaled Log-Mel spectrogram with shape (n_mels, time)."""
    x = np.asarray(samples, dtype=np.float32)
    if x.ndim != 1:
        raise ValueError("log_mel_spectrogram_numpy expects a mono 1-D waveform")
    if x.size == 0:
        raise ValueError("log_mel_spectrogram_numpy expects a non-empty waveform")
    power = _stft_power(x.astype(np.float64), N_FFT, WIN_LENGTH, HOP_LENGTH)
    mel = power @ mel_filterbank(sample_rate=sample_rate, n_mels=n_mels)
    db = 10.0 * np.log10(np.maximum(mel, AMIN))
    peak = float(db.max())
    db = np.maximum(db, peak - TOP_DB)
    return db.T.astype(np.float32)
