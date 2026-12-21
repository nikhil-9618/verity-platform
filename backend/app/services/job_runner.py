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
        # One local worker on a small host: two concurrent analyses do not fit
        # the memory limit. Larger hosts keep the parallel pool.
        from app.core.memory import container_memory_limit_mb

        limit = container_memory_limit_mb()
        workers = 1 if limit is not None and limit < 1024 else 2
        _executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="analysis-worker")
    return _executor


def _child_run_job(job_id: int) -> None:
    """Entry point for the short-lived analysis process."""
    from app.services import job_processor

    job_processor.process_job(job_id)


def _run_local(job_id: int) -> None:
    """Run one analysis in a child process that exits when the job is done.

    The web process then keeps its small memory footprint. Both inference
    libraries (OpenCV, SoundFile, ONNX Runtime) live only in the child, so a
    small instance can run analysis without the kernel killing the API.
    """
    import multiprocessing

    try:
        ctx = multiprocessing.get_context("spawn")
        proc = ctx.Process(target=_child_run_job, args=(job_id,), name="analysis-worker", daemon=False)
        proc.start()
        proc.join()
        if proc.exitcode != 0:
            logger.error("Analysis worker for job %s exited with code %s", job_id, proc.exitcode)
    except Exception:  # pragma: no cover - process_job handles its own errors
        logger.exception("Local worker crashed for job %s", job_id)


def _analysis_memory_requirement() -> int:
    """Memory the selected inference runtime needs, in MiB."""
    try:
        from app.services.job_processor import get_inference_runtime

        if get_inference_runtime() == "onnx":
            return settings.MIN_ANALYSIS_MEMORY_MB_ONNX
    except Exception:  # pragma: no cover - fall back to the PyTorch requirement
        pass
    return settings.MIN_ANALYSIS_MEMORY_MB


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
        ok, reason = has_memory_for_analysis(_analysis_memory_requirement())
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
