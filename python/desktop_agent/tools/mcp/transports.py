"""两条传输路径只负责交付 JSON 消息，不参与 Skill、工具选路和重试决策。"""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Protocol

import httpx

from ...network import is_loopback

# Agent 的单次响应预算。大消息性能对比仍可通过独立的 benchmark 执行。
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class ToolError(Exception):
    """可直接反馈给模型的错误，避免把堆栈、访问令牌或环境变量拼进对话。"""


class TransientError(ToolError):
    """连接中断等临时故障。调用方还需确认操作可以安全重放。"""


class Transport(Protocol):
    async def exchange(self, request: dict) -> dict: ...
    async def close(self) -> None: ...


class StdioTransport:
    """复用 C++ 子进程。它按行串行处理请求，同一时刻只允许一个读者消费 stdout。"""

    def __init__(self, executable: Path, workspace: Path | None) -> None:
        self._executable = executable
        self._workspace = workspace
        self._lock = asyncio.Lock()
        self._process: asyncio.subprocess.Process | None = None

    async def _start(self) -> asyncio.subprocess.Process:
        # 1. 子进程只继承启动需要的环境。模型和远程服务的密钥留在 Python 进程。
        allowed = {"SYSTEMROOT", "WINDIR", "PATH", "LANG", "LC_ALL", "TEMP", "TMP"}
        environment = {k: v for k, v in os.environ.items() if k.upper() in allowed}

        # 2. 不合并外部程序的诊断输出，避免它污染 JSON 协议或泄露业务数据。
        return await asyncio.create_subprocess_exec(
            str(self._executable),
            cwd=self._workspace,
            env=environment,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=MAX_RESPONSE_BYTES,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )

    async def exchange(self, request: dict) -> dict:
        # 1. 先排队，拿到连接后再写入。排队期间取消不会中断其他任务。
        line = json.dumps(request, ensure_ascii=False, allow_nan=False).encode() + b"\n"
        async with self._lock:
            try:
                if self._process is None or self._process.returncode is not None:
                    self._process = await self._start()
                child = self._process
                assert child.stdin and child.stdout
                child.stdin.write(line)
                await child.stdin.drain()

                # 2. 每条响应以换行结束。流被中止时丢弃连接，下一次调用可重新启动。
                response = await child.stdout.readline()
                if not response:
                    raise BrokenPipeError
                return json.loads(response)
            except asyncio.CancelledError:
                # 3. 本项目的 C++ 服务没有取消协议。终止正在执行的进程以免晚到的
                #    响应串入下一条请求。已经发生的文件写入等副作用无法撤销。
                await self._stop()
                raise
            except FileNotFoundError:
                raise ToolError("未找到本地 MCP Server") from None
            except OSError:
                await self._stop()
                raise TransientError("本地 MCP 连接中断") from None
            except ValueError:
                await self._stop()
                raise ToolError("本地 MCP 响应无效或超过 2 MiB") from None

    async def _stop(self) -> None:
        child, self._process = self._process, None
        if child is None:
            return
        if child.returncode is None:
            try:
                child.kill()
            except ProcessLookupError:
                pass
        # 排空管道并回收子进程，避免 stdout 已满时单纯 wait() 一直等待。
        await child.communicate()

    async def close(self) -> None:
        async with self._lock:
            await self._stop()


async def _read_sse(response: httpx.Response, request_id: int) -> dict:
    """按事件读取 SSE，忽略通知，匹配请求后立即返回，无需等待服务端断开长连接。"""
    data: list[str] = []
    size = 0
    async for line in response.aiter_lines():
        size += len(line.encode()) + 1
        if size > MAX_RESPONSE_BYTES:
            raise ToolError("远程 MCP 响应超过 2 MiB")
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        elif not line and data:
            event = json.loads("\n".join(data))
            data.clear()
            if isinstance(event, dict) and event.get("id") == request_id:
                return event
    if data:
        return json.loads("\n".join(data))
    raise ToolError("远程 MCP 未返回匹配的 SSE 事件")


class HttpTransport:
    """可选远程服务。只给指定端点发送令牌，拒绝跟随重定向。"""

    def __init__(self, url: str, token: str) -> None:
        try:
            self._url = httpx.URL(url)
        except httpx.InvalidURL:
            raise ToolError("请检查 MCP_REMOTE_URL") from None
        if (
            self._url.scheme not in ("http", "https")
            or not self._url.host
            or self._url.userinfo
            or self._url.fragment
        ):
            raise ToolError("请检查 MCP_REMOTE_URL")
        headers = {"Accept": "application/json, text/event-stream"}
        if token:
            if not token.isascii() or not token.isprintable():
                raise ToolError("请检查 MCP_REMOTE_TOKEN 格式")
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.AsyncClient(
            headers=headers, follow_redirects=False, trust_env=not is_loopback(self._url.host)
        )

    async def exchange(self, request: dict) -> dict:
        try:
            async with self._client.stream("POST", self._url, json=request) as response:
                # 1. 只有临时状态可以参与重试。省略 URL 和响应正文，避免泄露凭据。
                status = response.status_code
                if status in (408, 429, 500, 502, 503, 504):
                    raise TransientError(f"远程 MCP HTTP {status}")
                if not response.is_success:
                    raise ToolError(f"远程 MCP HTTP {status}")

                # 2. 根据响应类型分别处理事件流或一份完整的 JSON 文档。
                if "text/event-stream" in response.headers.get("content-type", ""):
                    return await _read_sse(response, request["id"])
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise ToolError("远程 MCP 响应超过 2 MiB")
                return json.loads(body)
        except (httpx.InvalidURL, httpx.UnsupportedProtocol):
            raise ToolError("请检查 MCP_REMOTE_URL") from None
        except httpx.RequestError:
            raise TransientError("远程 MCP 连接失败") from None
        except ValueError:
            raise ToolError("远程 MCP 响应格式无效") from None

    async def close(self) -> None:
        await self._client.aclose()
