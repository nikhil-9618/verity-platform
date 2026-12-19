#!/usr/bin/env python3
"""Check that the local installation has what it needs to run real inference.

Read-only: does not modify the database or storage. Exit code 0 when every
check passes, 1 otherwise.

Usage:
  .venv/bin/python scripts/verify_installation.py
"""
from __future__ import annotations

import importlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT / "backend"), str(ROOT)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))
    if not ok:
        FAILURES.append(name)


def main() -> int:
    print("Deepfake Verification Platform - installation check")
    check("Python >= 3.11", sys.version_info >= (3, 11), sys.version.split()[0])

    for module in ("fastapi", "sqlalchemy", "alembic", "pydantic", "jwt", "argon2", "celery", "redis", "numpy", "librosa", "soundfile", "cv2", "torch", "torchaudio", "torchvision", "reportlab", "imageio_ffmpeg", "psycopg"):
        try:
            importlib.import_module(module)
            check(f"import {module}", True)
        except Exception as exc:  # noqa: BLE001
            check(f"import {module}", False, str(exc))

    for rel in (
        "backend/app/main.py",
        "frontend/package.json",
        "frontend/dist/index.html",
        "backend/alembic.ini",
        "scripts/prepare_dev_audio_corpus.py",
        "scripts/prepare_dev_video_corpus.py",
        "ml/shared/datasets/prepare.py",
        "ml/shared/evaluation/benchmark.py",
        "docs/BENCHMARK_PROTOCOL.md",
    ):
        check(f"file {rel}", (ROOT / rel).is_file())

    for media_type, arch, expected_status in (
        ("audio", "aasist", "PRETRAINED_ASVSPOOF2019_LA_LOCAL_CALIBRATION"),
        ("audio", "cnn_logmel", "DEVELOPMENT_CALIBRATION_ONLY"),
        ("video", "xception", "DEVELOPMENT_CALIBRATION_ONLY"),
    ):
        meta_path = ROOT / "ml" / "artifacts" / media_type / f"{media_type}_{arch}.metadata.json"
        weight_path = ROOT / "ml" / "artifacts" / media_type / f"{media_type}_{arch}.pt"
        check(f"{media_type}/{arch} weights present", weight_path.is_file(), str(weight_path.relative_to(ROOT)))
        if not meta_path.is_file():
            check(f"{media_type}/{arch} metadata present", False, str(meta_path.relative_to(ROOT)))
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        check(f"{media_type}/{arch} metadata status", meta.get("status") == expected_status, str(meta.get("status")))
        low, high = meta.get("threshold_low"), meta.get("threshold_high")
        check(f"{media_type}/{arch} calibrated thresholds", isinstance(low, (int, float)) and isinstance(high, (int, float)) and 0 <= low <= high <= 1, f"low={low} high={high}")
        check(f"{media_type}/{arch} limitations declared", bool(meta.get("limitations")))

    # Storage root must be writable (probe file is removed immediately).
    try:
        from app.core.config import settings

        root = settings.storage_root
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root, prefix=".write_probe_", delete=True):
            pass
        check("storage root writable", True, str(root))
    except Exception as exc:  # noqa: BLE001
        check("storage root writable", False, str(exc))
        settings = None

    # Database reachable and expected tables exist.
    try:
        from sqlalchemy import inspect, text

        from app.database.session import engine

        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        tables = set(inspect(engine).get_table_names())
        expected = {"users", "roles", "media_files", "analysis_jobs", "audio_results", "video_results", "evidence_items", "trusted_identities", "verification_sessions", "verification_events", "reports", "model_versions", "refresh_tokens", "audit_logs"}
        missing = sorted(expected - tables)
        check("database reachable", True, engine.url.render_as_string(hide_password=True))
        check("database schema tables present", not missing, "missing: " + ", ".join(missing) if missing else f"{len(tables)} tables")
        if not missing and "alembic_version" in tables:
            with engine.connect() as conn:
                version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            check("alembic revision recorded", True, str(version))
    except Exception as exc:  # noqa: BLE001
        check("database reachable", False, str(exc))

    try:
        import imageio_ffmpeg

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        check("ffmpeg binary available", Path(ffmpeg).is_file(), ffmpeg)
    except Exception as exc:  # noqa: BLE001
        check("ffmpeg binary available", False, str(exc))

    if settings is not None:
        if settings.is_production:
            try:
                settings.validate_runtime()
                check("production runtime configuration", True)
            except RuntimeError as exc:
                check("production runtime configuration", False, str(exc))
        else:
            print(f"[INFO] environment={settings.ENVIRONMENT}; production secret/database checks are skipped")

    if FAILURES:
        print(f"\n{len(FAILURES)} check(s) failed: {', '.join(FAILURES)}")
        return 1
    print("\nAll installation checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
