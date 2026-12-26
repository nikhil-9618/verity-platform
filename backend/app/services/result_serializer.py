"""API serializers for media, jobs, independent results and evidence."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession

from app.core.config import settings
from app.core.security import create_file_token
from app.core.timeutil import iso
from app.models.entities import AnalysisJob, EvidenceItem, MediaFile, Report


def media_signed_url(media: MediaFile) -> str:
    token = create_file_token("media", media.id, media.owner_id)
    return f"{settings.API_V1_PREFIX}/media/{media.id}/content?token={token}"


def evidence_signed_url(item: EvidenceItem) -> str | None:
    if not item.artifact_path:
        return None
    token = create_file_token("evidence", item.id, item.owner_id)
    return f"{settings.API_V1_PREFIX}/evidence/{item.id}/content?token={token}"


def serialize_media(media: MediaFile, include_url: bool = True) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": media.id,
        "media_type": media.media_type,
        "original_filename": media.original_filename,
        "content_type": media.content_type,
        "extension": media.extension,
        "size_bytes": media.size_bytes,
        "sha256": media.sha256,
        "duration_seconds": media.duration_seconds,
        "sample_rate": media.sample_rate,
        "channels": media.channels,
        "width": media.width,
        "height": media.height,
        "fps": media.fps,
        "frame_count": media.frame_count,
        "created_at": iso(media.created_at),
        "expires_at": iso(media.expires_at),
    }
    if include_url:
        # A file removed after analysis has no path, so there is nothing to link to.
        payload["content_url"] = media_signed_url(media) if media.storage_path else None
        payload["content_url_expires_in_seconds"] = settings.MEDIA_URL_TTL_SECONDS
    return payload


def report_id_for_job(db: DBSession, job_id: int) -> str | None:
    report = db.execute(select(Report).where(Report.analysis_job_id == job_id)).scalar_one_or_none()
    return report.report_id if report else None


def serialize_evidence(item: EvidenceItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "job_id": item.job.job_id if item.job is not None else None,
        "media_type": item.media_type,
        "type": item.type,
        "label": item.label,
        "start_seconds": item.start_seconds,
        "end_seconds": item.end_seconds,
        "frame_index": item.frame_index,
        "score": item.score,
        "description": item.description,
        "metadata": item.metadata_json or {},
        "has_artifact": bool(item.artifact_path),
        "artifact_url": evidence_signed_url(item),
        "created_at": iso(item.created_at),
    }


def _job_evidence(db: DBSession, job_id: int) -> list[EvidenceItem]:
    return list(
        db.execute(select(EvidenceItem).where(EvidenceItem.job_id == job_id).order_by(EvidenceItem.id.asc())).scalars().all()
    )


def serialize_job_summary(db: DBSession, job: AnalysisJob, report_id: str | None = None) -> dict[str, Any]:
    result = job.audio_result if job.media_type == "AUDIO" else job.video_result
    classification = result.classification if (job.status == "COMPLETED" and result is not None) else None
    score = result.score if (job.status == "COMPLETED" and result is not None) else None
    return {
        "id": job.id,
        "job_id": job.job_id,
        "media_id": job.media_id,
        "media_type": job.media_type,
        "status": job.status,
        "original_filename": job.media.original_filename if job.media else None,
        "classification": classification,
        "score": score,
        "error_message": job.error_message,
        "queued_at": iso(job.queued_at),
        "started_at": iso(job.started_at),
        "completed_at": iso(job.completed_at),
        "processing_ms": job.processing_ms,
        "created_at": iso(job.created_at),
        "report_id": report_id if report_id is not None else report_id_for_job(db, job.id),
    }


def audio_result_payload(db: DBSession, job: AnalysisJob, include_evidence: bool = True) -> dict[str, Any] | None:
    result = job.audio_result
    if result is None:
        return None
    media = job.media
    payload: dict[str, Any] = {
        "job_id": job.job_id,
        "analysis_id": job.id,
        "media_type": "audio",
        "status": job.status,
        "media": serialize_media(media) if media else None,
        "report_id": report_id_for_job(db, job.id),
        "classification": result.classification,
        "score": result.score,
        "reason": result.reason,
        "score_interpretation": result.score_interpretation,
        "score_is_calibrated_probability": bool(result.score_is_calibrated_probability),
        "threshold_low": result.threshold_low,
        "threshold_high": result.threshold_high,
        "aggregation": result.aggregation,
        "model_version": result.model_version,
        "architecture": result.architecture,
        "model_status": result.model_status,
        "dataset": result.dataset,
        "dataset_kind": result.dataset_kind,
        "processing_ms": result.processing_ms,
        "duration_seconds": result.duration_seconds,
        "sample_rate": result.sample_rate,
        "original_sample_rate": result.original_sample_rate,
        "original_channels": result.original_channels,
        "decoder": result.decoder,
        "window_seconds": result.window_seconds,
        "hop_seconds": result.hop_seconds,
        "segments": result.segments or [],
        "suspicious_timestamps": result.suspicious_timestamps or [],
        "waveform": result.waveform or {},
        "spectrogram": result.spectrogram or {},
        "features": result.features or {},
        "flags": result.flags or [],
        "limitations": result.limitations or [],
    }
    if include_evidence:
        payload["evidence"] = [serialize_evidence(item) for item in _job_evidence(db, job.id)]
    return payload


def video_result_payload(db: DBSession, job: AnalysisJob, include_evidence: bool = True) -> dict[str, Any] | None:
    result = job.video_result
    if result is None:
        return None
    media = job.media
    timeline = result.timeline or []
    suspicious_frames = [
        e
        for e in timeline
        if isinstance(e, dict) and e.get("score") is not None and float(e["score"]) >= float(result.threshold_high)
    ]
    payload: dict[str, Any] = {
        "job_id": job.job_id,
        "analysis_id": job.id,
        "media_type": "video",
        "status": job.status,
        "media": serialize_media(media) if media else None,
        "report_id": report_id_for_job(db, job.id),
        "classification": result.classification,
        "score": result.score,
        "reason": result.reason,
        "score_interpretation": result.score_interpretation,
        "score_is_calibrated_probability": bool(result.score_is_calibrated_probability),
        "threshold_low": result.threshold_low,
        "threshold_high": result.threshold_high,
        "aggregation": result.aggregation,
        "model_version": result.model_version,
        "architecture": result.architecture,
        "model_status": result.model_status,
        "dataset": result.dataset,
        "dataset_kind": result.dataset_kind,
        "processing_ms": result.processing_ms,
        "video": result.video or {},
        "timeline": timeline,
        "frame_classifications": timeline,
        "suspicious_frames": suspicious_frames,
        "suspicious_timestamps": result.suspicious_timestamps or [],
        "temporal_consistency": result.temporal_consistency or {},
        "flags": result.flags or [],
        "limitations": result.limitations or [],
    }
    if include_evidence:
        payload["evidence"] = [serialize_evidence(item) for item in _job_evidence(db, job.id)]
    return payload


def serialize_job_detail(db: DBSession, job: AnalysisJob) -> dict[str, Any]:
    summary = serialize_job_summary(db, job)
    return {
        **summary,
        "media": serialize_media(job.media) if job.media else None,
        "audio_result": audio_result_payload(db, job) if job.status == "COMPLETED" else None,
        "video_result": video_result_payload(db, job) if job.status == "COMPLETED" else None,
        "limitations": (
            "Audio and video findings are stored and returned independently. No combined fake score is computed."
        ),
    }
