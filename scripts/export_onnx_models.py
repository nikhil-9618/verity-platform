#!/usr/bin/env python3
"""Export the audio and video checkpoints to ONNX for the torch-free runtime.

Usage:
  .venv/bin/python scripts/export_onnx_models.py

Writes ``ml/artifacts/onnx/audio_cnn_logmel.onnx`` and
``ml/artifacts/onnx/video_xception.onnx`` plus ``export_report.json``.

Each export is checked against the PyTorch model on deterministic inputs. The
script fails if a logit differs by more than the tolerance. The exporter needs
torch and onnx; the server only needs onnxruntime.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TOLERANCE = 1e-3


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def export_audio(out_dir: Path) -> dict:
    import torch

    from ml.audio.features.features import N_MELS, log_mel_spectrogram
    from ml.audio.models.cnn_logmel import AudioCNN
    from ml.shared.inference.common import load_metadata
    from ml.shared.model_registry.registry import model_paths

    weights, meta_path = model_paths("audio", "cnn_logmel")
    meta = load_metadata(meta_path)
    channels = tuple(meta.get("input", {}).get("channels", [16, 32, 64, 128]))
    dropout = float(meta.get("input", {}).get("dropout", 0.35))
    model = AudioCNN(n_mels=N_MELS, channels=channels, dropout=dropout)
    model.load_state_dict(torch.load(str(weights), map_location="cpu", weights_only=True))
    model.eval()

    dummy = torch.zeros(1, 1, N_MELS, 201, dtype=torch.float32)
    path = out_dir / "audio_cnn_logmel.onnx"
    torch.onnx.export(
        model,
        dummy,
        str(path),
        input_names=["log_mel"],
        output_names=["logits"],
        dynamic_axes={"log_mel": {0: "batch"}, "logits": {0: "batch"}},
        opset_version=17,
        do_constant_folding=True,
    )

    rng = np.random.default_rng(1234)
    samples = rng.normal(loc=-55.0, scale=12.0, size=(2, N_MELS, 201)).astype(np.float32)
    with torch.no_grad():
        expected = model(torch.from_numpy(samples)[:, None, :, :]).numpy()
    import onnxruntime as ort

    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    actual = session.run(None, {session.get_inputs()[0].name: samples[:, None, :, :]})[0]
    diff = float(np.max(np.abs(expected - actual)))

    # End-to-end parity on a real waveform feature path.
    from ml.audio.features.mel_numpy import log_mel_spectrogram_numpy
    from ml.audio.preprocessing.audio_io import decode_audio, normalize_waveform

    fixture = ROOT / "datasets" / "fixtures" / "audio" / "real_speech.wav"
    wave = normalize_waveform(decode_audio(fixture).samples)
    spec_torch = log_mel_spectrogram(wave, 16_000, N_MELS)
    spec_numpy = log_mel_spectrogram_numpy(wave, 16_000, N_MELS)
    mel_diff = float(np.max(np.abs(spec_torch - spec_numpy)))
    spec = spec_numpy[:, :201][None, None, :, :].astype(np.float32)
    with torch.no_grad():
        torch_out = model(torch.from_numpy(spec)).numpy()[0]
    onnx_out = session.run(None, {session.get_inputs()[0].name: spec})[0][0]
    waveform_diff = float(np.max(np.abs(torch_out - onnx_out)))

    if max(diff, waveform_diff) > TOLERANCE:
        raise SystemExit(f"Audio ONNX parity failed: synthetic {diff:.6g}, waveform {waveform_diff:.6g}")
    if mel_diff > 5e-2:
        raise SystemExit(f"NumPy Log-Mel does not match torchaudio: max abs diff {mel_diff:.6g} dB")

    return {
        "path": path.relative_to(ROOT).as_posix(),
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "parity_max_abs_logit_diff": round(diff, 9),
        "parity_waveform_max_abs_logit_diff": round(waveform_diff, 9),
        "parity_numpy_mel_max_abs_db_diff": round(mel_diff, 6),
        "tolerance": TOLERANCE,
    }


def export_video(out_dir: Path) -> dict:
    import torch

    from ml.shared.inference.common import load_metadata
    from ml.shared.model_registry.registry import model_paths
    from ml.video.models.xception import XceptionNet

    weights, meta_path = model_paths("video", "xception")
    meta = load_metadata(meta_path)
    image_size = int(meta.get("input", {}).get("image_size", 160))
    width_scale = float(meta.get("input", {}).get("width_scale", 0.25))
    model = XceptionNet(num_classes=2, width_scale=width_scale, dropout=0.2)
    state = torch.load(str(weights), map_location="cpu", weights_only=True)
    state = state.get("state_dict", state) if isinstance(state, dict) else state
    model.load_state_dict(state)
    model.eval()

    dummy = torch.zeros(1, 3, image_size, image_size, dtype=torch.float32)
    path = out_dir / "video_xception.onnx"
    torch.onnx.export(
        model,
        dummy,
        str(path),
        input_names=["face_crop"],
        output_names=["logits"],
        dynamic_axes={"face_crop": {0: "batch"}, "logits": {0: "batch"}},
        opset_version=17,
        do_constant_folding=True,
    )

    rng = np.random.default_rng(4321)
    crops = rng.normal(size=(2, 3, image_size, image_size)).astype(np.float32)
    with torch.no_grad():
        expected = model(torch.from_numpy(crops)).numpy()
    import onnxruntime as ort

    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    actual = session.run(None, {session.get_inputs()[0].name: crops})[0]
    diff = float(np.max(np.abs(expected - actual)))
    if diff > TOLERANCE:
        raise SystemExit(f"Video ONNX parity failed: max abs logit diff {diff:.6g}")

    return {
        "path": path.relative_to(ROOT).as_posix(),
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "parity_max_abs_logit_diff": round(diff, 9),
        "tolerance": TOLERANCE,
        "image_size": image_size,
        "width_scale": width_scale,
    }


def main() -> int:
    out_dir = ROOT / "ml" / "artifacts" / "onnx"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"audio": export_audio(out_dir), "video": export_video(out_dir)}
    import onnxruntime as ort

    report["onnxruntime_version"] = ort.__version__
    (out_dir / "export_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
