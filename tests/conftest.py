"""Shared pytest fixtures. Environment is configured before the app imports."""
from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TMP_ROOT = Path(tempfile.mkdtemp(prefix="sentinel-tests-"))

os.environ.update(
    {
        "ENVIRONMENT": "development",
        "DATABASE_URL": f"sqlite:///{TMP_ROOT / 'test.db'}",
        "STORAGE_ROOT": str(TMP_ROOT / "storage"),
        "MODEL_ARTIFACT_ROOT": str(ROOT / "ml" / "artifacts"),
        "TASK_BACKEND": "sync",
        "AUTO_CREATE_TABLES": "true",
        "SECRET_KEY": "test-only-secret-key-not-for-production-0123456789",
        "COOKIE_SECURE": "false",
        "RATE_LIMIT_PER_MINUTE": "10000",
        "AUTH_RATE_LIMIT_PER_MINUTE": "10000",
        "BOOTSTRAP_ADMIN_EMAIL": "",
        "BOOTSTRAP_ADMIN_PASSWORD": "",
        "REQUIRE_EMAIL_VERIFICATION": "false",
        "EMAIL_PROVIDER": "development",
        "EMAIL_MAX_ATTEMPTS": "2",
        "EMAIL_RETRY_BACKOFF_SECONDS": "0",
        "EMAIL_VERIFICATION_TTL_MINUTES": "1440",
        "PASSWORD_RESET_TTL_MINUTES": "30",
        "FRONTEND_BASE_URL": "http://localhost:5173",
        # Tests that read playback links and evidence images keep the files and
        # turn deletion on only where it is under test.
        "DELETE_FILES_AFTER_ANALYSIS": "false",
    }
)

PASSWORD = "TestPassword#2026"
FIXTURES = ROOT / "datasets" / "fixtures"
FIXTURE_AUDIO = FIXTURES / "audio" / "real_speech.wav"
FIXTURE_AUDIO_LONG = FIXTURES / "audio" / "real_speech_long.wav"
FIXTURE_AUDIO_TTS = FIXTURES / "audio" / "synthetic_tts.wav"
FIXTURE_VIDEO_GENUINE = FIXTURES / "video" / "genuine_dev.mp4"
FIXTURE_VIDEO_MANIPULATED = FIXTURES / "video" / "manipulated_dev.mp4"
FIXTURE_IMAGE = FIXTURES / "video" / "astronaut.png"


def unique_code() -> str:
    """A random 4-character secret code for a fresh test account."""
    return uuid.uuid4().hex[:4].upper()


def unique_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}@example.com"


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def fresh_client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def set_role(user_id: int, role: str) -> None:
    from sqlalchemy import select

    from app.database.session import SessionLocal
    from app.models.entities import Role, User

    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        role_row = db.execute(select(Role).where(Role.name == role)).scalar_one()
        user.role_id = role_row.id
        user.role = role_row
        db.commit()
    finally:
        db.close()


def register_user(client, role: str = "ANALYST", prefix: str | None = None) -> dict:
    code = unique_code()
    response = client.post(
        "/api/v1/auth/code-register",
        json={"full_name": f"Test {role.title()}", "code": code, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    user_id = response.json()["user"]["id"]
    if role != "ANALYST":
        set_role(user_id, role)
    login = client.post("/api/v1/auth/code-login", json={"code": code, "password": PASSWORD})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {
        "id": user_id,
        "code": code,
        "email": login.json()["user"]["email"],
        "password": PASSWORD,
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
        "user": login.json()["user"],
    }


def upload_file(client, headers: dict, media_type: str, path: Path, filename: str | None = None):
    with open(path, "rb") as handle:
        return client.post(
            "/api/v1/media/upload",
            headers=headers,
            data={"media_type": media_type},
            files={"file": (filename or path.name, handle, "application/octet-stream")},
        )


def run_queued_job(client, headers: dict, job_pk: int) -> dict:
    from app.services.job_processor import process_job

    process_job(job_pk)
    response = client.get(f"/api/v1/analysis/{job_pk}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def submit_and_run(client, headers: dict, media_type: str, path: Path) -> tuple[dict, dict]:
    media_response = upload_file(client, headers, media_type, path)
    assert media_response.status_code == 201, media_response.text
    media = media_response.json()
    endpoint = "audio" if media_type == "AUDIO" else "video"
    queue = client.post(f"/api/v1/{endpoint}/analyze", headers=headers, json={"media_id": media["id"]})
    assert queue.status_code == 202, queue.text
    job = run_queued_job(client, headers, queue.json()["analysis_id"])
    return media, job
