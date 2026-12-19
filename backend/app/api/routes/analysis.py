"""Independent audio/video analysis job routes and analysis history."""
from __future__ import annotations

from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session as DBSession, aliased

from app.api.deps import client_meta, get_current_user, require_analyst
from app.core.config import settings
from app.core.timeutil import utcnow
from app.database.session import get_db
from app.models.entities import AnalysisJob, AudioResult, MediaFile, Report, User, VideoResult
from app.schemas.analysis import AnalyzeRequest
from app.security.rate_limit import enforce_rate_limit
from app.services.audit import write_audit
from app.services.job_runner import dispatch_job
from app.services.result_serializer import (
    audio_result_payload,
    serialize_evidence,
    serialize_job_detail,
    serialize_job_summary,
    video_result_payload,
)

router = APIRouter(tags=["analysis"])


def _owned_job(db: DBSession, user: User, job_id: int) -> AnalysisJob:
    job = db.get(AnalysisJob, job_id)
    if job is None or job.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis job not found")
    return job


def _create_job(request: Request, media_id: int, expected_type: str, user: User, db: DBSession) -> dict:
    enforce_rate_limit(request, "analyze")
    media = db.get(MediaFile, media_id)
    if media is None or media.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    if media.media_type != expected_type:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Media type is {media.media_type}; use the {media.media_type.lower()} analysis endpoint.",
        )
    job = AnalysisJob(owner_id=user.id, media_id=media.id, media_type=expected_type, status="QUEUED", queued_at=utcnow())
    db.add(job)
    db.flush()
    ip, ua = client_meta(request)
    write_audit(
        db,
        "analysis.requested",
        "analysis_job",
        job.job_id,
        user.id,
        {"media_id": media.id, "media_type": expected_type, "model": settings.AUDIO_MODEL_ARCH if expected_type == "AUDIO" else settings.VIDEO_MODEL_ARCH},
        ip,
        ua,
    )
    db.commit()
    try:
        dispatch_job(job.id)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Background queue is unavailable. The job was not started.") from exc
    db.refresh(job)
    return {
        "job_id": job.job_id,
        "analysis_id": job.id,
        "status": job.status,
        "media_type": job.media_type,
        "message": "Analysis has been scheduled." if job.status == "QUEUED" else "Analysis could not be scheduled.",
    }


@router.post("/audio/analyze", status_code=status.HTTP_202_ACCEPTED)
def analyze_audio(payload: AnalyzeRequest, request: Request, user: User = Depends(require_analyst), db: DBSession = Depends(get_db)):
    return _create_job(request, payload.media_id, "AUDIO", user, db)


@router.post("/video/analyze", status_code=status.HTTP_202_ACCEPTED)
def analyze_video(payload: AnalyzeRequest, request: Request, user: User = Depends(require_analyst), db: DBSession = Depends(get_db)):
    return _create_job(request, payload.media_id, "VIDEO", user, db)


def _result_response(db: DBSession, user: User, job_id: int, expected_type: str, endpoint: str) -> dict:
    job = _owned_job(db, user, job_id)
    if job.media_type != expected_type:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"This is not an {expected_type} job")
    if job.status == "FAILED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Analysis failed: {job.error_message or 'unknown error'}")
    if job.status != "COMPLETED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Analysis is {job.status}. Poll /analysis/{job.id} for status.")
    payload = audio_result_payload(db, job) if expected_type == "AUDIO" else video_result_payload(db, job)
    if payload is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Result record is missing")
    write_audit(db, f"{endpoint}.result_viewed", "analysis_job", job.job_id, user.id, {"result_id": payload.get("analysis_id")}, None, None)
    db.commit()
    return payload


@router.get("/audio/{job_id}/result")
def get_audio_result(job_id: int, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    return _result_response(db, user, job_id, "AUDIO", "audio")


@router.get("/audio/{job_id}/evidence")
def get_audio_evidence(job_id: int, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    job = _owned_job(db, user, job_id)
    if job.media_type != "AUDIO":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This is not an audio job")
    items = [serialize_evidence(i) for i in job.evidence_items]
    return {"job_id": job.job_id, "media_type": "AUDIO", "evidence": items, "count": len(items)}


@router.get("/video/{job_id}/result")
def get_video_result(job_id: int, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    return _result_response(db, user, job_id, "VIDEO", "video")


@router.get("/video/{job_id}/evidence")
def get_video_evidence(job_id: int, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    job = _owned_job(db, user, job_id)
    if job.media_type != "VIDEO":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This is not a video job")
    items = [serialize_evidence(i) for i in job.evidence_items]
    return {"job_id": job.job_id, "media_type": "VIDEO", "evidence": items, "count": len(items)}


@router.get("/analysis/summary")
def analysis_summary(user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    base = select(AnalysisJob).where(AnalysisJob.owner_id == user.id)
    jobs = db.execute(base).scalars().all()
    total = len(jobs)
    by_type = {"AUDIO": 0, "VIDEO": 0}
    by_status: dict[str, int] = {}
    audio_classes = {"GENUINE": 0, "SUSPICIOUS": 0, "INCONCLUSIVE": 0, "ERROR": 0}
    video_classes = {"GENUINE": 0, "SUSPICIOUS": 0, "INCONCLUSIVE": 0, "ERROR": 0}
    processing_times: list[float] = []
    for job in jobs:
        by_type[job.media_type] = by_type.get(job.media_type, 0) + 1
        by_status[job.status] = by_status.get(job.status, 0) + 1
        if job.processing_ms is not None:
            processing_times.append(float(job.processing_ms))
        if job.status == "COMPLETED":
            result = job.audio_result if job.media_type == "AUDIO" else job.video_result
            if result is not None:
                target = audio_classes if job.media_type == "AUDIO" else video_classes
                target[result.classification] = target.get(result.classification, 0) + 1
    recent_jobs = db.execute(base.order_by(AnalysisJob.id.desc()).limit(6)).scalars().all()
    recent = [serialize_job_summary(db, j) for j in recent_jobs]
    return {
        "total_analyses": total,
        "by_media_type": by_type,
        "by_status": by_status,
        "audio_classifications": audio_classes,
        "video_classifications": video_classes,
        "suspicious_findings": {
            "audio": audio_classes["SUSPICIOUS"],
            "video": video_classes["SUSPICIOUS"],
            "note": "Separate counts. Audio and video classifications are never merged into one score.",
        },
        "processing": {
            "average_ms": round(sum(processing_times) / len(processing_times), 2) if processing_times else None,
            "completed_with_timing": len(processing_times),
        },
        "recent": recent,
        "defaults": {"audio_model": settings.AUDIO_MODEL_ARCH, "video_model": settings.VIDEO_MODEL_ARCH},
    }


@router.get("/analysis/history")
def analysis_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    media_type: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    classification: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    has_report: bool | None = None,
    user: User = Depends(get_current_user),
    db: DBSession = Depends(get_db),
):
    aq = aliased(AudioResult)
    vq = aliased(VideoResult)
    stmt = (
        select(AnalysisJob)
        .outerjoin(aq, aq.job_id == AnalysisJob.id)
        .outerjoin(vq, vq.job_id == AnalysisJob.id)
        .where(AnalysisJob.owner_id == user.id)
    )
    if media_type:
        mt = media_type.strip().upper()
        if mt not in ("AUDIO", "VIDEO"):
            raise HTTPException(status_code=422, detail="media_type must be AUDIO or VIDEO")
        stmt = stmt.where(AnalysisJob.media_type == mt)
    if status_filter:
        st = status_filter.strip().upper()
        if st not in ("QUEUED", "RUNNING", "COMPLETED", "FAILED"):
            raise HTTPException(status_code=422, detail="Invalid status filter")
        stmt = stmt.where(AnalysisJob.status == st)
    class_expr = case((AnalysisJob.media_type == "AUDIO", aq.classification), else_=vq.classification)
    if classification:
        cl = classification.strip().upper()
        if cl not in ("GENUINE", "SUSPICIOUS", "INCONCLUSIVE", "ERROR"):
            raise HTTPException(status_code=422, detail="Invalid classification filter")
        stmt = stmt.where(class_expr == cl)
    if date_from:
        stmt = stmt.where(AnalysisJob.created_at >= datetime.combine(date_from, time.min, tzinfo=timezone.utc))
    if date_to:
        stmt = stmt.where(AnalysisJob.created_at <= datetime.combine(date_to, time.max, tzinfo=timezone.utc))
    if has_report is not None:
        report_exists = select(Report.id).where(Report.analysis_job_id == AnalysisJob.id).exists()
        stmt = stmt.where(report_exists if has_report else ~report_exists)
    total = int(db.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one())
    jobs = db.execute(stmt.order_by(AnalysisJob.id.desc()).limit(limit).offset(offset)).scalars().all()
    return {"items": [serialize_job_summary(db, j) for j in jobs], "total": total, "limit": limit, "offset": offset}


@router.get("/analysis/{job_id}")
def get_analysis(job_id: int, user: User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    job = _owned_job(db, user, job_id)
    return serialize_job_detail(db, job)
