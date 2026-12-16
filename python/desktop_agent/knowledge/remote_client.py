"""企业知识库 HTTP 适配器。仅发送用户选中的文档或本轮查询，不同步反思记忆。"""

import asyncio

import httpx
from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from knowledge_core.documents import MarkdownDocument

from ..network import is_loopback


class _Document(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    name: str = Field(min_length=1, max_length=255)
    chunks: int = Field(ge=0)
    updated_at: AwareDatetime = Field(alias="updatedAt")


class _DocumentList(BaseModel):
    documents: list[_Document]


class _Match(BaseModel):
    source: str = Field(min_length=1, max_length=512)
    text: str = Field(min_length=1, max_length=4096)


class _Results(BaseModel):
    matches: list[_Match]


class RemoteDocuments:
    def __init__(self, base_url: str, token: str):
        self.base_url = base_url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}

    async def _request[T: BaseModel](
        self, method: str, path: str, schema: type[T], payload: dict | None = None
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
            async with (
                asyncio.timeout(20),
                httpx.AsyncClient(
                    headers=self.headers,
                    timeout=15,
                    follow_redirects=False,
                    trust_env=not is_loopback(url.host),
                ) as client,
                client.stream(method, self.base_url + path, json=payload) as response,
            ):
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 4 * 1024 * 1024:
                        raise ValueError("企业知识库响应超过 4 MiB。")

            # 3. 只接收契约字段，忽略服务端额外数据，避免将内部信息直接传给模型。
            return schema.model_validate_json(data)
        except (httpx.TimeoutException, TimeoutError):
            raise ValueError("企业知识库请求超时，请稍后重试。") from None
        except httpx.HTTPStatusError as error:
            raise ValueError(f"企业知识库请求失败（HTTP {error.response.status_code}）。") from None
        except (httpx.InvalidURL, UnicodeError):
            raise ValueError("企业知识库地址或凭据格式错误，请检查配置。") from None
        except httpx.HTTPError:
            raise ValueError("无法连接企业知识库，请检查网络和服务配置。") from None
        except ValidationError:
            raise ValueError("企业知识库响应格式异常，请检查 API 契约。") from None

    async def list_documents(self) -> list[dict]:
        result = await self._request("GET", "/documents", _DocumentList)
        return result.model_dump(mode="json", by_alias=True)["documents"]

    async def import_document(self, doc: MarkdownDocument) -> list[dict]:
        data = {"name": doc.name, "text": doc.text}
        result = await self._request("PUT", f"/documents/{doc.id}", _DocumentList, data)
        return result.model_dump(mode="json", by_alias=True)["documents"]

    async def delete_document(self, doc_id: str) -> list[dict]:
        result = await self._request("DELETE", f"/documents/{doc_id}", _DocumentList)
        return result.model_dump(mode="json", by_alias=True)["documents"]

    async def search(self, query: str, limit: int) -> list[dict[str, str]]:
        result = await self._request("POST", "/search", _Results, {"query": query, "limit": limit})
        return [hit.model_dump() for hit in result.matches[:limit]]
