"""LangChain 模型适配器。只处理模型协议和网络故障，不执行模型提出的工具。"""

import asyncio
import json
import os
from collections.abc import Callable

import httpx
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, message_chunk_to_message
from langchain_deepseek import ChatDeepSeek
from openai import APIConnectionError, APIStatusError, OpenAIError

from .network import is_loopback


class ModelError(Exception):
    """仅包含可向用户展示的摘要，避免把网关响应正文、凭据写入日志。"""


def _validate_message(total: AIMessageChunk) -> AIMessage:
    """流式解析允许暂时缺少右括号，执行工具前必须再次检查原始参数是否完整。"""
    message = message_chunk_to_message(total)
    ids = [call.get("id") for call in message.tool_calls]
    if message.invalid_tool_calls or not all(ids) or len(ids) != len(set(ids)):
        raise ModelError("模型返回了无效的工具参数或调用编号，本轮未执行工具。")
    try:
        for chunk in total.tool_call_chunks:
            if not isinstance(json.loads(chunk.get("args") or "{}"), dict):
                raise ModelError("模型返回的工具参数必须是 JSON 对象。")
    except json.JSONDecodeError:
        raise ModelError("工具参数不完整，本轮未执行工具。") from None
    return message


class DeepSeekModel:
    def __init__(self) -> None:
        self._client: ChatDeepSeek | None = None

    def _connect(self) -> ChatDeepSeek:
        """首次聊天才检查密钥。没有模型账号时仍可独立使用文档管理。"""
        if self._client is None:
            key = os.getenv("DEEPSEEK_API_KEY", "").strip()
            if not key:
                raise ModelError("请在本地配置中填写 deepseekApiKey 或设置 DEEPSEEK_API_KEY。")
            base_url = os.getenv("DEEPSEEK_BASE_URL") or "https://api.deepseek.com"
            url = httpx.URL(base_url)
            if (
                url.scheme not in {"http", "https"}
                or not url.host
                or url.userinfo
                or url.query
                or url.fragment
            ):
                raise ModelError("请检查 DEEPSEEK_BASE_URL。")
            self._client = ChatDeepSeek(
                api_key=key,
                base_url=base_url,
                http_async_client=httpx.AsyncClient(
                    trust_env=not is_loopback(url.host), timeout=60
                ),
                model=os.getenv("DEEPSEEK_MODEL") or "deepseek-flash",
                temperature=0.2,
                # 保留普通对话模式。反思由工作流显式编排。
                extra_body={"thinking": {"type": "disabled"}},
                timeout=60,
                max_retries=0,
            )
        return self._client

    async def complete(
        self,
        messages: list[BaseMessage],
        schemas: list[dict],
        token: Callable[[str], None] | None,
    ) -> AIMessage:
        """1. 绑定本轮工具。2. 合并文本和参数分片。3. 仅在没有输出时重试。"""
        client = self._connect()
        bound = client.bind_tools(schemas) if schemas else client
        for attempt in range(3):
            total: AIMessageChunk | None = None
            try:
                async for chunk in bound.astream(messages):
                    # LangChain 会根据 index 拼回同一次工具调用的多段 JSON 参数。
                    total = chunk if total is None else total + chunk
                    if token and chunk.text:
                        token(str(chunk.text))
                if total is None:
                    raise ModelError("模型未返回任何分片，请稍后重试。")
                return _validate_message(total)
            except APIStatusError as error:
                code = error.status_code
                if code in (401, 403):
                    raise ModelError("模型鉴权失败，请检查 API Key 及访问权限。") from None
                if code != 429 and code < 500:
                    raise ModelError(f"模型请求失败（HTTP {code}），请检查模型配置。") from None
                failure = f"模型服务暂时不可用（HTTP {code}）。"
            except (APIConnectionError, httpx.TransportError):
                failure = "模型连接超时或中断，请检查网络。"
            except OpenAIError:
                raise ModelError("模型响应异常，请检查服务与模型配置。") from None
            # 已发往 UI 的文本无法撤回，连接中断后重放整轮会产生重复内容。
            if total is not None or attempt == 2:
                raise ModelError(failure)
            await asyncio.sleep(0.5 * 2**attempt)
        raise AssertionError("unreachable")

    async def close(self) -> None:
        if self._client:
            await self._client.root_async_client.close()
            self._client.root_client.close()
