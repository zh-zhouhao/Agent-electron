"""平台内部领域记录，均使用 UTC 时间。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True, slots=True)
class WorkspaceRecord:
    id: str
    name: str


@dataclass(frozen=True, slots=True)
class UploadSessionRecord:
    id: str
    workspace_id: str
    name: str
    content_type: str
    expected_size: int
    received_bytes: int
    sha256: str | None
    temp_object_key: str | None
    status: str
    document_id: str | None
    version: int | None
    created_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class DocumentSummaryRecord:
    id: str
    name: str
    chunks: int
    version: int
    status: str
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class DocumentVersionRecord:
    id: str
    workspace_id: str
    document_id: str
    version: int
    content_sha256: str
    byte_size: int
    content_type: str
    object_key: str
    normalized_key: str | None
    chunk_count: int
    status: str
    index_generation: str
    active: bool
    created_at: datetime
    published_at: datetime | None


@dataclass(frozen=True, slots=True)
class DocumentDetailRecord(DocumentSummaryRecord):
    versions: list[DocumentVersionRecord] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ImportJobStepRecord:
    stage: str
    status: str
    attempt: int
    duration_ms: int | None
    error_code: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ImportJobRecord:
    id: str
    workspace_id: str
    document_id: str
    document_name: str | None
    version: int
    status: str
    current_stage: str
    progress: int
    error_code: str | None
    error_message: str | None
    retry_count: int
    created_at: datetime
    updated_at: datetime
    steps: list[ImportJobStepRecord] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class IndexGenerationRecord:
    workspace_id: str
    generation: str
    embedding_model: str
    dimension: int
    status: str


@dataclass(frozen=True, slots=True)
class OutboxEventRecord:
    id: int
    topic: str
    payload: dict
    status: str
