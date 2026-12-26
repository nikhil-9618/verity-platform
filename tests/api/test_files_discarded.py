from __future__ import annotations

from conftest import FIXTURE_AUDIO, register_user, submit_and_run


def test_upload_and_evidence_are_deleted_after_analysis(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DELETE_FILES_AFTER_ANALYSIS", True)
    user = register_user(client, prefix="discard")
    media, job = submit_and_run(client, user["headers"], "AUDIO", FIXTURE_AUDIO)

    # The result and the report stay.
    assert job["classification"] in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE")
    assert job["status"] == "COMPLETED"
    assert job["report_id"]

    # No file is left to link to.
    assert job["media"]["content_url"] is None
    evidence = job["audio_result"]["evidence"]
    assert evidence
    assert all(item["artifact_url"] is None for item in evidence)
    assert all(item["has_artifact"] is False for item in evidence)

    content = client.get(f"/api/v1/media/{media['id']}/content", headers=user["headers"])
    assert content.status_code == 410
    assert "deleted after analysis" in content.json()["detail"]

    report = client.get(f"/api/v1/reports/{job['report_id']}", headers=user["headers"])
    assert report.status_code == 200, report.text


def test_files_are_kept_when_deletion_is_off(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "DELETE_FILES_AFTER_ANALYSIS", False)
    user = register_user(client, prefix="keep")
    media, job = submit_and_run(client, user["headers"], "AUDIO", FIXTURE_AUDIO)

    assert job["media"]["content_url"]
    content = client.get(f"/api/v1/media/{media['id']}/content", headers=user["headers"])
    assert content.status_code == 200

    deleted = client.delete(f"/api/v1/media/{media['id']}", headers=user["headers"])
    assert deleted.status_code == 200
