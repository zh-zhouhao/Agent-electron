"""统一 Problem Details 错误响应。"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from packages.contracts.models import ProblemDetail
from packages.platform_infra import StorageError, VectorStoreError

from ..application.errors import (
    ConflictError,
    InvalidOperationError,
    NotFoundError,
    SearchUnavailableError,
)
from ..infrastructure.postgres_repository import RepositoryError

logger = logging.getLogger(__name__)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError):
        # 只返回字段位置和错误类别，不把原始输入回显到日志或响应。
        safe_errors = [
            {"loc": list(item.get("loc", [])), "type": item.get("type", "invalid")}
            for item in error.errors()
        ]
        return _problem(
            request,
            status=422,
            title="请求参数无效",
            detail="请求格式不符合接口契约。",
            errors=safe_errors,
        )

    @app.exception_handler(StarletteHTTPException)
    async def starlette_error(request: Request, error: StarletteHTTPException):
        return _problem(
            request,
            status=error.status_code,
            title="请求失败",
            detail=str(error.detail),
        )

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, error: NotFoundError):
        return _problem(request, status=404, title="资源不存在", detail=str(error))

    @app.exception_handler(ConflictError)
    async def conflict(request: Request, error: ConflictError):
        return _problem(request, status=409, title="资源状态冲突", detail=str(error))

    @app.exception_handler(RepositoryError)
    async def repository_conflict(request: Request, error: RepositoryError):
        return _problem(request, status=409, title="资源状态冲突", detail=str(error))

    @app.exception_handler(InvalidOperationError)
    async def invalid_operation(request: Request, error: InvalidOperationError):
        return _problem(request, status=422, title="业务校验失败", detail=str(error))

    @app.exception_handler(SearchUnavailableError)
    async def search_unavailable(request: Request, error: SearchUnavailableError):
        return _problem(request, status=503, title="检索暂时不可用", detail=str(error))

    @app.exception_handler(StorageError)
    @app.exception_handler(VectorStoreError)
    async def dependency_unavailable(request: Request, error: Exception):
        return _problem(request, status=503, title="依赖服务暂时不可用", detail=str(error))

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception):
        logger.exception("未处理异常 path=%s", request.url.path)
        return _problem(
            request,
            status=500,
            title="服务内部错误",
            detail="服务端执行失败，请稍后重试。",
        )


def _problem(
    request: Request,
    *,
    status: int,
    title: str,
    detail: str,
    errors: list[dict] | None = None,
) -> JSONResponse:
    trace_id = getattr(request.state, "trace_id", "unknown")
    payload = ProblemDetail(
        title=title,
        status=status,
        detail=detail,
        trace_id=trace_id,
        errors=errors or [],
    )
    return JSONResponse(
        status_code=status,
        content=payload.model_dump(mode="json", by_alias=True),
        headers={"X-Trace-Id": trace_id, "Cache-Control": "no-store"},
    )
