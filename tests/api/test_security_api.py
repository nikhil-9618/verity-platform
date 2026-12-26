from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient

from conftest import (
    FIXTURE_AUDIO,
    FIXTURE_VIDEO_GENUINE,
    PASSWORD,
    register_user,
    submit_and_run,
    upload_file,
    unique_code,
)


def test_health_and_security_headers(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "no-referrer"
    assert "no-store" in health.headers["cache-control"]

    api_health = client.get("/api/v1/health")
    assert api_health.status_code == 200
    assert "never" in api_health.json()["separation_policy"].lower() or "No combined" in api_health.json()["separation_policy"]


def test_auth_me_requires_authentication(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-real-token"}).status_code == 401
    assert client.get("/api/v1/analysis/summary").status_code == 401


def test_code_registration_validation_duplicate_and_login(client):
    short = client.post("/api/v1/auth/code-register", json={"full_name": "Short", "code": unique_code(), "password": "short"})
    assert short.status_code == 422

    # The strong password rule applies to registration, as it does to a password change.
    weak = client.post("/api/v1/auth/code-register", json={"full_name": "Weak", "code": unique_code(), "password": "abcdefg"})
    assert weak.status_code == 422
    assert "12 characters" in weak.json()["detail"]

    no_digit = client.post("/api/v1/auth/code-register", json={"full_name": "Digits", "code": unique_code(), "password": "Abcdefghijkl"})
    assert no_digit.status_code == 422
    assert "digit" in no_digit.json()["detail"]

    bad_code = client.post("/api/v1/auth/code-register", json={"full_name": "Bad", "code": "AB", "password": PASSWORD})
    assert bad_code.status_code == 422

    code = unique_code()
    created = client.post("/api/v1/auth/code-register", json={"full_name": "Auth Tester", "code": code, "password": PASSWORD})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["user"]["login_code"] == code
    assert body["user"]["role"] == "ANALYST"
    assert body["access_token"]
    assert "password" not in body["user"]
    assert PASSWORD not in created.text
    # Refresh cookie is httpOnly and scoped to the auth routes.
    set_cookie = created.headers.get("set-cookie", "")
    assert "refresh_token=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie

    duplicate = client.post("/api/v1/auth/code-register", json={"full_name": "Duplicate", "code": code.lower(), "password": PASSWORD})
    assert duplicate.status_code == 409

    checked = client.post("/api/v1/auth/code-check", json={"code": code})
    assert checked.status_code == 200
    assert checked.json()["full_name"] == "Auth Tester"

    bad_login = client.post("/api/v1/auth/code-login", json={"code": code, "password": "WrongPassword#1"})
    assert bad_login.status_code == 401

    login = client.post("/api/v1/auth/code-login", json={"code": code, "password": PASSWORD})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["login_code"] == code

    unknown = client.post("/api/v1/auth/code-check", json={"code": "ZZZZ"})
    assert unknown.status_code == 404


def test_refresh_rotation_and_reuse_detection(fresh_client):
    code = unique_code()
    created = fresh_client.post(
        "/api/v1/auth/code-register",
        json={"full_name": "Rotate", "code": code, "password": PASSWORD},
    )
    assert created.status_code == 201
    old_cookie = fresh_client.cookies.get("refresh_token")
    assert old_cookie

    refreshed = fresh_client.post("/api/v1/auth/refresh", json={})
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["access_token"]
    assert fresh_client.cookies.get("refresh_token") != old_cookie

    # Reusing the rotated (already revoked) refresh token must fail.
    reused = fresh_client.post("/api/v1/auth/refresh", json={"refresh_token": old_cookie})
    assert reused.status_code == 401

    # The new access token works; logout revokes the refresh token.
    headers = {"Authorization": f"Bearer {refreshed.json()['access_token']}"}
    assert fresh_client.get("/api/v1/auth/me", headers=headers).status_code == 200
    new_cookie = fresh_client.cookies.get("refresh_token")
    logout = fresh_client.post("/api/v1/auth/logout", json={})
    assert logout.status_code == 200
    after_logout = fresh_client.post("/api/v1/auth/refresh", json={"refresh_token": new_cookie})
    assert after_logout.status_code == 401


def test_password_change_revokes_sessions(fresh_client):
    code = unique_code()
    created = fresh_client.post(
        "/api/v1/auth/code-register",
        json={"full_name": "Password", "code": code, "password": PASSWORD},
    )
    assert created.status_code == 201
    headers = {"Authorization": f"Bearer {created.json()['access_token']}"}

    wrong = fresh_client.post("/api/v1/auth/password", headers=headers, json={"current_password": "NotThePassword#1", "new_password": "NewPassword#2027"})
    assert wrong.status_code == 400

    weak = fresh_client.post("/api/v1/auth/password", headers=headers, json={"current_password": PASSWORD, "new_password": "short"})
    assert weak.status_code == 422

    changed = fresh_client.post("/api/v1/auth/password", headers=headers, json={"current_password": PASSWORD, "new_password": "NewPassword#2027"})
    assert changed.status_code == 200
    # Old access token is invalidated by token_version increment.
    assert fresh_client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert fresh_client.post("/api/v1/auth/code-login", json={"code": code, "password": PASSWORD}).status_code == 401
    assert fresh_client.post("/api/v1/auth/code-login", json={"code": code, "password": "NewPassword#2027"}).status_code == 200


def test_rbac_viewer_and_analyst_restrictions(client):
    viewer = register_user(client, role="VIEWER")
    analyst = register_user(client, role="ANALYST")

    assert client.get("/api/v1/auth/me", headers=viewer["headers"]).json()["role"] == "VIEWER"
    assert client.get("/api/v1/analysis/summary", headers=viewer["headers"]).status_code == 200
    denied_upload = upload_file(client, viewer["headers"], "AUDIO", FIXTURE_AUDIO)
    assert denied_upload.status_code == 403
    denied_analyze = client.post("/api/v1/audio/analyze", headers=viewer["headers"], json={"media_id": 1})
    assert denied_analyze.status_code == 403
    denied_identity = client.post(
        "/api/v1/verification/identities",
        headers=viewer["headers"],
        json={"kind": "TRUSTED_CONTACT", "label": "Office", "identifier": "+1 555 010 0100"},
    )
    assert denied_identity.status_code == 403
    denied_admin = client.get("/api/v1/admin/users", headers=viewer["headers"])
    assert denied_admin.status_code == 403

    # Analysts are not administrators.
    assert client.get("/api/v1/admin/users", headers=analyst["headers"]).status_code == 403
    assert client.get("/api/v1/admin/audit/verify", headers=analyst["headers"]).status_code == 403


def test_admin_can_manage_roles_and_verify_audit_chain(client):
    admin = register_user(client, role="ADMIN", prefix="admin")
    target = register_user(client, role="ANALYST")

    users = client.get("/api/v1/admin/users", headers=admin["headers"])
    assert users.status_code == 200
    assert any(u["id"] == target["id"] for u in users.json()["items"])

    changed = client.patch(f"/api/v1/admin/users/{target['id']}/role", headers=admin["headers"], json={"role": "VIEWER"})
    assert changed.status_code == 200
    assert changed.json()["role"] == "VIEWER"
    # Changed role invalidates the target's existing access token.
    assert client.get("/api/v1/auth/me", headers=target["headers"]).status_code == 401

    self_demote = client.patch(f"/api/v1/admin/users/{admin['id']}/role", headers=admin["headers"], json={"role": "ANALYST"})
    assert self_demote.status_code == 400

    chain = client.get("/api/v1/admin/audit/verify", headers=admin["headers"])
    assert chain.status_code == 200
    assert chain.json()["valid"] is True
    assert chain.json()["entries"] >= 4


def test_upload_signature_extension_and_path_traversal_checks(client):
    user = register_user(client, prefix="upload")

    def upload_bytes(name: str, data: bytes, media_type: str):
        return client.post(
            "/api/v1/media/upload",
            headers=user["headers"],
            data={"media_type": media_type},
            files={"file": (name, data, "application/octet-stream")},
        )

    assert upload_bytes("fake.wav", b"this is plain text, not a wave file" * 4, "AUDIO").status_code == 422
    assert upload_bytes("fake.mp4", b"MZ" + b"\x00" * 200, "VIDEO").status_code == 422
    assert upload_bytes("notes.txt", b"hello world", "AUDIO").status_code == 422
    assert upload_bytes("empty.wav", b"", "AUDIO").status_code == 422
    assert upload_bytes("wrong.mp3", b"RIFF" + b"\x00" * 40, "AUDIO").status_code == 422
    # Media type mismatch (video bytes declared as audio).
    assert upload_bytes("clip.wav", FIXTURE_VIDEO_GENUINE.read_bytes(), "AUDIO").status_code == 422

    traversal = upload_file(client, user["headers"], "AUDIO", FIXTURE_AUDIO, filename="../../evil.wav")
    assert traversal.status_code == 201, traversal.text
    safe_name = traversal.json()["original_filename"]
    assert ".." not in safe_name and "/" not in safe_name and "\\" not in safe_name
    assert safe_name.endswith(".wav")


def test_signed_media_access_and_cross_user_isolation(client):
    owner = register_user(client, prefix="owner")
    other = register_user(client, prefix="other")

    media = upload_file(client, owner["headers"], "AUDIO", FIXTURE_AUDIO)
    assert media.status_code == 201
    media_id = media.json()["id"]
    content_url = media.json()["content_url"]

    # Signed URL works without an Authorization header.
    fetched = client.get(content_url)
    assert fetched.status_code == 200
    assert len(fetched.content) > 1000
    assert "no-store" in fetched.headers["cache-control"]

    # No token and no bearer -> unauthorized.
    assert client.get(f"/api/v1/media/{media_id}/content").status_code == 401
    # Tampered signed token -> unauthorized.
    tampered = content_url[:-1] + ("a" if not content_url.endswith("a") else "b")
    assert client.get(tampered).status_code == 401
    # Bearer token of a different user -> not found.
    assert client.get(f"/api/v1/media/{media_id}/content", headers=other["headers"]).status_code == 404

    # Metadata and deletion are owner-scoped.
    assert client.get(f"/api/v1/media/{media_id}", headers=other["headers"]).status_code == 404
    assert client.delete(f"/api/v1/media/{media_id}", headers=other["headers"]).status_code == 404
    assert client.get(f"/api/v1/media/{media_id}", headers=owner["headers"]).status_code == 200

    # Job, report and evidence are owner-scoped too.
    _, job = submit_and_run(client, owner["headers"], "VIDEO", FIXTURE_VIDEO_GENUINE)
    report_id = job["video_result"]["report_id"]
    assert report_id
    evidence_id = job["video_result"]["evidence"][0]["id"]

    for path in (
        f"/api/v1/analysis/{job['id']}",
        f"/api/v1/video/{job['id']}/result",
        f"/api/v1/video/{job['id']}/evidence",
        f"/api/v1/reports/{report_id}",
        f"/api/v1/reports/{report_id}/pdf",
    ):
        assert client.get(path, headers=other["headers"]).status_code == 404, path

    assert client.get("/api/v1/evidence", headers=other["headers"]).json()["count"] == 0
    assert client.get(f"/api/v1/reports/{report_id}", headers=owner["headers"]).status_code == 200
    # Evidence artifact requires a signed link (issued to the owner) — bearer alone is not accepted.
    assert client.get(f"/api/v1/evidence/{evidence_id}/content", headers=owner["headers"]).status_code == 401
    artifact = next(i for i in job["video_result"]["evidence"] if i.get("artifact_url"))
    assert client.get(artifact["artifact_url"]).status_code == 200
    # Change a character in the middle of the token, not the last one: the last
    # base64url character of a JWT signature carries padding bits, so swapping it
    # can decode to the same signature bytes and the token stays valid.
    artifact_url = artifact["artifact_url"]
    toggled = "A" if artifact_url[-20] != "A" else "B"
    assert client.get(artifact_url[:-20] + toggled + artifact_url[-19:]).status_code == 401


def test_cors_preflight_is_restricted_to_configured_origins(client):
    allowed = client.options(
        "/api/v1/auth/code-login",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert allowed.status_code in (200, 204)
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"

    denied = client.options(
        "/api/v1/auth/code-login",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert denied.headers.get("access-control-allow-origin") in (None, "")
