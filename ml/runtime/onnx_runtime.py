"""ONNX Runtime session helpers and runtime selection.

PyTorch needs about 530 MiB just to import, which does not fit a 512 MiB web
instance. ONNX Runtime runs the same exported checkpoints in a small footprint,
so analysis can run on a small host. When ONNX Runtime or an exported graph is
missing, the code falls back to the PyTorch path.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from ml.shared.inference.common import ModelNotAvailable
from ml.shared.model_registry.registry import artifact_root

logger = logging.getLogger("ml.runtime")

RUNTIMES = ("auto", "onnx", "torch")
AUDIO_ONNX_SUPPORTED = frozenset({"cnn_logmel"})
VIDEO_ONNX_SUPPORTED = frozenset({"xception", "efficientnet_b0"})


def onnx_installed() -> bool:
    try:
        import onnxruntime  # noqa: F401
    except Exception:
        return False
    return True


def onnx_model_path(media_type: str, architecture: str, root: str | None = None) -> Path:
    """Exported graph location: <artifacts>/onnx/<media>_<arch>.onnx."""
    return artifact_root(root) / "onnx" / f"{media_type}_{architecture}.onnx"


def resolve_inference_runtime(preferred: str | None = None) -> str:
    """Return 'onnx' or 'torch' for the requested preference."""
    preferred = (preferred or os.getenv("INFERENCE_RUNTIME", "auto")).strip().lower()
    if preferred not in RUNTIMES:
        raise ModelNotAvailable(f"INFERENCE_RUNTIME must be one of {', '.join(RUNTIMES)}")
    if preferred == "torch":
        return "torch"
    installed = onnx_installed()
    if preferred == "onnx":
        if not installed:
            raise ModelNotAvailable("ONNX Runtime is not installed, so the torch-free runtime cannot start")
        return "onnx"
    return "onnx" if installed else "torch"


def effective_audio_architecture(requested: str, runtime: str) -> str:
    """Pick an audio checkpoint the runtime can serve.

    Only cnn_logmel has an exported ONNX graph. AASIST stays on the PyTorch
    path and is never silently replaced there.
    """
    if runtime == "onnx" and requested not in AUDIO_ONNX_SUPPORTED:
        logger.warning(
            "Audio architecture %s has no ONNX graph; serving cnn_logmel through ONNX Runtime", requested
        )
        return "cnn_logmel"
    return requested


def effective_video_architecture(requested: str, runtime: str) -> str:
    if runtime == "onnx" and requested not in VIDEO_ONNX_SUPPORTED:
        logger.warning(
            "Video architecture %s has no ONNX graph; serving xception through ONNX Runtime", requested
        )
        return "xception"
    return requested


def load_onnx_session(path: Path, threads: int = 0):
    """Create a single-threaded CPU ONNX Runtime session (low memory footprint)."""
    path = Path(path)
    if not path.is_file():
        raise ModelNotAvailable(f"ONNX model graph not found: {path.name}")
    try:
        import onnxruntime as ort
    except Exception as exc:  # pragma: no cover - dependency guard
        raise ModelNotAvailable("ONNX Runtime is not installed") from exc
    options = ort.SessionOptions()
    options.intra_op_num_threads = int(threads) if threads else 1
    options.inter_op_num_threads = 1
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    options.enable_mem_pattern = True
    try:
        return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
    except Exception as exc:
        raise ModelNotAvailable(f"ONNX model graph could not be loaded: {exc}") from exc
