"""platform-api FastAPI 应用工厂与生命周期管理。"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request

from packages.platform_infra import configure_logging, new_trace_id

from .api.deps import ServiceOverrides, build_services
from .api.errors import install_error_handlers
from .api.routes import router
from .config import PlatformSettings
from .infrastructure.outbox import OutboxRelay

logger = logging.getLogger(__name__)


def create_app(
    settings: PlatformSettings | None = None,
    overrides: ServiceOverrides | None = None,
) -> FastAPI:
    configure_logging("platform-api")
    resolved = settings or PlatformSettings()
    resolved.validate_runtime()
    services = build_services(resolved, overrides)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if services.managed:
            # 1. 打开数据库连接池并初始化默认工作空间和对象存储桶。
            open_repository = getattr(services.repository, "open", None)
            if callable(open_repository):
                open_repository(wait=True, timeout=30)
            services.storage.ensure_buckets()
        services.repository.ensure_workspace(
            resolved.default_workspace_id,
            resolved.default_workspace_name,
        )

        # 2. 启动 Outbox 补偿协程，恢复入队失败的任务。
        stop_event = asyncio.Event()
        relay_task: asyncio.Task | None = None
        if services.enable_outbox_relay:
            relay = OutboxRelay(services.repository, services.job_queue)
            relay_task = asyncio.create_task(relay.run(stop_event), name="outbox-relay")

        try:
            yield
        finally:
            stop_event.set()
            if relay_task is not None:
                relay_task.cancel()
                with suppress(asyncio.CancelledError):
                    await relay_task
            services.inference.close()
            if services.llm is not None:
                close_llm = getattr(services.llm, "close", None)
                if callable(close_llm):
                    close_llm()
            close_vector = getattr(services.vector_store, "close", None)
            if callable(close_vector):
                close_vector()
            services.repository.close()

    app = FastAPI(
        title="Desktop Agent Enterprise Knowledge Platform",
        version=resolved.version,
        docs_url="/docs",
        redoc_url=None,
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.services = services
    install_error_handlers(app)

    @app.middleware("http")
    async def trace_and_cache_headers(request: Request, call_next):
        candidate = request.headers.get("x-trace-id", "").strip()
        trace_id = (
            candidate
            if 1 <= len(candidate) <= 64 and candidate.isascii() and candidate.isalnum()
            else new_trace_id()
        )
        request.state.trace_id = trace_id
        response = await call_next(request)
        response.headers["X-Trace-Id"] = trace_id
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.include_router(router)
    return app
