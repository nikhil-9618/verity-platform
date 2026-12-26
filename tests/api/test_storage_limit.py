from __future__ import annotations

from datetime import timedelta

from conftest import FIXTURE_AUDIO, register_user, upload_file


def test_upload_is_refused_when_durable_storage_is_full(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "STORAGE_BACKEND", "postgres")
    monkeypatch.setattr(settings, "STORAGE_MAX_BYTES", 10)
    user = register_user(client, prefix="full")

    response = upload_file(client, user["headers"], "AUDIO", FIXTURE_AUDIO)

    assert response.status_code == 507, response.text
    detail = response.json()["detail"]
    assert "Durable storage is full" in detail
    assert "STORAGE_MAX_BYTES" in detail


def test_retention_removes_stored_objects(client, monkeypatch):
    from app.core.config import settings
    from app.core.timeutil import utcnow
    from app.database.session import SessionLocal
    from app.models.entities import MediaFile, StorageObject
    from app.services.retention import expire_old_media

    monkeypatch.setattr(settings, "STORAGE_BACKEND", "postgres")
    monkeypatch.setattr(settings, "STORAGE_MAX_BYTES", 50 * 1024 * 1024)
    user = register_user(client, prefix="retention")
    media = upload_file(client, user["headers"], "AUDIO", FIXTURE_AUDIO)
    assert media.status_code == 201, media.text
    media_id = media.json()["id"]

    db = SessionLocal()
    try:
        row = db.get(MediaFile, media_id)
        row.expires_at = utcnow() - timedelta(days=1)
        # A stale evidence object with no job behind it must also be removed.
        db.merge(StorageObject(key="evidence/JOB-9999/frame.png", size_bytes=3, data=b"old"))
        db.commit()
    finally:
        db.close()

    assert expire_old_media() >= 1

    db = SessionLocal()
    try:
        assert db.get(MediaFile, media_id) is None
        assert db.query(StorageObject).count() == 0
    finally:
        db.close()
