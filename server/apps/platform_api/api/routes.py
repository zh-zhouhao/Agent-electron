"""平台 HTTP 与 SSE 路由。"""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse

from packages.contracts.models import (
    CapabilitiesResponse,
    DocumentDetail,
    DocumentListResponse,
    HealthResponse,
    ImportJobResponse,
    SearchRequest,
    SearchResponse,
    UploadCompleteResponse,
    UploadContentResponse,
    UploadCreateRequest,
    UploadSessionResponse,
    WorkspaceSummary,
)

from .auth import Principal, require_principal
from .deps import AppServices

router = APIRouter(prefix="/v1")


def _services(request: Request) -> AppServices:
    return request.app.state.services


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="platform-api", version="0.1.0")


@router.get("/ready")
def ready(request: Request):
    services = _services(request)
    checks = {
        "postgres": services.repository.health_check(),
        "milvus": services.vector_store.health_check(),
        "inference": services.inference.ready(),
    }
    all_ready = all(checks.values())
    payload = {"status": "ok" if all_ready else "not_ready", "checks": checks}
    return JSONResponse(status_code=200 if all_ready else 503, content=payload)


@router.get("/capabilities", response_model=CapabilitiesResponse)
def capabilities(
    request: Request, _: Principal = Depends(require_principal)
) -> CapabilitiesResponse:
    settings = _services(request).settings
    return CapabilitiesResponse(
        service="platform-api",
        version=settings.version,
        features={
            "documents": True,
            "asynchronousImport": True,
            "hybridSearch": True,
            "rerank": True,
            "hyde": bool(settings.llm_base_url and settings.llm_model),
            "webSearch": False,
            "mcpGateway": False,
            "serviceAgent": False,
        },
    )


@router.get("/workspaces", response_model=list[WorkspaceSummary])
def list_workspaces(
    request: Request, _: Principal = Depends(require_principal)
) -> list[WorkspaceSummary]:
    return [
        WorkspaceSummary(id=item.id, name=item.name)
        for item in _services(request).repository.list_workspaces()
    ]


@router.post(
    "/workspaces/{workspace_id}/uploads",
    response_model=UploadSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_upload(
    workspace_id: str,
    body: UploadCreateRequest,
    request: Request,
    _: Principal = Depends(require_principal),
) -> UploadSessionResponse:
    return _services(request).uploads.create_session(workspace_id, body)


@router.put("/uploads/{upload_id}/content", response_model=UploadContentResponse)
async def put_upload_content(
    upload_id: str,
    request: Request,
    _: Principal = Depends(require_principal),
) -> UploadContentResponse:
    services = _services(request)
    content_length = request.headers.get("content-length")
    if content_length is None or not content_length.isdecimal():
        raise HTTPException(status_code=411, detail="需要提供 Content-Length。")
    if int(content_length) > services.settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="上传文件超过大小限制。")
    data = await request.body()
    if len(data) > services.settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="上传文件超过大小限制。")
    return await run_in_threadpool(services.uploads.put_content, upload_id, data)


@router.post("/uploads/{upload_id}/complete", response_model=UploadCompleteResponse)
def complete_upload(
    upload_id: str,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    _: Principal = Depends(require_principal),
) -> UploadCompleteResponse:
    return _services(request).uploads.complete(upload_id, idempotency_key)


@router.get(
    "/workspaces/{workspace_id}/documents",
    response_model=DocumentListResponse,
)
def list_documents(
    workspace_id: str,
    request: Request,
    _: Principal = Depends(require_principal),
) -> DocumentListResponse:
    return _services(request).documents.list_documents(workspace_id)


@router.get(
    "/workspaces/{workspace_id}/documents/{document_id}",
    response_model=DocumentDetail,
)
def get_document(
    workspace_id: str,
    document_id: str,
    request: Request,
    _: Principal = Depends(require_principal),
) -> DocumentDetail:
    return _services(request).documents.get_document(workspace_id, document_id)


@router.delete(
    "/workspaces/{workspace_id}/documents/{document_id}",
    response_model=DocumentListResponse,
)
def delete_document(
    workspace_id: str,
    document_id: str,
    request: Request,
    _: Principal = Depends(require_principal),
) -> DocumentListResponse:
    return _services(request).documents.delete_document(workspace_id, document_id)


@router.post(
    "/workspaces/{workspace_id}/documents/{document_id}/reindex",
    response_model=ImportJobResponse,
)
def reindex_document(
    workspace_id: str,
    document_id: str,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    _: Principal = Depends(require_principal),
) -> ImportJobResponse:
    return _services(request).documents.reindex_document(workspace_id, document_id, idempotency_key)


@router.get(
    "/workspaces/{workspace_id}/import-jobs/{job_id}",
    response_model=ImportJobResponse,
)
def get_import_job(
    workspace_id: str,
    job_id: str,
    request: Request,
    _: Principal = Depends(require_principal),
) -> ImportJobResponse:
    return _services(request).jobs.get_job(workspace_id, job_id)


@router.post(
    "/workspaces/{workspace_id}/import-jobs/{job_id}/cancel",
    response_model=ImportJobResponse,
)
def cancel_import_job(
    workspace_id: str,
    job_id: str,
    request: Request,
    _: Principal = Depends(require_principal),
) -> ImportJobResponse:
    return _services(request).jobs.cancel_job(workspace_id, job_id)


@router.post(
    "/workspaces/{workspace_id}/import-jobs/{job_id}/retry",
    response_model=ImportJobResponse,
)
def retry_import_job(
    workspace_id: str,
    job_id: str,
    request: Request,
    _: Principal = Depends(require_principal),
) -> ImportJobResponse:
    return _services(request).jobs.retry_job(workspace_id, job_id)


@router.get("/workspaces/{workspace_id}/import-jobs/{job_id}/events")
async def stream_import_events(
    workspace_id: str,
    job_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    _: Principal = Depends(require_principal),
):
    services = _services(request)
    try:
        cursor = int(last_event_id) if last_event_id else 0
    except ValueError:
        cursor = 0

    async def generate():
        try:
            async for kind, event_id, payload in services.jobs.stream_events(
                workspace_id, job_id, last_event_id=cursor
            ):
                data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                yield f"id: {event_id}\nevent: {kind}\ndata: {data}\n\n"
                if kind in {"done", "timeout"}:
                    return
        except asyncio.CancelledError:
            raise

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/workspaces/{workspace_id}/search",
    response_model=SearchResponse,
)
def search(
    workspace_id: str,
    body: SearchRequest,
    request: Request,
    _: Principal = Depends(require_principal),
) -> SearchResponse:
    trace_id = getattr(request.state, "trace_id", "unknown")
    return _services(request).search.search(workspace_id, body, trace_id)


__all__ = ["router"]
