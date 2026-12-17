"""上传会话与文件完成用例。"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import UTC, datetime, timedelta

from packages.contracts.models import (
    UploadCompleteResponse,
    UploadContentResponse,
    UploadCreateRequest,
    UploadSessionResponse,
)
from packages.platform_infra import ObjectStorage
from packages.platform_infra.storage import RAW_BUCKET
from packages.rag_core import validate_content_type, validate_document_name

from ..config import PlatformSettings
from ..domain.entities import UploadSessionRecord
from ..domain.ports import JobQueue, PlatformRepository
from .errors import ConflictError, InvalidOperationError, NotFoundError

logger = logging.getLogger(__name__)


class UploadService:
    def __init__(
        self,
        repository: PlatformRepository,
        storage: ObjectStorage,
        job_queue: JobQueue,
        settings: PlatformSettings,
    ) -> None:
        self._repository = repository
        self._storage = storage
        self._job_queue = job_queue
        self._settings = settings

    def create_session(
        self, workspace_id: str, request: UploadCreateRequest
    ) -> UploadSessionResponse:
        """步骤 1：校验文件名与大小，步骤 2：创建过期受控的上传会话。"""
        self._require_workspace(workspace_id)
        try:
            name = validate_document_name(request.name)
        except ValueError as error:
            raise InvalidOperationError(str(error)) from None
        content_type = validate_content_type(name, request.content_type)
        if request.size_bytes > self._settings.max_upload_bytes:
            raise InvalidOperationError("上传文件超过大小限制")
        now = datetime.now(UTC)
        upload_id = uuid.uuid4().hex
        session = UploadSessionRecord(
            id=upload_id,
            workspace_id=workspace_id,
            name=name,
            content_type=content_type,
            expected_size=request.size_bytes,
            received_bytes=0,
            sha256=request.sha256,
            temp_object_key=f"uploads/{upload_id}",
            status="CREATED",
            document_id=None,
            version=None,
            created_at=now,
            expires_at=now + timedelta(minutes=self._settings.upload_session_ttl_minutes),
        )
        self._repository.create_upload(session)
        return UploadSessionResponse(upload_id=upload_id, expires_at=session.expires_at)

    def put_content(self, upload_id: str, data: bytes) -> UploadContentResponse:
        """步骤 1：校验会话和长度，步骤 2：计算摘要，步骤 3：写入隔离上传对象。"""
        session = self._repository.get_upload(upload_id)
        if not session:
            raise NotFoundError("上传会话不存在")
        if session.status not in {"CREATED", "UPLOADED"}:
            raise ConflictError("上传会话状态不允许写入")
        if datetime.now(UTC) > session.expires_at:
            raise ConflictError("上传会话已过期，请重新创建")
        if len(data) != session.expected_size:
            raise InvalidOperationError("上传内容大小与声明不一致")
        if len(data) > self._settings.max_upload_bytes:
            raise InvalidOperationError("上传文件超过大小限制")
        digest = hashlib.sha256(data).hexdigest()
        if session.sha256 and session.sha256 != digest:
            raise InvalidOperationError("上传文件摘要与声明不一致")
        object_key = session.temp_object_key or f"uploads/{upload_id}"
        self._storage.put_bytes(
            RAW_BUCKET,
            object_key,
            data,
            content_type="application/octet-stream",
        )
        self._repository.update_upload_content(upload_id, len(data), digest)
        return UploadContentResponse(
            upload_id=upload_id,
            received_bytes=len(data),
            sha256=digest,
        )

    def complete(
        self, upload_id: str, idempotency_key: str | None = None
    ) -> UploadCompleteResponse:
        """完成上传并创建文档版本与导入任务，返回可追踪的 jobId。"""
        key = _idempotency_key(idempotency_key)
        scope = f"upload.complete:{upload_id}"
        if key:
            cached = self._repository.get_idempotency(scope, key)
            if cached is not None:
                return UploadCompleteResponse.model_validate(cached)
        session = self._repository.get_upload(upload_id)
        if not session:
            raise NotFoundError("上传会话不存在")
        if session.status != "UPLOADED" or not session.sha256:
            raise ConflictError("上传会话尚未完成写入")
        if datetime.now(UTC) > session.expires_at:
            raise ConflictError("上传会话已过期，请重新创建")

        workspace_id = session.workspace_id
        generation = self._repository.get_active_generation(workspace_id).generation
        job_id = uuid.uuid4().hex
        object_key = f"raw/{workspace_id}/{upload_id}/{session.name}"
        temp_key = session.temp_object_key or f"uploads/{upload_id}"
        self._storage.copy_object(RAW_BUCKET, temp_key, RAW_BUCKET, object_key)
        version_record, job, outbox_id = self._repository.complete_upload(
            upload_id,
            job_id=job_id,
            content_sha256=session.sha256,
            byte_size=session.received_bytes,
            content_type=session.content_type,
            object_key=object_key,
            generation=generation,
        )
        self._enqueue_or_leave_outbox(job.id, outbox_id)
        try:
            self._storage.remove_object(RAW_BUCKET, temp_key)
        except Exception:  # noqa: BLE001 - 临时对象清理失败不影响已完成版本
            logger.warning("上传临时对象清理失败 upload_id=%s", upload_id)
        response = UploadCompleteResponse(
            upload_id=upload_id,
            document_id=version_record.document_id,
            version=version_record.version,
            job_id=job.id,
            status=job.status,
        )
        if key:
            self._repository.save_idempotency(
                scope, key, response.model_dump(mode="json", by_alias=True)
            )
        return response

    def _enqueue_or_leave_outbox(self, job_id: str, outbox_id: int) -> None:
        try:
            self._job_queue.enqueue_import(job_id)
            self._repository.mark_outbox_processed(outbox_id)
        except Exception:  # noqa: BLE001 - Outbox 保留待补偿投递
            logger.exception("任务入队失败，保留 Outbox 供补偿：job_id=%s", job_id)

    def _require_workspace(self, workspace_id: str) -> None:
        if not any(item.id == workspace_id for item in self._repository.list_workspaces()):
            raise NotFoundError("工作空间不存在")


def _idempotency_key(value: str | None) -> str | None:
    if value is None:
        return None
    key = value.strip()
    if not key:
        return None
    if len(key) > 128 or any(char.isspace() for char in key):
        raise InvalidOperationError("Idempotency-Key 格式无效")
    return key
