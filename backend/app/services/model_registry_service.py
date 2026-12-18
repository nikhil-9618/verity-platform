"""Synchronise filesystem model registry metadata into the database."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from app.core.config import settings
from app.core.security import shasum_file
from app.core.timeutil import iso, utcnow
from app.models.entities import ModelVersion
from ml.shared.model_registry.registry import registry_summary


def _checksum(path) -> str | None:
    from pathlib import Path

    p = Path(path)
    try:
        return shasum_file(p) if p.is_file() else None
    except OSError:
        return None


def sync_model_versions(db: DBSession) -> list[ModelVersion]:
    summary = registry_summary(str(settings.model_artifact_root))
    defaults = {"audio": settings.AUDIO_MODEL_ARCH, "video": settings.VIDEO_MODEL_ARCH}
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


def models_payload(db: DBSession) -> dict[str, Any]:
    rows = sync_model_versions(db)
    payload = registry_summary(str(settings.model_artifact_root))
    payload["defaults"] = {"audio": settings.AUDIO_MODEL_ARCH, "video": settings.VIDEO_MODEL_ARCH}
    payload["database_records"] = [serialize_model_version(r) for r in rows]
    payload["separation_policy"] = (
        "Audio and video are independent pipelines with separate checkpoints, thresholds and results. "
        "No component computes a merged fake score."
    )
    return payload
