from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import (
    FIXTURE_AUDIO_LONG,
    FIXTURE_VIDEO_GENUINE,
    FIXTURE_VIDEO_MANIPULATED,
    ROOT,
)
from ml.audio.inference import AudioDetector
from ml.shared.inference.common import ModelNotAvailable, classify_score
from ml.video.inference import VideoDetector


def test_audio_aasist_real_inference_and_threshold_consistency(tmp_path):
    detector = AudioDetector("aasist")
    metadata = json.loads((ROOT / "ml" / "artifacts" / "audio" / "audio_aasist.metadata.json").read_text())
    assert detector.model_status == metadata["status"]
    assert detector.threshold_low == metadata["threshold_low"]
    assert detector.threshold_high == metadata["threshold_high"]
    assert detector.threshold_low < detector.threshold_high

    result = detector.analyze_file(str(FIXTURE_AUDIO_LONG), artifact_dir=str(tmp_path / "audio_artifacts"))
    assert result["classification"] in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE")
    assert result["score"] is not None and 0.0 <= result["score"] <= 1.0
    assert result["classification"] == classify_score(result["score"], metadata["threshold_low"], metadata["threshold_high"])
    assert result["architecture"] == "aasist"
    assert result["model_version"] == metadata["model_version"]
    assert result["dataset"] == metadata["dataset"]
    assert result["threshold_low"] == metadata["threshold_low"]
    assert result["threshold_high"] == metadata["threshold_high"]
    assert result["window_seconds"] == pytest.approx(metadata["input"]["window_seconds"], rel=0.01)
    assert len(result["segments"]) >= 1
    assert result["waveform"]["buckets"]
    assert result["spectrogram"]["values"]
    spectrogram_artifacts = [a for a in result["artifacts"] if a["kind"] == "AUDIO_SPECTROGRAM"]
    assert spectrogram_artifacts
    assert (tmp_path / "audio_artifacts" / spectrogram_artifacts[0]["relative_path"]).is_file()
    assert result["limitations"] == metadata["limitations"]

    # Audio pipeline output contains no video information and no merged score.
    serialized = json.dumps(result).lower()
    for forbidden in ("video", "combined_score", "merged_score"):
        assert forbidden not in serialized


def test_video_xception_face_pipeline_on_fixtures(tmp_path):
    detector = VideoDetector("xception")
    metadata = json.loads((ROOT / "ml" / "artifacts" / "video" / "video_xception.metadata.json").read_text())
    assert detector.model_status == metadata["status"]
    assert detector.threshold_low == metadata["threshold_low"]
    assert detector.threshold_high == metadata["threshold_high"]

    genuine = detector.analyze_file(str(FIXTURE_VIDEO_GENUINE), artifact_dir=str(tmp_path / "genuine_artifacts"))
    assert genuine["classification"] == "GENUINE"
    assert genuine["score"] < metadata["threshold_high"]
    assert genuine["architecture"] == "xception"
    assert len(genuine["timeline"]) >= 5
    face_frames = [entry for entry in genuine["timeline"] if entry["face_detected"] and entry["score"] is not None]
    assert len(face_frames) >= 3
    assert genuine["video"]["face_detector"] in ("yunet", "haar")
    assert genuine["temporal_consistency"]["model_based"] is False
    # A GENUINE video has no suspicious-frame evidence. Evidence items are only
    # produced for suspicious frames or temporal-consistency flags.
    assert all(item["type"] != "VIDEO_FRAME" for item in genuine["evidence"])

    manipulated = detector.analyze_file(str(FIXTURE_VIDEO_MANIPULATED), artifact_dir=str(tmp_path / "manip_artifacts"))
    assert manipulated["classification"] == "SUSPICIOUS"
    assert manipulated["score"] >= metadata["threshold_high"]
    assert manipulated["suspicious_frames"]
    artifacts = manipulated["artifacts"]
    frame_artifacts = [a for a in artifacts if a["kind"] == "VIDEO_FRAME"]
    assert frame_artifacts
    timeline_artifacts = [a for a in artifacts if a["kind"] == "VIDEO_TIMELINE"]
    assert timeline_artifacts
    # Artifact paths are relative and resolve inside the requested artifact directory.
    artifact_root = (tmp_path / "manip_artifacts").resolve()
    for item in artifacts:
        assert not Path(item["relative_path"]).is_absolute()
        resolved = (artifact_root / item["relative_path"]).resolve()
        assert str(resolved).startswith(str(artifact_root))
        assert resolved.is_file()

    serialized = json.dumps(manipulated).lower()
    for forbidden in ("combined_score", "merged_score", "audio_result"):
        assert forbidden not in serialized


def test_missing_model_artifacts_are_reported_not_faked():
    with pytest.raises(ModelNotAvailable):
        AudioDetector("rawnet2")
    with pytest.raises(ModelNotAvailable):
        VideoDetector("efficientnet_b0")
    with pytest.raises(ModelNotAvailable):
        VideoDetector("cnn_lstm")
    with pytest.raises(ModelNotAvailable):
        AudioDetector("not_a_real_architecture")
