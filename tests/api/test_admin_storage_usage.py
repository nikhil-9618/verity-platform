from __future__ import annotations

from conftest import FIXTURE_AUDIO, register_user, upload_file


def test_admin_status_reports_storage_usage(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "STORAGE_BACKEND", "postgres")
    monkeypatch.setattr(settings, "STORAGE_MAX_BYTES", 10 * 1024 * 1024)
    admin = register_user(client, role="ADMIN", prefix="storeadmin")

    media = upload_file(client, admin["headers"], "AUDIO", FIXTURE_AUDIO)
    assert media.status_code == 201, media.text
    size = media.json()["size_bytes"]
    media_id = media.json()["id"]

    response = client.get("/api/v1/admin/status", headers=admin["headers"])
    assert response.status_code == 200, response.text
    storage = response.json()["storage"]

    assert storage["backend"] == "database"
    assert storage["durable"] is True
    assert storage["limit_bytes"] == 10 * 1024 * 1024
    assert storage["used_bytes"] >= size
    assert storage["objects"] >= 1
    assert 0 <= storage["used_percent"] <= 100

    # Keep the shared test database clean for the retention test.
    assert client.delete(f"/api/v1/media/{media_id}", headers=admin["headers"]).status_code == 200


def test_storage_usage_is_admin_only(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "STORAGE_BACKEND", "postgres")
    viewer = register_user(client, role="VIEWER", prefix="storeviewer")

    assert client.get("/api/v1/admin/status", headers=viewer["headers"]).status_code == 403
