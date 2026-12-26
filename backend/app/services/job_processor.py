"""Background processing of independent audio and video analysis jobs."""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.core.timeutil import utcnow
from app.database.session import SessionLocal
from app.models.entities import AnalysisJob, AudioResult, EvidenceItem, MediaFile, Report, VideoResult
from app.services.audit import write_audit
from app.services.storage import StorageError, get_storage
from ml.shared.inference.common import ModelNotAvailable

logger = logging.getLogger("app.jobs")


@lru_cache(maxsize=4)
def get_audio_detector(architecture: str, runtime: str = "torch"):
    root = str(settings.model_artifact_root)
    if runtime == "onnx":
        from ml.audio.inference_onnx import OnnxAudioDetector

        return OnnxAudioDetector(architecture=architecture, artifact_root=root)
    from ml.audio.inference import AudioDetector

    return AudioDetector(architecture=architecture, artifact_root=root)


@lru_cache(maxsize=4)
def get_video_detector(architecture: str, runtime: str = "torch"):
    root = str(settings.model_artifact_root)
    if runtime == "onnx":
        from ml.video.inference_onnx import OnnxVideoDetector

        return OnnxVideoDetector(architecture=architecture, artifact_root=root)
    from ml.video.inference import VideoDetector

    return VideoDetector(architecture=architecture, artifact_root=root)


@lru_cache(maxsize=1)
def get_inference_runtime() -> str:
    """Runtime the configured settings select (onnx or torch)."""
    from ml.runtime.onnx_runtime import resolve_inference_runtime

    return resolve_inference_runtime(settings.INFERENCE_RUNTIME)


def audio_architecture_for(runtime: str) -> str:
    from ml.runtime.onnx_runtime import effective_audio_architecture

    return effective_audio_architecture(settings.AUDIO_MODEL_ARCH, runtime)


def video_architecture_for(runtime: str) -> str:
    from ml.runtime.onnx_runtime import effective_video_architecture

    return effective_video_architecture(settings.VIDEO_MODEL_ARCH, runtime)


def _ensure_analysis_report(db, job: AnalysisJob) -> Report:
    report = db.execute(select(Report).where(Report.analysis_job_id == job.id)).scalar_one_or_none()
    if report is None:
        name = job.media.original_filename if job.media else f"job {job.job_id}"
        report = Report(
            owner_id=job.owner_id,
            kind="ANALYSIS",
            title=f"{job.media_type.title()} forensic report - {name}",
            analysis_job_id=job.id,
            content={},
        )
        db.add(report)
        db.flush()
    return report


def _artifact_path(evidence_rel: str, relative_name: str) -> str:
    clean = relative_name.replace("\\", "/").split("/")[-1]
    return f"{evidence_rel}/{clean}"


def _persist_audio(db, job: AnalysisJob, payload: dict[str, Any], evidence_rel: str) -> None:
    result = AudioResult(
        job_id=job.id,
        classification=payload["classification"],
        score=payload.get("score"),
        reason=payload.get("reason", ""),
        score_interpretation=payload.get("score_interpretation", ""),
        score_is_calibrated_probability=bool(payload.get("score_is_calibrated_probability", False)),
        threshold_low=float(payload["threshold_low"]),
        threshold_high=float(payload["threshold_high"]),
        model_version=payload["model_version"],
        architecture=payload["architecture"],
        model_status=payload["model_status"],
        dataset=payload.get("dataset"),
        dataset_kind=payload.get("dataset_kind"),
        processing_ms=payload.get("processing_ms"),
        duration_seconds=float(payload["duration_seconds"]),
        sample_rate=int(payload["sample_rate"]),
        original_sample_rate=payload.get("original_sample_rate"),
        original_channels=payload.get("original_channels"),
        decoder=payload.get("decoder"),
        window_seconds=payload.get("window_seconds"),
        hop_seconds=payload.get("hop_seconds"),
        aggregation=payload.get("aggregation", ""),
        segments=payload.get("segments", []),
        suspicious_timestamps=payload.get("suspicious_timestamps", []),
        waveform=payload.get("waveform", {}),
        spectrogram=payload.get("spectrogram", {}),
        features=payload.get("features", {}),
        flags=payload.get("flags", []),
        limitations=payload.get("limitations", []),
    )
    db.add(result)

    for ev in payload.get("evidence", []):
        db.add(
            EvidenceItem(
                owner_id=job.owner_id,
                job_id=job.id,
                media_type="AUDIO",
                type=ev["type"],
                label=ev.get("label", "SUSPICIOUS"),
                start_seconds=ev.get("start_seconds"),
                end_seconds=ev.get("end_seconds"),
                frame_index=ev.get("frame_index"),
                score=ev.get("score"),
                description=ev.get("description", ""),
                metadata_json=ev.get("metadata", {}),
                artifact_path=None,
            )
        )
    for artifact in payload.get("artifacts", []):
        if artifact.get("kind") == "AUDIO_SPECTROGRAM":
            db.add(
                EvidenceItem(
                    owner_id=job.owner_id,
                    job_id=job.id,
                    media_type="AUDIO",
                    type="AUDIO_SPECTROGRAM",
                    label="VISUALIZATION",
                    score=None,
                    description=(
                        "Private Log-Mel spectrogram with suspicious windows outlined. "
                        "Model output for review, not proof of manipulation."
                    ),
                    metadata_json={"model_version": payload["model_version"]},
                    artifact_path=_artifact_path(evidence_rel, artifact["relative_path"]),
                )
            )


def _persist_video(db, job: AnalysisJob, payload: dict[str, Any], evidence_rel: str) -> None:
    result = VideoResult(
        job_id=job.id,
        classification=payload["classification"],
        score=payload.get("score"),
        reason=payload.get("reason", ""),
        score_interpretation=payload.get("score_interpretation", ""),
        score_is_calibrated_probability=bool(payload.get("score_is_calibrated_probability", False)),
        threshold_low=float(payload["threshold_low"]),
        threshold_high=float(payload["threshold_high"]),
        model_version=payload["model_version"],
        architecture=payload["architecture"],
        model_status=payload["model_status"],
        dataset=payload.get("dataset"),
        dataset_kind=payload.get("dataset_kind"),
        processing_ms=payload.get("processing_ms"),
        aggregation=payload.get("aggregation", ""),
        video=payload.get("video", {}),
        timeline=payload.get("timeline", []),
        suspicious_timestamps=payload.get("suspicious_timestamps", []),
        temporal_consistency=payload.get("temporal_consistency", {}),
        flags=payload.get("flags", []),
        limitations=payload.get("limitations", []),
    )
    db.add(result)

    artifact_by_frame: dict[int, str] = {}
    for artifact in payload.get("artifacts", []):
        rel = _artifact_path(evidence_rel, artifact["relative_path"])
        if artifact.get("kind") == "VIDEO_FRAME":
            artifact_by_frame[int(artifact["frame_index"])] = rel
        elif artifact.get("kind") == "VIDEO_TIMELINE":
            db.add(
                EvidenceItem(
                    owner_id=job.owner_id,
                    job_id=job.id,
                    media_type="VIDEO",
                    type="VIDEO_TIMELINE",
                    label="VISUALIZATION",
                    score=None,
                    description="Sampled frame timeline with detected face boxes. Model output, not proof of manipulation.",
                    metadata_json={"model_version": payload["model_version"], "video_classification": payload["classification"]},
                    artifact_path=rel,
                )
            )
    for ev in payload.get("evidence", []):
        artifact_path = artifact_by_frame.get(int(ev["frame_index"])) if ev.get("frame_index") is not None else None
        db.add(
            EvidenceItem(
                owner_id=job.owner_id,
                job_id=job.id,
                media_type="VIDEO",
                type=ev["type"],
                label=ev.get("label", "SUSPICIOUS"),
                start_seconds=ev.get("start_seconds"),
                end_seconds=ev.get("end_seconds"),
                frame_index=ev.get("frame_index"),
                score=ev.get("score"),
                description=ev.get("description", ""),
                metadata_json=ev.get("metadata", {}),
                artifact_path=artifact_path,
            )
        )


def _fail_job(job_id: int, message: str, audit_detail: dict | None = None, cleanup_evidence: bool = True) -> None:
    db = SessionLocal()
    try:
        job = db.get(AnalysisJob, job_id)
        if job is None:
            return
        job.status = "FAILED"
        job.error_message = message[:500]
        job.completed_at = utcnow()
        write_audit(db, "analysis.failed", "analysis_job", job.job_id, job.owner_id, audit_detail or {"reason": message[:200]})
        db.commit()
        if cleanup_evidence:
            try:
                get_storage().delete_evidence_dir(job.job_id)
            except Exception:
                pass
    except Exception:
        db.rollback()
        logger.exception("Failed to mark job %s as failed", job_id)
    finally:
        db.close()


def _discard_source_files(db, job: AnalysisJob, media: MediaFile) -> None:
    """Delete the upload and its evidence once the result is saved.

    The scores, the findings and the report stay in the database. Only the
    files go, so nothing builds up in storage.
    """
    storage = get_storage()
    try:
        storage.delete_evidence_dir(job.job_id, db)
    except Exception:  # noqa: BLE001 - the result is already saved
        logger.warning("Evidence for job %s was not removed", job.job_id, exc_info=True)
    try:
        storage.delete_file(media.storage_path, db)
    except Exception:  # noqa: BLE001
        logger.warning("Upload for media %s was not removed", media.id, exc_info=True)
    media.storage_path = ""
    # No image is left, so drop the links the UI would follow.
    db.query(EvidenceItem).filter(
        EvidenceItem.job_id == job.id, EvidenceItem.artifact_path.is_not(None)
    ).update({"artifact_path": None}, synchronize_session=False)
    db.commit()


def process_job(job_id: int) -> None:
    """Run one queued analysis job. Safe to call from Celery, a thread or tests."""
    # Imported here so the API process does not load OpenCV/SoundFile at rest.
    from ml.audio.preprocessing.audio_io import AudioDecodeError
    from ml.video.preprocessing.video_io import VideoDecodeError

    db = SessionLocal()
    job: AnalysisJob | None = None
    try:
        job = db.get(AnalysisJob, job_id)
        if job is None or job.status != "QUEUED":
            return
        job.status = "RUNNING"
        job.started_at = utcnow()
        job.error_message = None
        db.commit()
        db.refresh(job)

        media = db.get(MediaFile, job.media_id)
        if media is None:
            raise ValueError("Media record no longer exists")
        storage = get_storage()
        media_path = storage.path_for_read(media.storage_path)
        if not media_path.is_file():
            raise FileNotFoundError("Stored media file is missing")
        evidence_dir, evidence_rel = storage.evidence_dir(job.job_id)

        runtime = get_inference_runtime()
        if job.media_type == "AUDIO":
            detector = get_audio_detector(audio_architecture_for(runtime), runtime)
            payload = detector.analyze_file(
                str(media_path),
                max_duration_seconds=float(settings.MAX_AUDIO_DURATION_SECONDS),
                artifact_dir=str(evidence_dir),
            )
            _persist_audio(db, job, payload, evidence_rel)
        elif job.media_type == "VIDEO":
            detector = get_video_detector(video_architecture_for(runtime), runtime)
            payload = detector.analyze_file(
                str(media_path),
                max_duration_seconds=float(settings.MAX_VIDEO_DURATION_SECONDS),
                sample_interval_seconds=float(settings.VIDEO_SAMPLE_INTERVAL_SECONDS),
                max_frames=int(settings.VIDEO_MAX_FRAMES),
                artifact_dir=str(evidence_dir),
            )
            _persist_video(db, job, payload, evidence_rel)
        else:
            raise ValueError("Unsupported media type")

        storage.sync_evidence_dir(job.job_id)

        job.status = "COMPLETED"
        job.completed_at = utcnow()
        job.processing_ms = payload.get("processing_ms")
        job.error_message = None
        report = _ensure_analysis_report(db, job)
        write_audit(
            db,
            "analysis.completed",
            "analysis_job",
            job.job_id,
            job.owner_id,
            {
                "media_type": job.media_type,
                "classification": payload["classification"],
                "model_version": payload["model_version"],
                "processing_ms": payload.get("processing_ms"),
                "report_id": report.report_id,
            },
        )
        db.commit()
        if settings.DELETE_FILES_AFTER_ANALYSIS:
            _discard_source_files(db, job, media)
        logger.info("Job %s completed (%s, %s)", job.job_id, job.media_type, payload["classification"])
    except (AudioDecodeError, VideoDecodeError, ModelNotAvailable, StorageError, FileNotFoundError, ValueError) as exc:
        db.rollback()
        logger.warning("Job %s failed: %s", job_id, exc)
        _fail_job(job_id, str(exc) or exc.__class__.__name__)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.exception("Job %s failed unexpectedly", job_id)
        _fail_job(job_id, "Analysis failed due to an internal error. Check server logs.", {"error_type": exc.__class__.__name__})
    finally:
        db.close()
