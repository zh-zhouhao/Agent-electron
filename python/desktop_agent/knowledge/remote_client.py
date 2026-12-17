"""企业知识库 HTTP 适配器，同时兼容旧版 `/documents` 与新版 `/v1` 协议。"""

from __future__ import annotations

import asyncio
import re
import time

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from pydantic.alias_generators import to_camel

from knowledge_core.documents import MarkdownDocument

from ..network import is_loopback

_WORKSPACE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MAX_REMOTE_FILE_BYTES = 12 * 1024 * 1024


class _Model(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
    )


class _LegacyDocument(_Model):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    name: str = Field(min_length=1, max_length=255)
    chunks: int = Field(ge=0)
    updated_at: AwareDatetime = Field(alias="updatedAt")


class _LegacyDocumentList(_Model):
    documents: list[_LegacyDocument]


class _LegacyMatch(_Model):
    source: str = Field(min_length=1, max_length=512)
    text: str = Field(min_length=1, max_length=4096)


class _LegacyResults(_Model):
    matches: list[_LegacyMatch]


class _V1Document(_LegacyDocument):
    version: int = 0
    status: str = "PUBLISHED"


class _V1DocumentList(_Model):
    documents: list[_V1Document]
    total: int = 0


class _UploadSession(_Model):
    upload_id: str = Field(alias="uploadId")
    expires_at: AwareDatetime = Field(alias="expiresAt")


class _UploadContent(_Model):
    upload_id: str = Field(alias="uploadId")
    received_bytes: int = Field(alias="receivedBytes")
    sha256: str


class _UploadComplete(_Model):
    document_id: str = Field(alias="documentId")
    job_id: str = Field(alias="jobId")


class _ImportJob(_Model):
    status: str
    error_message: str | None = Field(default=None, alias="errorMessage")


class _V1Match(_Model):
    document_id: str = Field(alias="documentId")
    document_name: str = Field(alias="documentName")
    version: int = 0
    chunk_id: str = Field(alias="chunkId")
    page_start: int | None = Field(default=None, alias="pageStart")
    page_end: int | None = Field(default=None, alias="pageEnd")
    title_path: list[str] = Field(default_factory=list, alias="titlePath")
    text: str = Field(min_length=1, max_length=8192)
    rrf_score: float = Field(default=0.0, alias="rrfScore")
    rerank_score: float | None = Field(default=None, alias="rerankScore")
    routes: list[str] = Field(default_factory=list)


class _V1Results(_Model):
    matches: list[_V1Match]


class RemoteDocuments:
    def __init__(self, base_url: str, token: str, workspace_id: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.workspace_id = workspace_id or ""

    @property
    def _uses_v1(self) -> bool:
        return bool(self.workspace_id)

    async def _request[T: BaseModel](
        self,
        method: str,
        path: str,
        schema: type[T],
        payload: dict | None = None,
        *,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 20.0,
        max_bytes: int = 4 * 1024 * 1024,
    ) -> T:
        """限制请求总时长和响应体大小，对外只返回可操作的错误摘要。"""
        try:
            # 1. 地址只从客户端配置读取，禁止重定向到其他服务。
            url = httpx.URL(self.base_url)
            if (
                url.scheme not in {"http", "https"}
                or not url.host
                or url.userinfo
                or url.query
                or url.fragment
            ):
                raise httpx.InvalidURL("invalid knowledge endpoint")

            # 2. 每次请求结束时关闭连接。服务失败绝不将企业文档改存到本地。
            request_headers = {**self.headers, **(headers or {})}
            async with (
                asyncio.timeout(timeout + 5),
                httpx.AsyncClient(
                    headers=request_headers,
                    timeout=timeout,
                    follow_redirects=False,
                    trust_env=not is_loopback(url.host),
                ) as client,
                client.stream(
                    method,
                    self.base_url + path,
                    json=payload if content is None else None,
                    content=content,
                ) as response,
            ):
                if response.status_code >= 400:
                    await response.aread()
                    detail = _safe_error_detail(response)
                    if response.status_code >= 500:
                        raise ValueError(f"企业知识库请求失败（HTTP {response.status_code}）。")
                    suffix = f" {detail}" if detail else ""
                    raise ValueError(f"企业知识库请求失败（HTTP {response.status_code}）。{suffix}")
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > max_bytes:
                        raise ValueError("企业知识库响应过大。")

            # 3. 只接收契约字段，忽略服务端额外数据，避免将内部信息直接传给模型。
            return schema.model_validate_json(data)
        except ValidationError:
            raise ValueError("企业知识库响应格式异常，请检查 API 契约。") from None
        except ValueError:
            raise
        except (httpx.TimeoutException, TimeoutError):
            raise ValueError("企业知识库请求超时，请稍后重试。") from None
        except (httpx.InvalidURL, UnicodeError):
            raise ValueError("企业知识库地址或凭据格式错误，请检查配置。") from None
        except httpx.HTTPError:
            raise ValueError("无法连接企业知识库，请检查网络和服务配置。") from None

    def _workspace_path(self, suffix: str) -> str:
        if not _WORKSPACE_RE.fullmatch(self.workspace_id):
            raise ValueError("企业知识库工作空间标识格式错误。")
        return f"/v1/workspaces/{self.workspace_id}{suffix}"

    async def list_documents(self) -> list[dict]:
        if not self._uses_v1:
            result = await self._request("GET", "/documents", _LegacyDocumentList)
            return result.model_dump(mode="json", by_alias=True)["documents"]
        result = await self._request("GET", self._workspace_path("/documents"), _V1DocumentList)
        return [_summary(document) for document in result.documents]

    async def import_document(self, doc: MarkdownDocument) -> list[dict]:
        if not self._uses_v1:
            data = {"name": doc.name, "text": doc.text}
            result = await self._request("PUT", f"/documents/{doc.id}", _LegacyDocumentList, data)
            return result.model_dump(mode="json", by_alias=True)["documents"]
        return await self.import_bytes(doc.name, doc.text.encode("utf-8"), "text/markdown")

    async def import_bytes(self, name: str, data: bytes, content_type: str) -> list[dict]:
        """按上传会话三步上传，再轮询导入任务状态。"""
        if not self._uses_v1:
            raise ValueError("当前知识服务版本不支持二进制文档上传。")
        if not data or len(data) > _MAX_REMOTE_FILE_BYTES:
            raise ValueError("企业知识库上传文件为空或超过大小限制。")

        session = await self._request(
            "POST",
            self._workspace_path("/uploads"),
            _UploadSession,
            {
                "name": name,
                "contentType": content_type,
                "sizeBytes": len(data),
            },
        )
        await self._request(
            "PUT",
            f"/v1/uploads/{session.upload_id}/content",
            _UploadContent,
            content=data,
            headers={"Content-Type": "application/octet-stream"},
            timeout=45.0,
            max_bytes=1024 * 1024,
        )
        completed = await self._request(
            "POST",
            f"/v1/uploads/{session.upload_id}/complete",
            _UploadComplete,
            {},
            timeout=30.0,
        )
        await self._wait_for_import(completed.job_id)
        return await self.list_documents()

    async def _wait_for_import(self, job_id: str) -> None:
        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline:
            job = await self._request(
                "GET",
                self._workspace_path(f"/import-jobs/{job_id}"),
                _ImportJob,
                timeout=15.0,
                max_bytes=1024 * 1024,
            )
            if job.status == "SUCCEEDED":
                return
            if job.status in {"FAILED", "CANCELLED"}:
                message = (job.error_message or "").strip()[:200]
                suffix = f"：{message}" if message else ""
                raise ValueError(f"文档导入失败（{job.status}）{suffix}")
            await asyncio.sleep(0.4)
        # 大文件可能仍在后台处理，返回当前快照，由用户后续刷新列表。

    async def delete_document(self, doc_id: str) -> list[dict]:
        if not self._uses_v1:
            result = await self._request("DELETE", f"/documents/{doc_id}", _LegacyDocumentList)
            return result.model_dump(mode="json", by_alias=True)["documents"]
        result = await self._request(
            "DELETE",
            self._workspace_path(f"/documents/{doc_id}"),
            _V1DocumentList,
        )
        return [_summary(document) for document in result.documents]

    async def search(self, query: str, limit: int) -> list[dict]:
        if not self._uses_v1:
            result = await self._request(
                "POST", "/search", _LegacyResults, {"query": query, "limit": limit}
            )
            return [hit.model_dump() for hit in result.matches[:limit]]
        result = await self._request(
            "POST",
            self._workspace_path("/search"),
            _V1Results,
            {"query": query, "limit": limit},
            timeout=30.0,
        )
        return [_v1_hit(hit) for hit in result.matches[:limit]]


def _summary(document: _V1Document) -> dict:
    return {
        "id": document.id,
        "name": document.name,
        "chunks": document.chunks,
        "updatedAt": document.updated_at.isoformat(),
    }


def _v1_hit(hit: _V1Match) -> dict:
    citation = {
        "documentId": hit.document_id,
        "version": hit.version,
        "chunkId": hit.chunk_id,
        "pageStart": hit.page_start,
        "pageEnd": hit.page_end,
        "titlePath": hit.title_path,
    }
    return {
        "source": hit.document_name,
        "text": hit.text,
        "citation": citation,
        "rrfScore": hit.rrf_score,
        "rerankScore": hit.rerank_score,
        "routes": hit.routes,
    }


def _safe_error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return ""
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if not isinstance(detail, str) or not detail.strip() or len(detail) > 200:
        return ""
    return detail.strip()
