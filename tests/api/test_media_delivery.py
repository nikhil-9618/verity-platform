"""Signed media delivery: real bytes, MIME types, range support and token rules.

These checks exist because the frontend must never receive the SPA HTML from a
media link. They call the API directly, so they do not depend on the browser.
"""
from __future__ import annotations

import jwt
from conftest import FIXTURE_AUDIO, FIXTURE_VIDEO_GENUINE, register_user, upload_file

from app.core.config import settings
from app.core.security import create_file_token
from app.core.timeutil import utcnow


def _expired_file_token(scope: str, resource_id: int, owner_id: int) -> str:
    now = int(utcnow().timestamp())
    return jwt.encode(
        {
            "type": "file",
            "scope": scope,
            "rid": int(resource_id),
            "uid": int(owner_id),
            "iat": now - 900,
            "exp": now - 600,
            "jti": "expired-test",
        },
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def test_health_endpoint_returns_json_not_frontend_html(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body["status"] == "ok"
    assert "independent" in body["separation_policy"].lower()
    assert b"<html" not in response.content[:64].lower()


def test_signed_media_returns_real_audio_bytes_with_correct_type(client):
    user = register_user(client, prefix="delivery")
    media = upload_file(client, user["headers"], "AUDIO", FIXTURE_AUDIO)
    assert media.status_code == 201, media.text
    payload = media.json()
    content_url = payload["content_url"]
    assert content_url.startswith("/api/v1/media/")

    fetched = client.get(content_url)
    assert fetched.status_code == 200
    assert fetched.headers["content-type"].startswith("audio/")
    assert not fetched.headers["content-type"].startswith("text/html")
    assert fetched.content[:4] == b"RIFF"
    assert len(fetched.content) == payload["size_bytes"]
    assert fetched.headers.get("accept-ranges") == "bytes"
    assert "no-store" in fetched.headers["cache-control"]


def test_media_serves_partial_content_for_seeking(client):
    user = register_user(client, prefix="range")
    media = upload_file(client, user["headers"], "AUDIO", FIXTURE_AUDIO)
    content_url = media.json()["content_url"]

    partial = client.get(content_url, headers={"Range": "bytes=0-99"})
    assert partial.status_code == 206
    assert len(partial.content) == 100
    assert partial.headers["content-range"].startswith("bytes 0-99/")
    assert partial.headers["content-type"].startswith("audio/")

    tail = client.get(content_url, headers={"Range": "bytes=100-"})
    assert tail.status_code == 206
    assert len(tail.content) == media.json()["size_bytes"] - 100


def test_video_media_returns_video_bytes_and_range(client):
    user = register_user(client, prefix="videodelivery")
    media = upload_file(client, user["headers"], "VIDEO", FIXTURE_VIDEO_GENUINE)
    content_url = media.json()["content_url"]

    fetched = client.get(content_url)
    assert fetched.status_code == 200
    assert fetched.headers["content-type"] == "video/mp4"
    assert fetched.content[4:8] == b"ftyp"

    partial = client.get(content_url, headers={"Range": "bytes=0-9"})
    assert partial.status_code == 206
    assert len(partial.content) == 10


def test_evidence_artifact_returns_image_bytes(client):
    from app.database.session import SessionLocal
    from app.models.entities import EvidenceItem
    from app.services.storage import get_storage

    user = register_user(client, prefix="evidencedelivery")
    media = upload_file(client, user["headers"], "AUDIO", FIXTURE_AUDIO)
    assert media.status_code == 201, media.text
    # TASK_BACKEND=sync leaves the job queued, so no model inference is needed.
    queued = client.post("/api/v1/audio/analyze", headers=user["headers"], json={"media_id": media.json()["id"]})
    assert queued.status_code == 202, queued.text
    job_pk = queued.json()["analysis_id"]

    storage = get_storage()
    relative_path = f"evidence/TEST-EVIDENCE-{job_pk}/frame.png"
    artifact = storage.resolve(relative_path)
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)

    db = SessionLocal()
    try:
        item = EvidenceItem(
            owner_id=user["id"],
            job_id=job_pk,
            media_type="AUDIO",
            type="AUDIO_SPECTROGRAM",
            label="EVIDENCE",
            description="test artifact",
            metadata_json={},
            artifact_path=relative_path,
        )
        db.add(item)
        db.commit()
        db.refresh(item)
        evidence_id = item.id
    finally:
        db.close()

    try:
        token = create_file_token("evidence", evidence_id, user["id"])
        fetched = client.get(f"/api/v1/evidence/{evidence_id}/content?token={token}")
        assert fetched.status_code == 200
        assert fetched.headers["content-type"] == "image/png"
        assert fetched.headers["content-type"] != "text/html"
        assert fetched.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert client.get(f"/api/v1/evidence/{evidence_id}/content").status_code == 401
    finally:
        artifact.unlink(missing_ok=True)


def test_expired_and_wrong_scope_signed_tokens_are_rejected(client):
    user = register_user(client, prefix="expired")
    media = upload_file(client, user["headers"], "AUDIO", FIXTURE_AUDIO)
    media_id = media.json()["id"]

    expired = _expired_file_token("media", media_id, user["id"])
    response = client.get(f"/api/v1/media/{media_id}/content?token={expired}")
    assert response.status_code == 401
    assert response.json()["detail"] == "Media link is invalid or expired"

    wrong_scope = create_file_token("evidence", media_id, user["id"])
    assert client.get(f"/api/v1/media/{media_id}/content?token={wrong_scope}").status_code == 401

    wrong_resource = create_file_token("media", media_id, user["id"])
    assert client.get(f"/api/v1/media/{media_id + 1}/content?token={wrong_resource}").status_code == 401

    # A missing token never falls back to the frontend or to public access.
    no_token = client.get(f"/api/v1/media/{media_id}/content")
    assert no_token.status_code == 401
    assert no_token.headers["content-type"].startswith("application/json")
