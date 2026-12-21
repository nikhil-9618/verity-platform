"""Torch-free audio inference through ONNX Runtime.

The exported graph is the same cnn_logmel checkpoint as the PyTorch path. The
Log-Mel features come from NumPy (``ml.audio.features.mel_numpy``), so this
module never imports torch and fits a small web instance.
"""
from __future__ import annotations

import os

import numpy as np

from ml.audio.features.features import N_MELS, SAMPLE_RATE
from ml.audio.features.mel_numpy import log_mel_spectrogram_numpy, mfcc_summary_numpy
from ml.audio.inference import AudioDetector
from ml.runtime.onnx_runtime import load_onnx_session, onnx_model_path
from ml.shared.inference.common import ModelNotAvailable
from ml.shared.inference.common import load_metadata
from ml.shared.model_registry.registry import model_paths


class OnnxAudioDetector(AudioDetector):
    """Audio detector that runs the exported ONNX graph (no PyTorch)."""

    runtime = "onnx"

    def __init__(self, architecture: str | None = None, artifact_root: str | None = None):
        self.architecture = architecture or os.getenv("AUDIO_MODEL_ARCH", "cnn_logmel")
        if self.architecture != "cnn_logmel":
            raise ModelNotAvailable(
                f"Audio architecture '{self.architecture}' has no ONNX graph. Only cnn_logmel is exported."
            )
        self.artifact_root = artifact_root
        self.weights_path, self.metadata_path = model_paths("audio", self.architecture, artifact_root)
        self.metadata = load_metadata(self.metadata_path)
        self._init_from_metadata()
        self.onnx_path = onnx_model_path("audio", self.architecture, artifact_root)
        self.model = load_onnx_session(self.onnx_path)
        self._input_name = self.model.get_inputs()[0].name

    def _log_mel(self, samples: np.ndarray) -> np.ndarray:
        return log_mel_spectrogram_numpy(samples, SAMPLE_RATE, N_MELS)

    def _mfcc_summary(self, samples: np.ndarray) -> dict:
        return mfcc_summary_numpy(samples, SAMPLE_RATE)

    def _predict_logits(self, chunks: list[np.ndarray], batch_size: int = 16) -> np.ndarray:
        if not chunks:
            return np.array([], dtype=float)
        outputs: list[np.ndarray] = []
        with self._lock:
            for chunk in chunks:
                x = self._log_mel(chunk)[None, None, :, :].astype(np.float32)
                out = self.model.run(None, {self._input_name: x})[0]
                outputs.append(np.asarray(out, dtype=float)[:, 1])
        return np.concatenate(outputs).astype(float)
