"""单个 Mini MCP 服务的工具发现、JSON-RPC 编解码和调用策略。"""

import asyncio
import itertools
import re
import time
from pathlib import Path

from .transports import ToolError, TransientError, Transport
from .workspace import FILE_TOOLS, file_arguments

DISCOVERY_TTL_SECONDS = 60
CALL_TIMEOUT_SECONDS = 10
SAFE_LOCAL_READS = {
    "calculator",
    "get-current-time",
    "prime-count",
    "echo-big",
    "read-file",
    "list-dir",
}


class McpClient:
    def __init__(self, transport: Transport, *, local: bool, workspace: Path | None = None) -> None:
        self.transport = transport
        self.local = local
        self._workspace = workspace
        self._ids = itertools.count(1)
        self._discovery_lock = asyncio.Lock()
        self._cache: list[dict] = []
        self._expires = 0.0

    async def discover(self) -> list[dict]:
        """短期复用工具目录。并发会话只触发一次刷新，过期后可发现新增的工具。"""
        async with self._discovery_lock:
            if time.monotonic() >= self._expires:
                result = await self._request("tools/list", {}, retry=True)
                if not isinstance(result.get("tools"), list):
                    raise ToolError("MCP 工具目录格式无效")
                self._cache = self._schemas(result["tools"])
                self._expires = time.monotonic() + DISCOVERY_TTL_SECONDS
            return self._cache

    def _schemas(self, tools: list) -> list[dict]:
        """将 MCP 的 inputSchema 映射到模型的 parameters，跳过无效的工具定义。"""
        functions: list[dict] = []
        for tool in tools:
            if not isinstance(tool, dict):
                continue
            name = tool.get("name")
            schema = tool.get("inputSchema")
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
                continue
            if not isinstance(schema, dict) or schema.get("type") != "object":
                continue
            description = str(tool.get("description") or name)
            if self.local and name in FILE_TOOLS:
                if not self._workspace:
                    continue
                description += "。只允许操作工作目录内的文件，请使用相对路径。"
                properties = dict(schema.get("properties", {}))
                properties["path"] = {"type": "string", "description": "工作目录内的相对路径"}
                schema = {**schema, "properties": properties}
            functions.append({"name": name, "description": description, "parameters": schema})
        return functions

    async def call(self, name: str, args: dict) -> str:
        """检查本地工具边界，调用服务后合并结果中的文本块。"""
        # 1. 模型给出的文件路径必须在工作目录内。基准工具的大响应不能直接塞进上下文。
        if self.local and name in FILE_TOOLS:
            args = await asyncio.to_thread(file_arguments, self._workspace, name, args)
        if self.local and name == "echo-big" and args.get("size", 1024) > 1024 * 1024:
            raise ToolError("聊天中的 echo-big 最多返回 1 MiB，请用独立基准程序测试大消息")

        # 2. 远程工具和本地写操作可能有副作用，即使连接中断也不自动重放。
        result = await self._request(
            "tools/call",
            {"name": name, "arguments": args},
            retry=self.local and name in SAFE_LOCAL_READS,
        )
        content = result.get("content")
        if not isinstance(content, list):
            raise ToolError("MCP 工具未返回 content 列表")
        text = "\n".join(
            block["text"]
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
        if result.get("isError"):
            raise ToolError(text or "MCP 工具报告错误")
        return text or "（工具没有返回文本）"

    async def _request(self, method: str, params: dict, *, retry: bool) -> dict:
        """临时故障最多重试两次。业务错误和用户取消直接交给上层。"""
        for attempt in itertools.count():
            request = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
            try:
                async with asyncio.timeout(CALL_TIMEOUT_SECONDS):
                    response = await self.transport.exchange(request)
                return _decode(response, request["id"])
            except (TimeoutError, TransientError) as error:
                if not retry or attempt >= 2:
                    if isinstance(error, TimeoutError):
                        raise ToolError("MCP 调用超时") from None
                    raise
                await asyncio.sleep(0.5 * 2**attempt)

    async def close(self) -> None:
        await self.transport.close()


def _decode(response: dict, request_id: int) -> dict:
    """拒绝格式错误和 ID 不匹配的响应，避免把另一请求的结果反馈给模型。"""
    if not isinstance(response, dict) or response.get("jsonrpc") != "2.0":
        raise ToolError("MCP 响应不是 JSON-RPC 2.0")
    if type(response.get("id")) is not int or response.get("id") != request_id:
        raise ToolError("MCP 响应 ID 不匹配")
    if "error" in response:
        raise ToolError("MCP 服务拒绝调用，请检查工具名称和参数")
    if not isinstance(response.get("result"), dict):
        raise ToolError("MCP 响应缺少 result")
    return response["result"]
