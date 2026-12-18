"""Evidence-based forensic report assembly.

Reports preserve independent audio findings, independent video findings,
identity verification results and evidence references. They never contain a
merged audio+video fake score.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DBSession

from app.core.timeutil import iso, utcnow
from app.models.entities import AnalysisJob, AudioResult, EvidenceItem, Report, VerificationEvent, VerificationSession, VideoResult
from app.services.communication_rules import VERIFICATION_LIMITATIONS
from app.services.result_serializer import report_id_for_job
from app.services.verification_service import serialize_event, session_detail

REPORT_DISCLAIMER = (
    "This report records model outputs, extracted evidence and user verification events. It is not proof of "
    "manipulation, identity fraud or authorization. Development calibration models are not validated for real-world "
    "operational decisions. Audio and video findings are independent and are never merged into one score."
)


def _evidence_refs(db: DBSession, job_id: int) -> list[dict[str, Any]]:
    items = db.execute(select(EvidenceItem).where(EvidenceItem.job_id == job_id).order_by(EvidenceItem.id.asc())).scalars().all()
    return [
        {
            "id": i.id,
            "type": i.type,
            "label": i.label,
            "start_seconds": i.start_seconds,
            "end_seconds": i.end_seconds,
            "frame_index": i.frame_index,
            "score": i.score,
            "description": i.description,
            "has_artifact": bool(i.artifact_path),
        }
        for i in items
    ]


def _model_information(media_type: str, result: AudioResult | VideoResult) -> dict[str, Any]:
    return {
        "media_type": media_type,
        "architecture": result.architecture,
        "model_version": result.model_version,
        "model_status": result.model_status,
        "dataset": result.dataset,
        "dataset_kind": result.dataset_kind,
        "score_is_calibrated_probability": bool(result.score_is_calibrated_probability),
        "threshold_low": result.threshold_low,
        "threshold_high": result.threshold_high,
        "processing_ms": result.processing_ms,
    }


def _audio_findings(db: DBSession, job: AnalysisJob) -> dict[str, Any] | None:
    r = job.audio_result
    if r is None:
        return None
    return {
        "job_id": job.job_id,
        "classification": r.classification,
        "score": r.score,
        "score_interpretation": r.score_interpretation,
        "score_is_calibrated_probability": bool(r.score_is_calibrated_probability),
        "threshold_low": r.threshold_low,
        "threshold_high": r.threshold_high,
        "aggregation": r.aggregation,
        "duration_seconds": r.duration_seconds,
        "window_seconds": r.window_seconds,
        "hop_seconds": r.hop_seconds,
        "reason": r.reason,
        "segments": r.segments or [],
        "suspicious_timestamps": r.suspicious_timestamps or [],
        "evidence": _evidence_refs(db, job.id),
        "flags": r.flags or [],
        "limitations": r.limitations or [],
        "model_information": _model_information("audio", r),
    }


def _video_findings(db: DBSession, job: AnalysisJob) -> dict[str, Any] | None:
    r = job.video_result
    if r is None:
        return None
    timeline = r.timeline or []
    high = float(r.threshold_high)
    suspicious_frames = [
        e for e in timeline if isinstance(e, dict) and e.get("score") is not None and float(e["score"]) >= high
    ]
    temporal = dict(r.temporal_consistency or {})
    return {
        "job_id": job.job_id,
        "classification": r.classification,
        "score": r.score,
        "score_interpretation": r.score_interpretation,
        "score_is_calibrated_probability": bool(r.score_is_calibrated_probability),
        "threshold_low": r.threshold_low,
        "threshold_high": r.threshold_high,
        "aggregation": r.aggregation,
        "video": r.video or {},
        "reason": r.reason,
        "timeline": timeline,
        "frame_classifications": timeline,
        "suspicious_frames": suspicious_frames,
        "suspicious_timestamps": r.suspicious_timestamps or [],
        "temporal_consistency": temporal,
        "evidence": _evidence_refs(db, job.id),
        "flags": r.flags or [],
        "limitations": r.limitations or [],
        "model_information": _model_information("video", r),
    }


def _media_ref(job: AnalysisJob | None) -> dict[str, Any] | None:
    if job is None or job.media is None:
        return None
    m = job.media
    return {
        "id": m.id,
        "media_type": m.media_type,
        "original_filename": m.original_filename,
        "content_type": m.content_type,
        "size_bytes": m.size_bytes,
        "sha256": m.sha256,
        "duration_seconds": m.duration_seconds,
        "created_at": iso(m.created_at),
        "retention_expires_at": iso(m.expires_at),
    }


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def build_report_snapshot(db: DBSession, report: Report) -> dict[str, Any]:
    now = iso(utcnow())
    snapshot: dict[str, Any] = {
        "id": report.id,
        "report_id": report.report_id,
        "kind": report.kind,
        "title": report.title,
        "created_at": iso(report.created_at),
        "generated_at": now,
        "disclaimer": REPORT_DISCLAIMER,
        "analysis": None,
        "verification": None,
        "audio_findings": None,
        "video_findings": None,
        "media_findings": {"audio": "NOT_AVAILABLE", "video": "NOT_AVAILABLE"},
        "evidence_references": [],
        "model_information": [],
        "limitations": [REPORT_DISCLAIMER],
        "linked_verification_sessions": [],
    }
    limitations: list[str] = [REPORT_DISCLAIMER]
    models: list[dict[str, Any]] = []
    evidence_refs: list[dict[str, Any]] = []

    if report.kind == "ANALYSIS" and report.analysis_job_id:
        job = db.get(AnalysisJob, report.analysis_job_id)
        if job is not None and job.owner_id == report.owner_id:
            audio = _audio_findings(db, job) if job.media_type == "AUDIO" else None
            video = _video_findings(db, job) if job.media_type == "VIDEO" else None
            snapshot["analysis"] = {
                "id": job.id,
                "job_id": job.job_id,
                "media_type": job.media_type,
                "status": job.status,
                "error_message": job.error_message,
                "processing_ms": job.processing_ms,
                "queued_at": iso(job.queued_at),
                "started_at": iso(job.started_at),
                "completed_at": iso(job.completed_at),
                "media": _media_ref(job),
            }
            snapshot["audio_findings"] = audio
            snapshot["video_findings"] = video
            snapshot["media_findings"] = {
                "audio": audio["classification"] if audio else "NOT_AVAILABLE",
                "video": video["classification"] if video else "NOT_AVAILABLE",
            }
            evidence_refs = _evidence_refs(db, job.id)
            for findings in (audio, video):
                if findings:
                    limitations.extend(findings.get("limitations", []))
                    models.append(findings["model_information"])
            sessions = db.execute(
                select(VerificationSession).where(
                    VerificationSession.owner_id == report.owner_id,
                    or_(VerificationSession.audio_job_id == job.id, VerificationSession.video_job_id == job.id),
                ).order_by(VerificationSession.id.desc())
            ).scalars().all()
            snapshot["linked_verification_sessions"] = [
                {
                    "session_id": s.session_id,
                    "claimed_identity": s.claimed_identity,
                    "verification_method": s.verification_method,
                    "status": s.status,
                    "report_id": next((r.report_id for r in s.reports), None),
                }
                for s in sessions
            ]
        else:
            limitations.append("The analysis job linked to this report is no longer available.")

    elif report.kind == "VERIFICATION" and report.verification_session_id:
        session = db.get(VerificationSession, report.verification_session_id)
        if session is not None and session.owner_id == report.owner_id:
            detail = session_detail(db, session)
            audio_job = db.get(AnalysisJob, session.audio_job_id) if session.audio_job_id else None
            video_job = db.get(AnalysisJob, session.video_job_id) if session.video_job_id else None
            if audio_job is not None and (audio_job.owner_id != report.owner_id or audio_job.media_type != "AUDIO" or audio_job.status != "COMPLETED"):
                audio_job = None
            if video_job is not None and (video_job.owner_id != report.owner_id or video_job.media_type != "VIDEO" or video_job.status != "COMPLETED"):
                video_job = None
            audio = _audio_findings(db, audio_job) if audio_job else None
            video = _video_findings(db, video_job) if video_job else None
            snapshot["audio_findings"] = audio
            snapshot["video_findings"] = video
            snapshot["media_findings"] = {
                "audio": audio["classification"] if audio else "NOT_AVAILABLE",
                "video": video["classification"] if video else "NOT_AVAILABLE",
            }
            snapshot["verification"] = {
                "session_id": session.session_id,
                "status": session.status,
                "identity_status": session.status,
                "claimed_identity": session.claimed_identity,
                "channel": session.channel,
                "request_text": session.request_text,
                "verification_method": session.verification_method,
                "verification_method_label": detail["verification_method_label"],
                "trusted_identity": detail["trusted_identity"],
                "verified_at": iso(session.verified_at),
                "verification_note": session.verification_note,
                "request_indicators": detail["request_indicators"],
                "indicator_details": detail["indicator_details"],
                "recommended_action": detail["recommended_action"],
                "events": detail["events"],
                "expires_at": detail["expires_at"],
                "linked_audio_job_id": audio_job.job_id if audio_job else None,
                "linked_video_job_id": video_job.job_id if video_job else None,
            }
            for j in (audio_job, video_job):
                if j is not None:
                    evidence_refs.extend({**e, "job_id": j.job_id} for e in _evidence_refs(db, j.id))
            for findings in (audio, video):
                if findings:
                    limitations.extend(findings.get("limitations", []))
                    models.append(findings["model_information"])
            limitations.extend(VERIFICATION_LIMITATIONS)
        else:
            limitations.append("The verification session linked to this report is no longer available.")

    snapshot["evidence_references"] = evidence_refs
    snapshot["model_information"] = models
    snapshot["limitations"] = _dedupe(limitations)
    return snapshot


def load_report_snapshot(db: DBSession, report: Report, persist: bool = True) -> dict[str, Any]:
    snapshot = build_report_snapshot(db, report)
    if persist:
        report.content = snapshot
        db.commit()
        db.refresh(report)
    return snapshot
