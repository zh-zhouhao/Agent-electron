"""导入任务查询、取消、重试与 SSE 进度事件。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from packages.contracts.models import (
    ImportJobResponse,
    ImportJobStatus,
    ImportJobStepResponse,
)

from ..domain.entities import ImportJobRecord, ImportJobStepRecord
from ..domain.ports import JobQueue, PlatformRepository
from .errors import ConflictError, NotFoundError

TERMINAL_STATUSES = {
    ImportJobStatus.SUCCEEDED.value,
    ImportJobStatus.FAILED.value,
    ImportJobStatus.CANCELLED.value,
}


class JobService:
    def __init__(self, repository: PlatformRepository, job_queue: JobQueue) -> None:
        self._repository = repository
        self._job_queue = job_queue

    def get_job(self, workspace_id: str, job_id: str) -> ImportJobResponse:
        job = self._repository.get_job(job_id)
        if not job or job.workspace_id != workspace_id:
            raise NotFoundError("导入任务不存在")
        return job_response(job)

    def cancel_job(self, workspace_id: str, job_id: str) -> ImportJobResponse:
        job = self._repository.get_job(job_id)
        if not job or job.workspace_id != workspace_id:
            raise NotFoundError("导入任务不存在")
        if job.status in TERMINAL_STATUSES:
            raise ConflictError("任务已经结束，无法取消")
        self._repository.update_job(
            job_id,
            status=ImportJobStatus.CANCELLED.value,
            current_stage="CANCELLED",
            error_code="CANCELLED",
            error_message="用户已取消导入",
            finished=True,
        )
        self._repository.mark_version_failed(job.document_id, job.version, "CANCELLED")
        return job_response(self._repository.get_job(job_id))

    def retry_job(self, workspace_id: str, job_id: str) -> ImportJobResponse:
        job = self._repository.get_job(job_id)
        if not job or job.workspace_id != workspace_id:
            raise NotFoundError("导入任务不存在")
        if job.status not in {
            ImportJobStatus.FAILED.value,
            ImportJobStatus.CANCELLED.value,
            ImportJobStatus.RETRY_WAIT.value,
        }:
            raise ConflictError("只有失败、取消或等待重试的任务可以重试")
        self._repository.update_job(
            job_id,
            status=ImportJobStatus.QUEUED.value,
            current_stage="QUEUED",
            progress=0,
            error_code="",
            error_message="",
            increment_retry=True,
        )
        self._job_queue.enqueue_import(job_id)
        return job_response(self._repository.get_job(job_id))

    async def stream_events(
        self,
        workspace_id: str,
        job_id: str,
        *,
        last_event_id: int = 0,
        poll_interval: float = 0.5,
        timeout_seconds: float = 600.0,
    ) -> AsyncIterator[tuple[str, int, dict]]:
        """轮询 PostgreSQL 状态并转化为 SSE 事件，支持 Last-Event-ID 续传。"""
        job = await asyncio.to_thread(self.get_job, workspace_id, job_id)
        sent_steps = max(0, last_event_id)
        steps = job.steps
        for index in range(sent_steps, len(steps)):
            yield ("step", index + 1, steps[index].model_dump(mode="json", by_alias=True))
        sent_steps = max(sent_steps, len(steps))
        yield ("status", sent_steps, job.model_dump(mode="json", by_alias=True))
        if job.status in TERMINAL_STATUSES:
            yield ("done", sent_steps, job.model_dump(mode="json", by_alias=True))
            return

        elapsed = 0.0
        while elapsed < timeout_seconds:
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval
            latest = await asyncio.to_thread(self.get_job, workspace_id, job_id)
            for index in range(sent_steps, len(latest.steps)):
                yield (
                    "step",
                    index + 1,
                    latest.steps[index].model_dump(mode="json", by_alias=True),
                )
            sent_steps = max(sent_steps, len(latest.steps))
            yield ("status", sent_steps, latest.model_dump(mode="json", by_alias=True))
            if latest.status in TERMINAL_STATUSES:
                yield ("done", sent_steps, latest.model_dump(mode="json", by_alias=True))
                return
        yield ("timeout", sent_steps, {"jobId": job_id, "message": "任务仍在处理中"})


def job_response(job: ImportJobRecord) -> ImportJobResponse:
    return ImportJobResponse(
        id=job.id,
        workspace_id=job.workspace_id,
        document_id=job.document_id,
        document_name=job.document_name,
        version=job.version,
        status=ImportJobStatus(job.status),
        current_stage=job.current_stage,
        progress=job.progress,
        error_code=job.error_code or None,
        error_message=job.error_message or None,
        retry_count=job.retry_count,
        created_at=job.created_at,
        updated_at=job.updated_at,
        steps=[_step_response(step) for step in job.steps],
    )


def _step_response(step: ImportJobStepRecord) -> ImportJobStepResponse:
    return ImportJobStepResponse(
        stage=step.stage,
        status=step.status,
        attempt=step.attempt,
        duration_ms=step.duration_ms,
        error_code=step.error_code,
        created_at=step.created_at,
    )
