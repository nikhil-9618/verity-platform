from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pytest

from conftest import FIXTURE_AUDIO, FIXTURE_AUDIO_LONG, FIXTURE_VIDEO_GENUINE, FIXTURE_VIDEO_MANIPULATED, ROOT
from ml.audio.features.mel_numpy import log_mel_spectrogram_numpy
from ml.audio.preprocessing.audio_io import decode_audio, normalize_waveform

pytest.importorskip("onnxruntime")


def test_numpy_log_mel_matches_torchaudio():
    from ml.audio.features.features import log_mel_spectrogram

    torchaudio = pytest.importorskip("torchaudio")  # noqa: F841
    samples = normalize_waveform(decode_audio(FIXTURE_AUDIO_LONG).samples)
    expected = log_mel_spectrogram(samples, 16_000, 64)
    actual = log_mel_spectrogram_numpy(samples, 16_000, 64)
    assert expected.shape == actual.shape
    assert float(np.max(np.abs(expected - actual))) < 5e-2


def test_onnx_audio_matches_torch_on_fixture(tmp_path):
    from ml.audio.inference import AudioDetector
    from ml.audio.inference_onnx import OnnxAudioDetector

    torch_result = AudioDetector("cnn_logmel").analyze_file(str(FIXTURE_AUDIO_LONG), artifact_dir=str(tmp_path / "t"))
    onnx_result = OnnxAudioDetector("cnn_logmel").analyze_file(str(FIXTURE_AUDIO_LONG), artifact_dir=str(tmp_path / "o"))

    assert onnx_result["runtime"] == "onnx"
    assert torch_result["runtime"] == "torch"
    assert onnx_result["model_version"] == torch_result["model_version"]
    assert onnx_result["architecture"] == torch_result["architecture"] == "cnn_logmel"
    assert onnx_result["classification"] == torch_result["classification"]
    assert onnx_result["score"] == pytest.approx(torch_result["score"], abs=1e-3)
    assert onnx_result["segments"] and len(onnx_result["segments"]) == len(torch_result["segments"])
    for onnx_seg, torch_seg in zip(onnx_result["segments"], torch_result["segments"]):
        assert onnx_seg["score"] == pytest.approx(torch_seg["score"], abs=1e-3)
    assert onnx_result["waveform"]["buckets"]
    assert (tmp_path / "o" / "spectrogram.png").is_file()
    # Audio results stay independent: no video field, no merged score.
    serialized = json.dumps(onnx_result).lower()
    for forbidden in ("video", "combined_score", "merged_score"):
        assert forbidden not in serialized


def test_onnx_video_matches_torch_on_fixtures(tmp_path):
    from ml.video.inference import VideoDetector
    from ml.video.inference_onnx import OnnxVideoDetector

    torch_detector = VideoDetector("xception")
    onnx_detector = OnnxVideoDetector("xception")
    for fixture, expected in ((FIXTURE_VIDEO_GENUINE, "GENUINE"), (FIXTURE_VIDEO_MANIPULATED, "SUSPICIOUS")):
        torch_result = torch_detector.analyze_file(str(fixture), artifact_dir=str(tmp_path / "t"))
        onnx_result = onnx_detector.analyze_file(str(fixture), artifact_dir=str(tmp_path / "o"))
        assert onnx_result["runtime"] == "onnx"
        assert torch_result["classification"] == expected
        assert onnx_result["classification"] == expected
        assert onnx_result["score"] == pytest.approx(torch_result["score"], abs=1e-3)
        assert len(onnx_result["timeline"]) == len(torch_result["timeline"])
        serialized = json.dumps(onnx_result).lower()
        for forbidden in ("audio_result", "combined_score", "merged_score"):
            assert forbidden not in serialized


def test_onnx_runtime_does_not_import_torch():
    """The torch-free path must stay free of torch, and stay small in memory."""
    script = f"""
import json, sys
sys.path.insert(0, {str(ROOT)!r})

def peak_mb():
    # VmHWM is the high-water mark of this process image. It stays accurate even
    # when the parent process is large (fork/vfork accounting).
    with open("/proc/self/status") as handle:
        for line in handle:
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1024.0
    return -1.0

from ml.audio.inference_onnx import OnnxAudioDetector
from ml.video.inference_onnx import OnnxVideoDetector

audio = OnnxAudioDetector("cnn_logmel").analyze_file({str(FIXTURE_AUDIO_LONG)!r})
video = OnnxVideoDetector("xception").analyze_file({str(FIXTURE_VIDEO_GENUINE)!r})
print(json.dumps({{
    "torch_imported": "torch" in sys.modules,
    "peak_rss_mb": peak_mb(),
    "audio": [audio["classification"], audio["score"]],
    "video": [video["classification"], video["score"]],
}}))
"""
    completed = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=300)
    assert completed.returncode == 0, completed.stderr[-2000:]
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    assert payload["torch_imported"] is False
    assert payload["audio"][0] in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE")
    assert payload["video"][0] in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE")
    # The whole program (both models, one file each) must fit a small instance.
    assert payload["peak_rss_mb"] < 400, payload["peak_rss_mb"]
