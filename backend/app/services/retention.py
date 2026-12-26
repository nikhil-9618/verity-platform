"""Retention policy: delete expired media and its private evidence files."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from app.core.timeutil import utcnow
from app.database.session import SessionLocal
from app.models.entities import AnalysisJob, MediaFile
from app.services.audit import write_audit
from app.services.storage import get_storage

logger = logging.getLogger(__name__)


def expire_old_media(db: DBSession | None = None) -> int:
    owns_session = db is None
    db = db or SessionLocal()
    removed = 0
    storage = get_storage()
    try:
        now = utcnow()
        media_items = db.execute(select(MediaFile).where(MediaFile.expires_at.is_not(None))).scalars().all()
        for media in media_items:
            expires = media.expires_at
            if expires is not None and expires.tzinfo is None:
                expires = expires.replace(tzinfo=now.tzinfo)
            if expires is None or expires > now:
                continue
            jobs = db.execute(select(AnalysisJob).where(AnalysisJob.media_id == media.id)).scalars().all()
            if any(j.status in ("QUEUED", "RUNNING") for j in jobs):
                continue
            for job in jobs:
                write_audit(
                    db,
                    "media.deleted_retention",
                    "media_file",
                    media.id,
                    media.owner_id,
                    {"job_id": job.job_id, "original_filename": media.original_filename},
                )
                storage.delete_evidence_dir(job.job_id, db)
            storage.delete_file(media.storage_path, db)
            db.delete(media)
            removed += 1

        # Drop durable copies that no media record or job refers to, so the
        # storage_objects table cannot hold files after their records are gone.
        db.flush()
        media_keys = set(db.execute(select(MediaFile.storage_path)).scalars().all())
        job_ids = db.execute(select(AnalysisJob.id)).scalars().all()
        evidence_prefixes = [f"evidence/JOB-{job_pk:04d}/" for job_pk in job_ids]
        pruned = storage.prune_orphans(media_keys, evidence_prefixes, db)
        if pruned:
            logger.info("Retention removed %s stored objects with no record", pruned)

        if owns_session:
            db.commit()
        else:
            db.flush()
        return removed
    except Exception:
        if owns_session:
            db.rollback()
        raise
    finally:
        if owns_session:
            db.close()
