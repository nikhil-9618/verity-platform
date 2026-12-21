"""Live end-to-end check against a deployed backend.

Registers a fresh user, uploads one audio and one video fixture, runs analysis,
polls to completion and prints the separate audio/video results plus the
analysis history. Exit code is non-zero if any step fails.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
import uuid

API = os.environ.get("LIVE_API", "https://verity-platform-api.onrender.com").rstrip("/")
BASE = f"{API}/api/v1"


def call(method: str, path: str, token: str | None = None, body=None, timeout=120):
    url = f"{BASE}{path}"
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        return resp.status, (json.loads(raw) if raw else None)


def upload(token: str, media_type: str, path: str):
    boundary = "----live" + uuid.uuid4().hex
    name = os.path.basename(path)
    with open(path, "rb") as fh:
        content = fh.read()
    parts = []
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"media_type\"\r\n\r\n{media_type}\r\n".encode())
    parts.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
    )
    parts.append(content)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    data = b"".join(parts)
    req = urllib.request.Request(
        f"{BASE}/media/upload",
        data=data,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return resp.status, json.loads(resp.read())


def poll(token: str, analysis_id: int, timeout=240):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        status, detail = call("GET", f"/analysis/{analysis_id}", token)
        last = detail
        state = detail.get("status")
        if state in ("COMPLETED", "FAILED"):
            return detail
        time.sleep(5)
    return last


def main() -> int:
    email = f"live-check-{int(time.time())}@example.com"
    status, _ = call("POST", "/auth/register", body={"full_name": "Live Check", "email": email, "password": "Str0ngPass!2026!"})
    print("register", status)
    status, login = call("POST", "/auth/login", body={"email": email, "password": "Str0ngPass!2026!"})
    print("login", status)
    token = login["access_token"]

    fixtures = [
        ("AUDIO", "datasets/fixtures/audio/real_speech.wav"),
        ("AUDIO", "datasets/fixtures/audio/synthetic_tts.wav"),
        ("VIDEO", "datasets/fixtures/video/genuine_dev.mp4"),
        ("VIDEO", "datasets/fixtures/video/manipulated_dev.mp4"),
    ]
    failures = 0
    for media_type, path in fixtures:
        try:
            ustatus, media = upload(token, media_type, path)
            print(f"upload {media_type} {path}: {ustatus} media_id={media.get('id')} dur={media.get('duration_seconds')}")
            endpoint = "/audio/analyze" if media_type == "AUDIO" else "/video/analyze"
            astatus, job = call("POST", endpoint, token, body={"media_id": media["id"]})
            print(f"  analyze {astatus} job={job.get('job_id')} analysis_id={job.get('analysis_id')}")
            detail = poll(token, job["analysis_id"])
            print(f"  status={detail.get('status')} error={detail.get('error_message')}")
            result = detail.get("audio_result") or detail.get("video_result")
            if detail.get("status") != "COMPLETED" or not result:
                failures += 1
                print("  RESULT MISSING")
            else:
                print(
                    f"  RESULT classification={result.get('classification')} "
                    f"score={result.get('score')} "
                    f"thresholds={result.get('threshold_low')}/{result.get('threshold_high')} "
                    f"model={result.get('model_version')} status={result.get('model_status')}"
                )
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"  ERROR {media_type} {path}: {exc}")

    status, hist = call("GET", "/analysis/history?limit=20", token)
    print("history", status, "total=", (hist or {}).get("total"))
    status, models = call("GET", "/models", token)
    if status == 200:
        for kind in ("audio", "video"):
            for info in models.get(kind, []):
                print(
                    f"model {kind}/{info.get('architecture')} weights_present={info.get('weights_present')} "
                    f"status={info.get('status')} version={info.get('model_version')}"
                )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
