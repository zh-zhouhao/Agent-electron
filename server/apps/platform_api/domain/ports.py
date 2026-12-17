"""应用层依赖的仓储与外部能力端口。"""

from __future__ import annotations

from typing import Protocol

from .entities import (
    DocumentDetailRecord,
    DocumentSummaryRecord,
    DocumentVersionRecord,
    ImportJobRecord,
    IndexGenerationRecord,
    OutboxEventRecord,
    UploadSessionRecord,
    WorkspaceRecord,
)


class PlatformRepository(Protocol):
    def ensure_workspace(self, workspace_id: str, name: str) -> None: ...

    def list_workspaces(self) -> list[WorkspaceRecord]: ...

    def create_upload(self, upload: UploadSessionRecord) -> None: ...

    def get_upload(self, upload_id: str) -> UploadSessionRecord | None: ...

    def update_upload_content(self, upload_id: str, received_bytes: int, sha256: str) -> None: ...

    def complete_upload(
        self,
        upload_id: str,
        *,
        job_id: str,
        content_sha256: str,
        byte_size: int,
        content_type: str,
        object_key: str,
        generation: str,
    ) -> tuple[DocumentVersionRecord, ImportJobRecord, int]: ...

    def list_documents(self, workspace_id: str) -> list[DocumentSummaryRecord]: ...

    def get_document_detail(
        self, workspace_id: str, document_id: str
    ) -> DocumentDetailRecord | None: ...

    def soft_delete_document(self, workspace_id: str, document_id: str) -> bool: ...

    def create_reindex_job(
        self, workspace_id: str, document_id: str
    ) -> tuple[ImportJobRecord, int] | None: ...

    def get_version(self, document_id: str, version: int) -> DocumentVersionRecord | None: ...

    def get_job(self, job_id: str) -> ImportJobRecord | None: ...

    def list_jobs(self, workspace_id: str, limit: int = 50) -> list[ImportJobRecord]: ...

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        current_stage: str | None = None,
        progress: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        increment_retry: bool = False,
        started: bool = False,
        finished: bool = False,
    ) -> None: ...

    def add_job_step(
        self,
        job_id: str,
        *,
        stage: str,
        status: str,
        attempt: int,
        duration_ms: int | None,
        error_code: str | None = None,
        input_summary: dict | None = None,
        output_summary: dict | None = None,
    ) -> None: ...

    def get_active_generation(self, workspace_id: str) -> IndexGenerationRecord: ...

    def mark_version_published(
        self,
        *,
        workspace_id: str,
        document_id: str,
        version: int,
        chunk_count: int,
        normalized_key: str,
        generation: str,
    ) -> None: ...

    def mark_version_failed(self, document_id: str, version: int, status: str) -> None: ...

    def get_active_document_versions(
        self, workspace_id: str, pairs: set[tuple[str, int]]
    ) -> set[tuple[str, int]]: ...

    def list_pending_outbox(self, limit: int = 20) -> list[OutboxEventRecord]: ...

    def mark_outbox_processed(self, event_id: int) -> None: ...

    def get_idempotency(self, scope: str, key: str) -> dict | None: ...

    def save_idempotency(self, scope: str, key: str, response: dict) -> None: ...

    def health_check(self) -> bool: ...

    def close(self) -> None: ...


class JobQueue(Protocol):
    def enqueue_import(self, job_id: str) -> None: ...


class FixedLlmPort(Protocol):
    def generate_hypothetical_document(self, query: str) -> str: ...

    def rewrite_query(self, query: str) -> str: ...


__all__ = [
    "FixedLlmPort",
    "JobQueue",
    "PlatformRepository",
]
