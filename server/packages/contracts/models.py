"""平台 API 的 Pydantic 契约，统一使用 camelCase 对外序列化。"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    """严格校验输入，同时允许 Python 使用 snake_case 字段名。"""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


class ProblemDetail(ApiModel):
    """统一错误结构，客户端只展示安全摘要并保留 traceId。"""

    type: str = "about:blank"
    title: str
    status: int
    detail: str
    trace_id: str
    errors: list[dict] = Field(default_factory=list)


class WorkspaceSummary(ApiModel):
    id: str
    name: str


class DocumentSummary(ApiModel):
    id: str
    name: str
    chunks: int = Field(ge=0)
    version: int = Field(ge=0)
    status: str
    updated_at: datetime


class DocumentListResponse(ApiModel):
    documents: list[DocumentSummary]
    total: int = Field(ge=0)


class DocumentVersionSummary(ApiModel):
    version: int = Field(ge=1)
    status: str
    chunks: int = Field(ge=0)
    content_sha256: str
    byte_size: int = Field(ge=0)
    created_at: datetime
    published_at: datetime | None = None


class DocumentDetail(DocumentSummary):
    versions: list[DocumentVersionSummary] = Field(default_factory=list)


class UploadCreateRequest(ApiModel):
    name: str = Field(min_length=1, max_length=255)
    content_type: str = Field(default="application/octet-stream", max_length=128)
    size_bytes: int = Field(ge=1)
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class UploadSessionResponse(ApiModel):
    upload_id: str
    expires_at: datetime


class UploadContentResponse(ApiModel):
    upload_id: str
    received_bytes: int = Field(ge=0)
    sha256: str


class UploadCompleteResponse(ApiModel):
    upload_id: str
    document_id: str
    version: int = Field(ge=1)
    job_id: str
    status: str


class ImportJobStatus(StrEnum):
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    RETRY_WAIT = "RETRY_WAIT"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ImportJobStepResponse(ApiModel):
    stage: str
    status: str
    attempt: int = Field(ge=1)
    duration_ms: int | None = Field(default=None, ge=0)
    error_code: str | None = None
    created_at: datetime


class ImportJobResponse(ApiModel):
    id: str
    workspace_id: str
    document_id: str
    document_name: str | None = None
    version: int = Field(ge=1)
    status: ImportJobStatus
    current_stage: str
    progress: int = Field(ge=0, le=100)
    error_code: str | None = None
    error_message: str | None = None
    retry_count: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime
    steps: list[ImportJobStepResponse] = Field(default_factory=list)


class SearchFilters(ApiModel):
    document_ids: list[str] = Field(default_factory=list, max_length=100)


class RetrievalOptions(ApiModel):
    mode: Literal["hybrid", "multi_route"] = "hybrid"
    enable_hyde: bool = False
    enable_web: bool = False
    dense_weight: float = Field(default=0.7, ge=0.0, le=1.0)
    sparse_weight: float = Field(default=0.3, ge=0.0, le=1.0)
    top_k_candidates: int = Field(default=20, ge=1, le=100)
    rrf_k: int = Field(default=60, ge=0, le=1000)
    rerank_min_top_k: int = Field(default=3, ge=1, le=20)
    rerank_max_top_k: int = Field(default=10, ge=1, le=20)
    cliff_threshold: float = Field(default=0.15, ge=0.0, le=1.0)


class SearchRequest(ApiModel):
    query: str = Field(min_length=1, max_length=32_768)
    limit: int = Field(default=8, ge=1, le=20)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    retrieval: RetrievalOptions = Field(default_factory=RetrievalOptions)


class SearchMatch(ApiModel):
    document_id: str
    document_name: str
    version: int
    chunk_id: str
    page_start: int | None = None
    page_end: int | None = None
    title_path: list[str] = Field(default_factory=list)
    text: str
    dense_score: float | None = None
    sparse_score: float | None = None
    rrf_score: float
    rerank_score: float | None = None
    routes: list[str] = Field(default_factory=list)


class SearchDiagnostics(ApiModel):
    routes: list[str] = Field(default_factory=list)
    degradations: list[str] = Field(default_factory=list)
    index_generation: str
    trace_id: str
    candidates: int = Field(ge=0)
    timings_ms: dict[str, int] = Field(default_factory=dict)


class SearchResponse(ApiModel):
    matches: list[SearchMatch]
    diagnostics: SearchDiagnostics


class CapabilitiesResponse(ApiModel):
    service: str
    version: str
    features: dict[str, bool | str]


class HealthResponse(ApiModel):
    status: Literal["ok"]
    service: str
    version: str
