"""Dispatch analysis jobs to Celery, a local worker pool or manual test mode."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from app.core.config import settings
from app.core.memory import has_memory_for_analysis
from app.core.timeutil import utcnow
from app.database.session import SessionLocal
from app.models.entities import AnalysisJob
from app.services.audit import write_audit

logger = logging.getLogger("app.dispatch")
_executor: ThreadPoolExecutor | None = None


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="analysis-worker")
    return _executor


def _run_local(job_id: int) -> None:
    from app.services import job_processor

    try:
        job_processor.process_job(job_id)
    except Exception:  # pragma: no cover - process_job handles its own errors
        logger.exception("Local worker crashed for job %s", job_id)
    finally:
        # Release cached detectors so a long-lived process does not hold both
        # models in memory at the same time.
        try:
            job_processor.get_audio_detector.cache_clear()
            job_processor.get_video_detector.cache_clear()
            import gc

            gc.collect()
        except Exception:  # pragma: no cover
            pass


def _mark_dispatch_failed(job_id: int, message: str) -> None:
    db = SessionLocal()
    try:
        job = db.get(AnalysisJob, job_id)
        if job is not None and job.status == "QUEUED":
            job.status = "FAILED"
            job.error_message = message
            job.completed_at = utcnow()
            write_audit(db, "analysis.dispatch_failed", "analysis_job", job.job_id, job.owner_id, {"reason": message})
            db.commit()
    finally:
        db.close()


def dispatch_job(job_id: int) -> None:
    """Queue a job after its database transaction has committed.

    Raises RuntimeError when the configured Celery broker is unreachable.
    TASK_BACKEND=sync intentionally leaves the job QUEUED for tests.
    """
    backend = settings.TASK_BACKEND
    if backend == "sync":
        return
    if backend == "local":
        ok, reason = has_memory_for_analysis(settings.MIN_ANALYSIS_MEMORY_MB)
        if not ok:
            logger.error("Refusing analysis job %s: %s", job_id, reason)
            _mark_dispatch_failed(job_id, reason)
            return
    if backend == "celery":
        try:
            from app.workers.celery_app import process_analysis_job

            process_analysis_job.delay(job_id)
        except Exception as exc:  # noqa: BLE001
            _mark_dispatch_failed(job_id, "Background queue is unavailable. The job was not started.")
            raise RuntimeError("Background queue is unavailable") from exc
        return
    _get_executor().submit(_run_local, job_id)
