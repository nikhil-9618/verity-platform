#!/usr/bin/env python3
"""Export the trained Log-Mel AudioCNN checkpoint to TFLite for Android.

Requirements: torch (training dependencies) and tensorflow-cpu (conversion only).

Example:
  .venv/bin/python scripts/export_audio_cnn_tflite.py \
      --checkpoint ml/artifacts/production/audio/audio_cnn_logmel.pt \
      --metadata ml/artifacts/production/audio/audio_cnn_logmel.metadata.json \
      --out-dir ml/artifacts/production/audio

The exported model accepts raw dB Log-Mel features with shape [1, 64, 201]
(2.0 s at 16 kHz, n_fft=512, hop=160, win=400, 64 HTK mels). Feature
standardization is inside the graph, exactly as in AudioCNN.forward. The
output is two logits [genuine, manipulated]. The Android client applies
temperature 0.500076 and thresholds 0.408301 / 0.596076 from the metadata.

This is the development calibration checkpoint (dev-v0.4.0), not a benchmark
validated model. Never commit the exported weights to Git.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_tf_module(state: dict, channels: tuple[int, ...], n_mels: int, dropout: float, tf):
    """Fold BatchNorm into Conv2d and build an equivalent channels-last TF module."""

    class ExportAudioCNN(tf.Module):
        def __init__(self) -> None:
            super().__init__()
            self.convs = []
            for i, out_ch in enumerate(channels):
                in_ch = 1 if i == 0 else channels[i - 1]
                conv_idx = i * 4
                bn_idx = conv_idx + 1
                conv_w = state[f"features.{conv_idx}.weight"].astype(np.float32)  # (O, I, 3, 3)
                bn_w = state[f"features.{bn_idx}.weight"].astype(np.float32)
                bn_b = state[f"features.{bn_idx}.bias"].astype(np.float32)
                bn_mean = state[f"features.{bn_idx}.running_mean"].astype(np.float32)
                bn_var = state[f"features.{bn_idx}.running_var"].astype(np.float32)
                eps = 1e-5
                scale = bn_w / np.sqrt(bn_var + eps)
                offset = bn_b - bn_mean * scale
                kernel = np.transpose(conv_w, (2, 3, 1, 0))  # (3, 3, I, O)
                if kernel.shape != (3, 3, in_ch, out_ch):
                    raise ValueError(f"Unexpected conv weight shape for block {i}: {kernel.shape}")
                self.convs.append(
                    (
                        tf.constant(kernel, dtype=tf.float32),
                        tf.constant(offset.reshape(1, 1, 1, out_ch), dtype=tf.float32),
                        tf.constant(scale.reshape(1, 1, 1, out_ch), dtype=tf.float32),
                    )
                )
            fc_w = state["classifier.2.weight"].astype(np.float32)  # (2, 128)
            fc_b = state["classifier.2.bias"].astype(np.float32)
            self.fc_w = tf.constant(fc_w.T, dtype=tf.float32)
            self.fc_b = tf.constant(fc_b, dtype=tf.float32)
            self.fc_in = int(fc_w.shape[1])
            self.n_mels = int(n_mels)
            self.n_frames = 201
            self._dropout = float(dropout)

        @tf.function(input_signature=[tf.TensorSpec([1, 64, 201], tf.float32, name="log_mel")])
        def __call__(self, x):
            # Match PyTorch x.std(dim=(1,2,3), keepdim=True) (unbiased, Bessel corrected).
            count = tf.cast(tf.size(x), tf.float32)
            mean = tf.reduce_mean(x, keepdims=True)
            variance = tf.reduce_sum(tf.square(x - mean)) / tf.maximum(count - 1.0, 1.0)
            std = tf.maximum(tf.sqrt(variance), 1e-5)
            y = (x - mean) / std
            y = tf.expand_dims(y, axis=-1)  # (1, n_mels, 201, 1)
            for kernel, offset, scale in self.convs:
                y = tf.nn.conv2d(y, kernel, strides=[1, 1, 1, 1], padding="SAME")
                y = y * scale + offset
                y = tf.nn.relu(y)
                y = tf.nn.max_pool2d(y, ksize=[1, 2, 2, 1], strides=[1, 2, 2, 1], padding="VALID")
            y = tf.reduce_mean(y, axis=[1, 2], keepdims=False)  # (1, C) after global average
            if int(y.shape[-1]) != self.fc_in:
                raise ValueError(f"Classifier expects {self.fc_in} features, got {int(y.shape[-1])}")
            return tf.matmul(y, self.fc_w) + self.fc_b

    return ExportAudioCNN()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--checkpoint", default=str(ROOT / "ml/artifacts/production/audio/audio_cnn_logmel.pt"))
    parser.add_argument("--metadata", default=str(ROOT / "ml/artifacts/production/audio/audio_cnn_logmel.metadata.json"))
    parser.add_argument("--out-dir", default=str(ROOT / "ml/artifacts/production/audio"))
    parser.add_argument("--tflite-name", default="audio_cnn.tflite")
    parser.add_argument("--meta-name", default="audio_cnn_meta.json")
    args = parser.parse_args()

    import tensorflow as tf
    import torch

    from ml.audio.features.features import N_MELS, SAMPLE_RATE, log_mel_spectrogram
    from ml.audio.models.cnn_logmel import AudioCNN

    checkpoint = Path(args.checkpoint)
    metadata_path = Path(args.metadata)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = json.loads(metadata_path.read_text(encoding="utf-8"))
    input_cfg = meta.get("input", {})
    channels = tuple(int(c) for c in input_cfg.get("channels", [16, 32, 64, 128]))
    n_mels = int(input_cfg.get("n_mels", N_MELS))
    dropout = float(input_cfg.get("dropout", 0.35))
    if n_mels != 64:
        raise SystemExit("The Android client expects 64 Mel bins.")
    segment_samples = int(round(float(input_cfg.get("segment_seconds", 2.0)) * SAMPLE_RATE))
    expected_frames = 1 + segment_samples // 160
    if expected_frames != 201:
        raise SystemExit(f"Expected 201 time frames for 2.0 s at hop 160, got {expected_frames}")

    torch_model = AudioCNN(n_mels=n_mels, channels=channels, dropout=dropout)
    state_torch = torch.load(str(checkpoint), map_location="cpu", weights_only=True)
    torch_model.load_state_dict(state_torch)
    torch_model.eval()
    state = {k: v.detach().cpu().numpy() for k, v in state_torch.items()}

    module = build_tf_module(state, channels, n_mels, dropout, tf)
    concrete = module.__call__.get_concrete_function()
    converter = tf.lite.TFLiteConverter.from_concrete_functions([concrete], module)
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS]
    converter.optimizations = []
    tflite_model = converter.convert()

    # Numerical parity check on deterministic synthetic spectrograms.
    rng = np.random.default_rng(1234)
    reference_inputs = rng.normal(loc=-55.0, scale=12.0, size=(3, n_mels, expected_frames)).astype(np.float32)
    with torch.no_grad():
        torch_out = torch_model(torch.from_numpy(reference_inputs)[:, None, :, :]).numpy()
    interpreter = tf.lite.Interpreter(model_content=tflite_model, num_threads=2)
    interpreter.allocate_tensors()
    in_detail = interpreter.get_input_details()[0]
    out_detail = interpreter.get_output_details()[0]
    tf_out = []
    for sample in reference_inputs:
        interpreter.set_tensor(in_detail["index"], sample[None, :, :].astype(np.float32))
        interpreter.invoke()
        tf_out.append(interpreter.get_tensor(out_detail["index"])[0].copy())
    tf_out_arr = np.stack(tf_out)
    max_abs_diff = float(np.max(np.abs(torch_out - tf_out_arr)))
    if max_abs_diff > 1e-3:
        raise SystemExit(f"TFLite export parity check failed: max abs logit diff = {max_abs_diff:.6f}")

    # End-to-end parity on a real waveform feature path.
    t = np.arange(segment_samples, dtype=np.float32) / SAMPLE_RATE
    waveform = (0.35 * np.sin(2 * np.pi * 220 * t) + 0.2 * np.sin(2 * np.pi * 660 * t) + 0.05 * rng.normal(size=segment_samples)).astype(
        np.float32
    )
    spec = log_mel_spectrogram(waveform, SAMPLE_RATE, n_mels).astype(np.float32)
    with torch.no_grad():
        torch_spec_out = torch_model(torch.from_numpy(spec)[None, None, :, :]).numpy()[0]
    interpreter.set_tensor(in_detail["index"], spec[None, :, :])
    interpreter.invoke()
    tf_spec_out = interpreter.get_tensor(out_detail["index"])[0]
    spec_max_diff = float(np.max(np.abs(torch_spec_out - tf_spec_out)))
    if spec_max_diff > 1e-3:
        raise SystemExit(f"TFLite waveform feature parity failed: max abs logit diff = {spec_max_diff:.6f}")

    tflite_path = out_dir / args.tflite_name
    tflite_path.write_bytes(tflite_model)
    android_meta = {
        "architecture": meta.get("architecture", "cnn_logmel"),
        "model_version": str(meta.get("model_version", "unknown")),
        "status": str(meta.get("status", "UNKNOWN")),
        "dataset": meta.get("dataset"),
        "dataset_kind": meta.get("dataset_kind"),
        "score_is_calibrated_probability": bool(meta.get("score_is_calibrated_probability", False)),
        "threshold_low": float(meta["threshold_low"]),
        "threshold_high": float(meta["threshold_high"]),
        "temperature": float(meta.get("temperature", 1.0)),
        "input": {
            "name": "log_mel",
            "shape": [1, n_mels, expected_frames],
            "dtype": "float32",
            "n_mels": n_mels,
            "frames": expected_frames,
            "segment_seconds": 2.0,
            "sample_rate": SAMPLE_RATE,
            "n_fft": 512,
            "win_length": 400,
            "hop_length": 160,
            "f_min": 20.0,
            "f_max": 7600.0,
            "mel_scale": "htk",
            "window": "hann_periodic_centered_in_512",
            "power": 2.0,
            "db_top_db": 80.0,
            "db_amin": 1e-10,
            "waveform_normalization": "remove mean, divide by peak, multiply by 0.95 when peak > 1e-6",
            "graph_normalization": "per-sample (x - mean) / max(std_unbiased, 1e-5) inside TFLite graph",
        },
        "output": {"name": "logits", "shape": [1, 2], "classes": ["genuine", "manipulated"]},
        "tflite_sha256": sha256_bytes(tflite_model),
        "tflite_size_bytes": len(tflite_model),
        "source_checkpoint": checkpoint.name,
        "source_checkpoint_sha256": sha256_file(checkpoint),
        "tensorflow_version": tf.__version__,
        "torch_version": torch.__version__,
        "parity": {
            "random_synthetic_max_abs_logit_diff": round(max_abs_diff, 9),
            "waveform_feature_max_abs_logit_diff": round(spec_max_diff, 9),
            "tolerance": 0.001,
        },
        "note": (
            "Provisional on-device screening model only. It is a development calibration checkpoint, "
            "not a benchmark result. Backend analysis is required for a final classification."
        ),
    }
    meta_path = out_dir / args.meta_name
    meta_path.write_text(json.dumps(android_meta, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {tflite_path} ({len(tflite_model)} bytes)")
    print(f"Wrote {meta_path}")
    print(f"Parity: synthetic max diff {max_abs_diff:.3e}, waveform max diff {spec_max_diff:.3e}")
    print(f"Input {in_detail['shape'].tolist()} {in_detail['dtype'].__name__}; output {out_detail['shape'].tolist()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
