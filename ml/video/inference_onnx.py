"""Torch-free video inference through ONNX Runtime.

Frame crops are prepared with NumPy and OpenCV exactly as in the PyTorch path.
The exported graph is the same checkpoint, so thresholds, calibration and the
face pipeline are unchanged. This module never imports torch.
"""
from __future__ import annotations

import os

import numpy as np

from ml.runtime.onnx_runtime import load_onnx_session, onnx_model_path
from ml.shared.inference.common import ModelNotAvailable, load_metadata
from ml.shared.model_registry.registry import model_paths
from ml.video.face_detection.detector import FaceDetector
from ml.video.inference import VideoDetector


class OnnxVideoDetector(VideoDetector):
    """Video detector that runs the exported ONNX graph (no PyTorch)."""

    runtime = "onnx"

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
        self._init_from_metadata()
        self.face_detector = FaceDetector()
        self.onnx_path = onnx_model_path("video", self.architecture, artifact_root)
        self.model = load_onnx_session(self.onnx_path)
        self._input_name = self.model.get_inputs()[0].name

    def _predict_crops(self, crops: list[np.ndarray], batch_size: int = 8) -> tuple[np.ndarray, np.ndarray]:
        if not crops:
            return np.array([], dtype=float), np.array([], dtype=float)
        logits_out: list[np.ndarray] = []
        with self._lock:
            for crop in crops:
                x = self._prepare_batch([crop])
                out = self.model.run(None, {self._input_name: x})[0]
                logits_out.append(np.asarray(out, dtype=float)[:, 1])
        logits = np.concatenate(logits_out).astype(float)
        z = np.clip(logits / max(self.temperature, 1e-3), -30.0, 30.0)
        scores = 1.0 / (1.0 + np.exp(-z))
        return logits, scores
