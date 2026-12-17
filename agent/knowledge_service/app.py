"""企业知识库的单工作区参考服务，使用应用工厂读取独立服务配置。"""

import os
import secrets
import sqlite3
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from knowledge_core.documents import MAX_DOCUMENT_BYTES, MarkdownDocument

from .workspace import Workspace

# 文档原文仍限制 2 MiB。外层 JSON 需要为转义字符和文件名预留空间。
_MAX_REQUEST_BYTES = MAX_DOCUMENT_BYTES * 6 + 4096
DocumentId = Annotated[str, PathParam(pattern=r"^[a-f0-9]{64}$")]


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    text: str = Field(min_length=1, max_length=MAX_DOCUMENT_BYTES)


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=32_768)
    limit: int = Field(default=5, ge=1, le=20, strict=True)


def create_app() -> FastAPI:
    """先检查配置，再构建工作区和路由，缺少凭据时禁止启动。"""
    token = os.getenv("KNOWLEDGE_SERVICE_TOKEN", "").strip()
    directory = os.getenv("KNOWLEDGE_SERVICE_DIR", "").strip()
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        raise RuntimeError("请设置非空、不含空格的 ASCII 凭据 KNOWLEDGE_SERVICE_TOKEN。")
    if not directory:
        raise RuntimeError("请设置独立的知识库目录 KNOWLEDGE_SERVICE_DIR。")

    workspace = Workspace(Path(directory).expanduser().resolve())
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        # 1. 在 FastAPI 解析用户文档前认证，错误响应不包含请求正文或密钥。
        scheme, _, credential = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not secrets.compare_digest(
            credential.encode("utf-8"), token.encode("ascii")
        ):
            return JSONResponse(
                {"detail": "需要有效的访问凭据。"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )

        # 2. 客户端使用定长 JSON 请求，拒绝无长度和超出限制的请求体。
        length = request.headers.get("content-length")
        if length is None and request.method in {"PUT", "POST"}:
            return JSONResponse({"detail": "需要 Content-Length。"}, status_code=411)
        if length and (
            not length.isdecimal() or len(length) > 8 or int(length) > _MAX_REQUEST_BYTES
        ):
            return JSONResponse({"detail": "请求体过大。"}, status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _error: RequestValidationError):
        return JSONResponse({"detail": "请求格式不符合知识库契约。"}, status_code=422)

    @app.exception_handler(ValueError)
    @app.exception_handler(sqlite3.Error)
    @app.exception_handler(OSError)
    async def storage_error(_request: Request, _error: Exception):
        return JSONResponse({"detail": "知识库暂时无法读写。"}, status_code=503)

    @app.get("/documents")
    def list_documents() -> dict:
        return {"documents": workspace.list_documents()}

    @app.put("/documents/{doc_id}")
    def import_document(doc_id: DocumentId, body: Upload) -> dict:
        # 3. 服务端独立校验大小、文件名与内容，从文件名重新计算 ID，禁止错写文档。
        try:
            doc = MarkdownDocument.parse(body.name, body.text)
        except ValueError as error:
            raise HTTPException(status_code=422, detail="文档格式或大小无效。") from error
        if doc.id != doc_id:
            raise HTTPException(status_code=409, detail="文件名与文档 ID 不一致。")
        return {"documents": workspace.import_document(doc)}

    @app.delete("/documents/{doc_id}")
    def delete_document(doc_id: DocumentId) -> dict:
        return {"documents": workspace.delete_document(doc_id)}

    @app.post("/search")
    def search(body: Search) -> dict:
        return {"matches": workspace.search(body.query, body.limit)}

    return app
