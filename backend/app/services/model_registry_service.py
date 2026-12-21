"""Synchronise filesystem model registry metadata into the database."""
from __future__ import annotations

import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session as DBSession

from app.core.config import settings
from app.core.security import shasum_file
from app.core.timeutil import iso
from app.models.entities import ModelVersion
from ml.shared.model_registry.registry import registry_summary

_SYNC_LOCK = threading.Lock()
_SYNC_ADVISORY_KEY = 751934


@lru_cache(maxsize=16)
def _file_checksum(path: str, mtime_ns: int, size: int) -> str:
    del mtime_ns, size
    return shasum_file(path)


def _checksum(path: str) -> str | None:
    p = Path(path)
    try:
        stat = p.stat()
        return _file_checksum(str(p), stat.st_mtime_ns, stat.st_size) if p.is_file() else None
    except OSError:
        return None


def sync_model_versions(db: DBSession) -> list[ModelVersion]:
    summary = registry_summary(str(settings.model_artifact_root))
    defaults = {"audio": settings.AUDIO_MODEL_ARCH, "video": settings.VIDEO_MODEL_ARCH}
    with _SYNC_LOCK:
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _SYNC_ADVISORY_KEY})
        try:
            for media_type in ("audio", "video"):
                for entry in summary[media_type]:
                    if not entry.get("model_version"):
                        continue
                    arch = entry["architecture"]
                    version = str(entry["model_version"])
                    existing = db.execute(
                        select(ModelVersion).where(
                            ModelVersion.media_type == media_type,
                            ModelVersion.architecture == arch,
                            ModelVersion.version == version,
                        )
                    ).scalar_one_or_none()
                    is_default = defaults[media_type] == arch
                    if existing is None:
                        existing = ModelVersion(media_type=media_type, architecture=arch, version=version, status=entry.get("status", "UNKNOWN"))
                        db.add(existing)
                    existing.status = entry.get("status", "UNKNOWN")
                    existing.weights_path = str(settings.model_artifact_root / "audio" / f"audio_{arch}.pt") if media_type == "audio" else str(settings.model_artifact_root / "video" / f"video_{arch}.pt")
                    existing.metadata_path = existing.weights_path.replace(".pt", ".metadata.json")
                    existing.checksum_sha256 = _checksum(existing.weights_path)
                    existing.is_default = is_default
                    existing.metadata_json = entry
            db.commit()
        except Exception:
            db.rollback()
            raise
        return list(db.execute(select(ModelVersion).order_by(ModelVersion.media_type, ModelVersion.architecture)).scalars().all())


def serialize_model_version(row: ModelVersion) -> dict[str, Any]:
    return {
        "id": row.id,
        "media_type": row.media_type,
        "architecture": row.architecture,
        "version": row.version,
        "status": row.status,
        "is_default": row.is_default,
        "checksum_sha256": row.checksum_sha256,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
    }


def _runtime_summary() -> dict[str, Any]:
    """Report the inference runtime that actually serves analysis."""
    from app.services.job_processor import audio_architecture_for, get_inference_runtime, video_architecture_for

    runtime = get_inference_runtime()
    return {
        "runtime": runtime,
        "requested": settings.INFERENCE_RUNTIME,
        "audio_architecture": audio_architecture_for(runtime),
        "video_architecture": video_architecture_for(runtime),
        "note": (
            "The onnx runtime uses exported ONNX graphs and does not load PyTorch. "
            "The torch runtime loads the PyTorch checkpoints."
        ),
    }


def models_payload(db: DBSession) -> dict[str, Any]:
    rows = sync_model_versions(db)
    payload = registry_summary(str(settings.model_artifact_root))
    inference = _runtime_summary()
    payload["inference"] = inference
    payload["defaults"] = {"audio": inference["audio_architecture"], "video": inference["video_architecture"]}
    payload["database_records"] = [serialize_model_version(r) for r in rows]
    payload["separation_policy"] = (
        "Audio and video are independent pipelines with separate checkpoints, thresholds and results. "
        "No component computes a merged fake score."
    )
    return payload
