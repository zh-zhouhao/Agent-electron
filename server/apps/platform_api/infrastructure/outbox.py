"""事务 Outbox 补偿投递器。"""

from __future__ import annotations

import asyncio
import logging

from ..domain.ports import JobQueue, PlatformRepository

logger = logging.getLogger(__name__)


class OutboxRelay:
    """API 启动后定期把未投递成功的 Outbox 事件补发到队列。"""

    def __init__(
        self,
        repository: PlatformRepository,
        job_queue: JobQueue,
        *,
        interval_seconds: float = 5.0,
    ) -> None:
        self._repository = repository
        self._job_queue = job_queue
        self._interval = interval_seconds

    async def run(self, stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            try:
                await asyncio.to_thread(self._drain_once)
            except Exception:  # noqa: BLE001 - 补偿任务不能因单次故障退出
                logger.exception("Outbox 补偿投递失败")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=self._interval)
            except TimeoutError:
                continue

    def _drain_once(self) -> None:
        for event in self._repository.list_pending_outbox(limit=50):
            if event.topic == "import.requested":
                job_id = str(event.payload.get("jobId") or "")
                if not job_id:
                    self._repository.mark_outbox_processed(event.id)
                    continue
                self._job_queue.enqueue_import(job_id)
            self._repository.mark_outbox_processed(event.id)
