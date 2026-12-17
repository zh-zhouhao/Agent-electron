"""任务入队适配器。"""

from __future__ import annotations

from celery import Celery


class CeleryJobQueue:
    """只负责把导入任务投递到 Redis 队列，任务状态权威保存在 PostgreSQL。"""

    def __init__(self, redis_url: str) -> None:
        self._app = Celery(broker=redis_url)

    def enqueue_import(self, job_id: str) -> None:
        self._app.send_task("apps.platform_worker.tasks.import_document", args=[job_id])
