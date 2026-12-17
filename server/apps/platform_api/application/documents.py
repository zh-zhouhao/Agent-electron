"""文档列表、详情、删除和重建索引用例。"""

from __future__ import annotations

import logging

from packages.contracts.models import (
    DocumentDetail,
    DocumentListResponse,
    DocumentSummary,
    DocumentVersionSummary,
    ImportJobResponse,
)
from packages.platform_infra import MilvusVectorStore

from ..domain.entities import DocumentSummaryRecord, DocumentVersionRecord, ImportJobRecord
from ..domain.ports import JobQueue, PlatformRepository
from .errors import NotFoundError

logger = logging.getLogger(__name__)


class DocumentService:
    def __init__(
        self,
        repository: PlatformRepository,
        vector_store: MilvusVectorStore,
        job_queue: JobQueue,
    ) -> None:
        self._repository = repository
        self._vector_store = vector_store
        self._job_queue = job_queue

    def list_documents(self, workspace_id: str) -> DocumentListResponse:
        self._require_workspace(workspace_id)
        documents = self._repository.list_documents(workspace_id)
        items = [_summary(item) for item in documents]
        return DocumentListResponse(documents=items, total=len(items))

    def get_document(self, workspace_id: str, document_id: str) -> DocumentDetail:
        detail = self._repository.get_document_detail(workspace_id, document_id)
        if not detail:
            raise NotFoundError("文档不存在")
        return DocumentDetail(
            id=detail.id,
            name=detail.name,
            chunks=detail.chunks,
            version=detail.version,
            status=detail.status,
            updated_at=detail.updated_at,
            versions=[_version(item) for item in detail.versions],
        )

    def delete_document(self, workspace_id: str, document_id: str) -> DocumentListResponse:
        deleted = self._repository.soft_delete_document(workspace_id, document_id)
        if not deleted:
            raise NotFoundError("文档不存在")
        # 数据库 tombstone 立即阻止检索命中，向量清理失败只记录日志等待后台补偿。
        try:
            generation = self._repository.get_active_generation(workspace_id).generation
            self._vector_store.delete_document_vectors(generation, document_id)
        except Exception:  # noqa: BLE001
            logger.warning("文档向量清理失败，等待后台补偿 document_id=%s", document_id)
        return self.list_documents(workspace_id)

    def reindex_document(
        self,
        workspace_id: str,
        document_id: str,
        idempotency_key: str | None = None,
    ) -> ImportJobResponse:
        key = (idempotency_key or "").strip() or None
        scope = f"document.reindex:{workspace_id}:{document_id}"
        if key:
            cached = self._repository.get_idempotency(scope, key)
            if cached is not None:
                return ImportJobResponse.model_validate(cached)
        result = self._repository.create_reindex_job(workspace_id, document_id)
        if not result:
            raise NotFoundError("文档不存在或没有可重建的版本")
        job, outbox_id = result
        try:
            self._job_queue.enqueue_import(job.id)
            self._repository.mark_outbox_processed(outbox_id)
        except Exception:  # noqa: BLE001
            logger.exception("重建索引任务入队失败，保留 Outbox：job_id=%s", job.id)
        response = _job_response(job)
        if key:
            self._repository.save_idempotency(
                scope, key, response.model_dump(mode="json", by_alias=True)
            )
        return response

    def _require_workspace(self, workspace_id: str) -> None:
        if not any(item.id == workspace_id for item in self._repository.list_workspaces()):
            raise NotFoundError("工作空间不存在")


def _summary(record: DocumentSummaryRecord) -> DocumentSummary:
    return DocumentSummary(
        id=record.id,
        name=record.name,
        chunks=record.chunks,
        version=record.version,
        status=record.status,
        updated_at=record.updated_at,
    )


def _version(record: DocumentVersionRecord) -> DocumentVersionSummary:
    return DocumentVersionSummary(
        version=record.version,
        status=record.status,
        chunks=record.chunk_count,
        content_sha256=record.content_sha256,
        byte_size=record.byte_size,
        created_at=record.created_at,
        published_at=record.published_at,
    )


def _job_response(job: ImportJobRecord) -> ImportJobResponse:
    from .jobs import job_response

    return job_response(job)
