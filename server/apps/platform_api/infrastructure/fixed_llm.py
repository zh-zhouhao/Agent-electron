"""固定提示词 LLM 适配器，只用于查询改写与 HyDE，不参与工具循环。"""

from __future__ import annotations

import logging

import httpx

logger = logging.getLogger(__name__)


class FixedLlmError(RuntimeError):
    """固定 LLM 节点调用失败。"""


class FixedLlmClient:
    """通过 OpenAI 兼容接口调用单个固定模型，不保存会话，不接收工具定义。"""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 15.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not base_url or not model:
            raise ValueError("固定 LLM 节点的 base_url 与 model 不能为空")
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._client = http_client or httpx.Client(timeout=timeout_seconds)

    def rewrite_query(self, query: str) -> str:
        content = self._complete(
            system=(
                "你是企业知识库检索助手。将用户问题改写成适合检索的简洁中文查询，保留产品名、型号、"
                "标准编号和时间条件。只返回一行查询文本，不要回答问题，不要添加解释。"
            ),
            user=query,
            max_tokens=128,
        )
        rewritten = content.splitlines()[0].strip().strip('"').strip("'")
        return rewritten[:500] if rewritten else query

    def generate_hypothetical_document(self, query: str) -> str:
        content = self._complete(
            system=(
                "你是企业文档检索助手。针对用户问题编写一段可能出现在权威技术手册中的假设性说明，"
                "用于向量检索召回。只使用通用表述，不编造具体数字、结论或引用来源。"
            ),
            user=query,
            max_tokens=512,
        )
        return content.strip()[:2000]

    def _complete(self, *, system: str, user: str, max_tokens: int) -> str:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        try:
            response = self._client.post(
                f"{self._base_url}/chat/completions",
                headers=headers,
                json={
                    "model": self._model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": 0.1,
                    "max_tokens": max_tokens,
                    "stream": False,
                },
            )
            response.raise_for_status()
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise FixedLlmError("固定 LLM 返回空内容")
            return content
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as error:
            raise FixedLlmError("固定 LLM 节点调用失败") from error

    def close(self) -> None:
        self._client.close()
