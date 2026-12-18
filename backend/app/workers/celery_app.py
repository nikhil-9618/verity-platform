"""Celery application and background tasks.

Run the worker with:
  celery -A app.workers.celery_app:celery_app worker --loglevel=INFO --concurrency=2
Run the scheduler with:
  celery -A app.workers.celery_app:celery_app beat --loglevel=INFO
"""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "deepfake_verification",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=600,
    task_soft_time_limit=540,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "cleanup-expired-media-daily": {
            "task": "app.workers.celery_app.cleanup_expired_media_task",
            "schedule": crontab(hour=2, minute=15),
        }
    },
)


@celery_app.task(name="app.workers.celery_app.process_analysis_job")
def process_analysis_job(job_id: int) -> None:
    from app.services.job_processor import process_job

    process_job(int(job_id))


@celery_app.task(name="app.workers.celery_app.cleanup_expired_media_task")
def cleanup_expired_media_task() -> int:
    from app.services.retention import expire_old_media

    return expire_old_media()
