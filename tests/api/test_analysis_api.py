from __future__ import annotations

import json
from pathlib import Path

from conftest import (
    FIXTURE_AUDIO,
    FIXTURE_AUDIO_TTS,
    FIXTURE_VIDEO_GENUINE,
    FIXTURE_VIDEO_MANIPULATED,
    ROOT,
    register_user,
    run_queued_job,
    submit_and_run,
    upload_file,
)


def test_audio_analysis_produces_independent_finding_and_evidence(client):
    user = register_user(client, prefix="audio")
    media_response = upload_file(client, user["headers"], "AUDIO", FIXTURE_AUDIO)
    assert media_response.status_code == 201, media_response.text
    media = media_response.json()
    assert media["media_type"] == "AUDIO"
    assert media["sample_rate"] and media["duration_seconds"] > 1.0
    assert media["sha256"] and len(media["sha256"]) == 64

    queue = client.post("/api/v1/audio/analyze", headers=user["headers"], json={"media_id": media["id"]})
    assert queue.status_code == 202, queue.text
    queued = queue.json()
    assert queued["status"] == "QUEUED"
    assert queued["media_type"] == "AUDIO"
    assert queued["job_id"].startswith("JOB-")

    job = run_queued_job(client, user["headers"], queued["analysis_id"])
    assert job["status"] == "COMPLETED"
    assert job["error_message"] is None
    assert job["video_result"] is None
    result = job["audio_result"]
    assert result is not None

    metadata = json.loads((ROOT / "ml" / "artifacts" / "audio" / "audio_aasist.metadata.json").read_text())
    assert result["architecture"] == "aasist"
    assert result["model_status"] == "PRETRAINED_ASVSPOOF2019_LA_LOCAL_CALIBRATION"
    assert result["threshold_low"] == metadata["threshold_low"]
    assert result["threshold_high"] == metadata["threshold_high"]
    assert result["classification"] in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE")
    assert result["score"] is not None and 0.0 <= result["score"] <= 1.0
    assert result["score_is_calibrated_probability"] is False
    assert result["reason"]
    assert result["limitations"]
    assert "ASVspoof" in result["dataset"]

    # Evidence, visualizations and the report are stored independently.
    assert len(result["segments"]) >= 1
    for segment in result["segments"]:
        assert segment["classification"] in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE")
        assert segment["start_seconds"] < segment["end_seconds"]
    assert len(result["waveform"]["buckets"]) > 10
    assert result["spectrogram"]["mel_bins"] == len(result["spectrogram"]["values"])
    assert result["spectrogram"]["time_bins"] == len(result["spectrogram"]["values"][0])
    assert any(e["type"] == "AUDIO_SPECTROGRAM" and e["has_artifact"] for e in result["evidence"])
    assert result["report_id"]

    # A single pipeline result carries no merged audio+video score field.
    serialized = json.dumps(result).lower()
    for forbidden in ("combined_score", "merged_score", "overall_fake_score", "video_findings"):
        assert forbidden not in serialized

    # Wrong-pipeline analysis is rejected.
    wrong = client.post("/api/v1/video/analyze", headers=user["headers"], json={"media_id": media["id"]})
    assert wrong.status_code == 422


def test_tts_fixture_is_honestly_reported_without_inventing_thresholds(client):
    user = register_user(client, prefix="tts")
    media, job = submit_and_run(client, user["headers"], "AUDIO", FIXTURE_AUDIO_TTS)
    assert job["status"] == "COMPLETED"
    result = job["audio_result"]
    # The pretrained ASVspoof checkpoint is not reliable on this modern TTS voice;
    # the test only requires an honest, threshold-derived label and disclosed limits.
    assert result["classification"] in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE")
    metadata = json.loads((ROOT / "ml" / "artifacts" / "audio" / "audio_aasist.metadata.json").read_text())
    if result["score"] >= metadata["threshold_high"]:
        assert result["classification"] == "SUSPICIOUS"
    elif result["score"] <= metadata["threshold_low"]:
        assert result["classification"] == "GENUINE"
    else:
        assert result["classification"] == "INCONCLUSIVE"
    assert any("not identity verification" in item.lower() for item in result["limitations"])


def test_video_analysis_distinguishes_fixtures_and_keeps_audio_absent(client):
    user = register_user(client, prefix="video")

    genuine_media, genuine_job = submit_and_run(client, user["headers"], "VIDEO", FIXTURE_VIDEO_GENUINE)
    assert genuine_job["status"] == "COMPLETED", genuine_job.get("error_message")
    assert genuine_job["audio_result"] is None
    genuine = genuine_job["video_result"]
    assert genuine["architecture"] == "xception"
    assert genuine["model_status"] == "DEVELOPMENT_CALIBRATION_ONLY"
    assert genuine["threshold_low"] == genuine["threshold_high"]  # single operating point from validation
    assert 0.0 <= genuine["score"] <= 1.0
    assert genuine["classification"] == "GENUINE"
    assert genuine["score"] < genuine["threshold_high"]
    assert len(genuine["timeline"]) >= 5
    assert all("face_detected" in entry for entry in genuine["timeline"])
    assert "temporal_consistency" in genuine and genuine["temporal_consistency"]["model_based"] is False
    assert any(e["type"] == "VIDEO_TIMELINE" and e["has_artifact"] for e in genuine["evidence"])

    # A couple of suspicious frames must not change the video-level median finding.
    assert genuine["classification"] == "GENUINE"

    _, manip_job = submit_and_run(client, user["headers"], "VIDEO", FIXTURE_VIDEO_MANIPULATED)
    assert manip_job["status"] == "COMPLETED", manip_job.get("error_message")
    manip = manip_job["video_result"]
    assert manip["classification"] == "SUSPICIOUS"
    assert manip["score"] >= manip["threshold_high"]
    assert len(manip["suspicious_frames"]) >= 1
    frame_evidence = [e for e in manip["evidence"] if e["type"] == "VIDEO_FRAME"]
    assert frame_evidence and all(e["has_artifact"] and e["artifact_url"] for e in frame_evidence)
    assert len(manip["suspicious_timestamps"]) >= 1
    assert "combined_score" not in json.dumps(manip).lower()
    assert manip["media"]["width"] > 0 and manip["media"]["fps"] > 0

    # Reports keep media findings independent.
    report = client.get(f"/api/v1/reports/{manip['report_id']}", headers=user["headers"])
    assert report.status_code == 200, report.text
    snapshot = report.json()
    assert snapshot["kind"] == "ANALYSIS"
    assert snapshot["video_findings"]["classification"] == "SUSPICIOUS"
    assert snapshot["audio_findings"] is None
    assert snapshot["media_findings"] == {"audio": "NOT_AVAILABLE", "video": "SUSPICIOUS"}
    assert snapshot["disclaimer"]
    assert any(ref["type"] == "VIDEO_FRAME" for ref in snapshot["evidence_references"])
    assert "combined" not in snapshot
    for model in snapshot["model_information"]:
        assert model["media_type"] == "video"

    pdf = client.get(f"/api/v1/reports/{manip['report_id']}/pdf", headers=user["headers"])
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF-")
    assert len(pdf.content) > 5000
    assert manip["report_id"] in pdf.headers.get("content-disposition", "")

    # Summary keeps counts separate and never merges scores.
    summary = client.get("/api/v1/analysis/summary", headers=user["headers"])
    assert summary.status_code == 200
    data = summary.json()
    assert data["total_analyses"] == 2
    assert data["by_media_type"] == {"AUDIO": 0, "VIDEO": 2}
    assert data["video_classifications"]["GENUINE"] == 1
    assert data["video_classifications"]["SUSPICIOUS"] == 1
    assert data["audio_classifications"]["SUSPICIOUS"] == 0
    assert data["suspicious_findings"]["audio"] == 0
    assert data["suspicious_findings"]["video"] == 1
    assert "never merged" in data["suspicious_findings"]["note"].lower()
    assert data["processing"]["average_ms"] is not None

    history = client.get("/api/v1/analysis/history", headers=user["headers"], params={"media_type": "VIDEO", "classification": "SUSPICIOUS"})
    assert history.status_code == 200
    items = history.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == manip_job["id"]
    assert items[0]["classification"] == "SUSPICIOUS"

    failed_filter = client.get("/api/v1/analysis/history", headers=user["headers"], params={"status": "FAILED"})
    assert failed_filter.status_code == 200 and failed_filter.json()["items"] == []

    paged = client.get("/api/v1/analysis/history", headers=user["headers"], params={"limit": 1, "offset": 0})
    assert len(paged.json()["items"]) == 1 and paged.json()["total"] == 2

    # Evidence explorer lists only this user's evidence and can filter by job.
    evidence = client.get("/api/v1/evidence", headers=user["headers"], params={"job_id": manip_job["id"], "type": "VIDEO_FRAME"})
    assert evidence.status_code == 200
    assert evidence.json()["count"] == len(frame_evidence)

    # Deleting media removes derived jobs and files.
    deleted = client.delete(f"/api/v1/media/{genuine_media['id']}", headers=user["headers"])
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/media/{genuine_media['id']}", headers=user["headers"]).status_code == 404
    assert client.get(f"/api/v1/analysis/{genuine_job['id']}", headers=user["headers"]).status_code == 404
    leftover = client.get("/api/v1/analysis/summary", headers=user["headers"]).json()
    assert leftover["total_analyses"] == 1


def test_models_endpoint_exposes_metadata_defaults_and_limitations(client):
    user = register_user(client, prefix="models")
    response = client.get("/api/v1/models", headers=user["headers"])
    assert response.status_code == 200
    payload = response.json()
    assert payload["defaults"] == {"audio": "aasist", "video": "xception"}
    assert "never" in payload["separation_policy"].lower() or "No component" in payload["separation_policy"]

    audio = {entry["architecture"]: entry for entry in payload["audio"]}
    video = {entry["architecture"]: entry for entry in payload["video"]}
    assert audio["aasist"]["weights_present"] is True
    assert audio["aasist"]["status"] == "PRETRAINED_ASVSPOOF2019_LA_LOCAL_CALIBRATION"
    assert "upstream_reported" in audio["aasist"]
    assert audio["aasist"]["test_metrics"]["roc"]["fpr"]
    assert audio["cnn_logmel"]["status"] == "DEVELOPMENT_CALIBRATION_ONLY"
    assert audio["rawnet2"]["status"] == "NOT_AVAILABLE"
    assert video["xception"]["weights_present"] is True
    assert video["xception"]["status"] == "DEVELOPMENT_CALIBRATION_ONLY"
    assert video["efficientnet_b0"]["status"] == "NOT_AVAILABLE"
    assert video["efficientnet_b0"]["weights_present"] is False
    for dataset in ("asvspoof2019", "asvspoof2021", "wavefake", "faceforensics++", "celeb-df", "dfdc", "wilddeepfake"):
        assert dataset in payload["datasets"]
        assert "not installed" in payload["datasets"][dataset].lower() or "not present" in payload["datasets"][dataset].lower()
    for entry in payload["audio"] + payload["video"]:
        if entry.get("test_metrics"):
            assert 0.0 <= entry["test_metrics"]["accuracy"] <= 1.0
            assert 0.0 <= entry["test_metrics"]["roc_auc"] <= 1.0
            assert entry.get("metrics_scope")


def test_analysis_requires_ownership_and_auth(client):
    user = register_user(client, prefix="own")
    assert client.get("/api/v1/analysis/999999", headers=user["headers"]).status_code == 404
    assert client.post("/api/v1/audio/analyze", headers=user["headers"], json={"media_id": 999999}).status_code == 404
    assert client.get("/api/v1/media/999999/content?token=bad").status_code == 401
    assert client.get("/api/v1/evidence", headers=user["headers"]).json()["count"] == 0
