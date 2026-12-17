"""调用 inference-service 的同步 HTTP 客户端。"""

from __future__ import annotations

import logging
import time

import httpx

from packages.contracts.inference import (
    EmbeddingVector,
    EmbedRequest,
    EmbedResponse,
    RerankRequest,
    RerankResponse,
)

logger = logging.getLogger(__name__)


class InferenceError(RuntimeError):
    """推理服务返回错误或响应契约不合法。"""


class InferenceUnavailableError(InferenceError):
    """推理服务连接失败、超时或暂时不可用。"""


class InferenceClient:
    def __init__(
        self,
        base_url: str,
        *,
        token: str = "",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._client = http_client or httpx.Client(timeout=timeout_seconds)

    def embed(
        self,
        texts: list[str],
        *,
        kind: str = "document",
    ) -> tuple[str, list[EmbeddingVector]]:
        payload = EmbedRequest(texts=texts, kind=kind).model_dump(mode="json", by_alias=True)
        data = self._post("/v1/embed", payload)
        response = EmbedResponse.model_validate(data)
        if len(response.vectors) != len(texts):
            raise InferenceError("推理服务返回的向量数量与输入不一致")
        return response.model, response.vectors

    def rerank(
        self,
        query: str,
        documents: list[str],
        *,
        top_n: int | None = None,
    ) -> RerankResponse:
        payload = RerankRequest(query=query, documents=documents, top_n=top_n).model_dump(
            mode="json", by_alias=True
        )
        return RerankResponse.model_validate(self._post("/v1/rerank", payload))

    def ready(self) -> bool:
        try:
            response = self._client.get(f"{self._base_url}/v1/health", timeout=3.0)
            return response.status_code == 200 and bool(response.json().get("ready"))
        except (httpx.HTTPError, ValueError):
            return False

    def _post(self, path: str, payload: dict) -> dict:
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.post(
                    f"{self._base_url}{path}",
                    json=payload,
                    headers=self._headers,
                    timeout=self._timeout,
                )
                if response.status_code >= 500:
                    raise InferenceUnavailableError(
                        f"推理服务暂时不可用（HTTP {response.status_code}）"
                    )
                if response.status_code >= 400:
                    raise InferenceError(f"推理请求被拒绝（HTTP {response.status_code}）")
                try:
                    return response.json()
                except ValueError as error:
                    raise InferenceError("推理服务返回了非 JSON 响应") from error
            except (httpx.TimeoutException, httpx.ConnectError, InferenceUnavailableError) as error:
                last_error = error
                if attempt < self._max_retries:
                    time.sleep(0.2 * (2**attempt))
                    continue
                break
            except httpx.HTTPError as error:
                raise InferenceUnavailableError("无法连接推理服务") from error
        raise InferenceUnavailableError("推理服务请求超时或不可用") from last_error

    def close(self) -> None:
        self._client.close()
