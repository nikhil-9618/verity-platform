"""Dispatch analysis jobs to Celery, a local worker pool or manual test mode."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from app.core.config import settings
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
    from app.services.job_processor import process_job

    try:
        process_job(job_id)
    except Exception:  # pragma: no cover - process_job handles its own errors
        logger.exception("Local worker crashed for job %s", job_id)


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
    if backend == "celery":
        try:
            from app.workers.celery_app import process_analysis_job

            process_analysis_job.delay(job_id)
        except Exception as exc:  # noqa: BLE001
            _mark_dispatch_failed(job_id, "Background queue is unavailable. The job was not started.")
            raise RuntimeError("Background queue is unavailable") from exc
        return
    _get_executor().submit(_run_local, job_id)
