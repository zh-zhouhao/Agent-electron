"""Celery 应用配置。"""

from celery import Celery

from .config import WorkerSettings

_settings = WorkerSettings()

celery_app = Celery(
    "platform_worker",
    broker=_settings.redis_url,
    backend=None,
    include=["apps.platform_worker.tasks"],
)
celery_app.conf.update(
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_track_started=True,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_soft_time_limit=900,
    task_time_limit=960,
)
