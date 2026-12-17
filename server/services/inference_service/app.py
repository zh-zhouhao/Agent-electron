"""inference-service FastAPI 应用，统一承载 Embedding 与 Rerank。"""

from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from packages.contracts.inference import (
    EmbedRequest,
    EmbedResponse,
    InferenceHealthResponse,
    RerankRequest,
    RerankResponse,
)

from .backends import BackendError, InferenceBackend, create_backend
from .config import InferenceSettings

logger = logging.getLogger(__name__)


def create_app(
    settings: InferenceSettings | None = None,
    backend: InferenceBackend | None = None,
) -> FastAPI:
    resolved = settings or InferenceSettings()
    engine = backend or create_backend(resolved)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        logger.info("推理服务启动，backend=%s", engine.info.name)
        try:
            yield
        finally:
            close = getattr(engine, "close", None)
            if callable(close):
                close()

    app = FastAPI(title="Desktop Agent Inference Service", version="0.1.0", lifespan=lifespan)
    app.state.settings = resolved
    app.state.backend = engine

    @app.exception_handler(BackendError)
    async def backend_error(_request: Request, error: BackendError):
        return JSONResponse(
            status_code=503,
            content={"detail": str(error)},
        )

    @app.exception_handler(ValidationError)
    async def validation_error(_request: Request, _error: ValidationError):
        return JSONResponse(status_code=422, content={"detail": "推理请求格式无效。"})

    def authenticate(request: Request) -> None:
        token = resolved.service_token.strip()
        if not token:
            return
        scheme, _, credential = request.headers.get("authorization", "").partition(" ")
        if scheme.casefold() != "bearer" or not secrets.compare_digest(
            credential.encode("utf-8"), token.encode("utf-8")
        ):
            raise HTTPException(status_code=401, detail="需要有效的推理服务凭据。")

    @app.get("/v1/health", response_model=InferenceHealthResponse)
    def health() -> InferenceHealthResponse:
        return InferenceHealthResponse(
            status="ok",
            ready=True,
            backend=engine.info.name,
            embedding_model=engine.info.embedding_model,
            reranker_model=engine.info.reranker_model,
        )

    @app.post("/v1/embed", response_model=EmbedResponse)
    def embed(body: EmbedRequest, _: None = Depends(authenticate)) -> EmbedResponse:
        if any(not text.strip() for text in body.texts):
            raise HTTPException(status_code=422, detail="embedding 输入不能包含空文本。")
        if len(body.texts) > resolved.max_batch_size:
            raise HTTPException(status_code=413, detail="单次 embedding 批次过大。")
        vectors = engine.embed(body.texts, body.kind)
        if not vectors:
            raise BackendError("Embedding 未返回结果")
        dimension = len(vectors[0].dense)
        if dimension != engine.info.dimension:
            raise BackendError("Embedding 维度与配置不一致")
        if any(len(vector.dense) != dimension for vector in vectors):
            raise BackendError("Embedding 返回的向量维度不一致")
        return EmbedResponse(
            model=engine.info.embedding_model,
            dimension=dimension,
            vectors=vectors,
        )

    @app.post("/v1/rerank", response_model=RerankResponse)
    def rerank(body: RerankRequest, _: None = Depends(authenticate)) -> RerankResponse:
        if any(not document.strip() for document in body.documents):
            raise HTTPException(status_code=422, detail="rerank 文档不能为空。")
        if len(body.documents) > resolved.max_documents:
            raise HTTPException(status_code=413, detail="单次重排候选数量过多。")
        model, results = engine.rerank(body.query, body.documents, body.top_n)
        if any(result.index < 0 or result.index >= len(body.documents) for result in results):
            raise BackendError("Reranker 返回了越界索引")
        return RerankResponse(model=model, results=results)

    return app
