"""进程级工具入口。长期持有连接和并发配额，不在这里保存某次提问激活的技能。"""

import asyncio
import os
from collections.abc import Callable
from pathlib import Path

from ..knowledge import KnowledgeBase
from .knowledge_tool import KnowledgeToolClient
from .mcp.client import McpClient
from .mcp.server_path import resolve_mcp_server
from .mcp.transports import HttpTransport, StdioTransport, ToolError
from .mcp.workspace import prepare_workspace
from .session import ToolSession
from .skill_catalog import ACTIVATE, REGISTRY, load_skills
from .tool_client import ToolClient


class ToolHub:
    def __init__(self, knowledge: KnowledgeBase | None = None) -> None:
        # 1. 读取受信任的本地技能。开发时可直接在 python 下用 uv 执行。
        directory = os.getenv("SKILLS_DIR") or Path(__file__).resolve().parents[2] / "skills"
        self._skills, self._warnings = load_skills(Path(directory))
        self._clients: dict[str, ToolClient] = {}
        self._slots = asyncio.Semaphore(4)

        # 2. 本地 C++ 服务按需启动。即使可执行文件缺失，普通问答和 Skill 仍能工作。
        executable = resolve_mcp_server(os.environ)
        if executable is not None:
            root = prepare_workspace(os.getenv("MCP_FILES_ROOT", "").strip())
            if not root:
                self._warnings.append("未配置可用的 MCP_FILES_ROOT，已关闭本地文件工具")
            transport = StdioTransport(executable, root)
            self._clients["本地"] = McpClient(transport, local=True, workspace=root)
        elif any(
            os.getenv(key, "").strip()
            for key in ("MCP_SERVER_PATH", "MCP_CPP_EXE", "MCP_CPP_CONFIG_EXE")
        ):
            self._warnings.append("未找到本地 MCP Server，本轮跳过本地 MCP 工具")

        # 3. 知识检索由模型按需调用，远程知识库和本地知识库使用同一工具入口。
        if knowledge is not None:
            self._clients["知识库"] = KnowledgeToolClient(knowledge)

        # 4. 服务端接口可单独部署，也可以与 C++ 同时启用。
        url = os.getenv("MCP_REMOTE_URL", "").strip()
        if url:
            try:
                remote = HttpTransport(url, os.getenv("MCP_REMOTE_TOKEN", "").strip())
                self._clients["远程"] = McpClient(remote, local=False)
            except ToolError as error:
                self._warnings.append(f"远程 MCP 不可用，{error}")

    async def open_session(self, step: Callable[[str], None]) -> ToolSession:
        """每次提问生成独立的路由表和模型函数列表，跨轮复用，跨提问隔离。"""
        for warning in self._warnings:
            step(warning)

        # 1. 并行发现可用工具。一台服务器故障不阻断其他工具和普通聊天。
        results = await asyncio.gather(
            *(_discover(client) for client in self._clients.values()), return_exceptions=True
        )

        # 2. 只向模型公布实际可调用的名字。保留 Skill 名称，本地 MCP 优先于远程。
        routes: dict[str, ToolClient] = {}
        functions: dict[str, dict] = {}
        for (source, client), result in zip(self._clients.items(), results, strict=True):
            if isinstance(result, BaseException):
                message = str(result) if isinstance(result, ToolError) else "发现工具失败"
                step(f"{source} MCP 不可用，{message}")
                continue
            for function in result:
                name = function["name"]
                if name == ACTIVATE or name in REGISTRY or name in routes:
                    step(f"跳过{source} MCP 同名工具 {name}")
                    continue
                routes[name] = client
                functions[name] = function
        step(f"发现 {len(routes)} 个基础工具：{'、'.join(routes) or '无'}")
        return ToolSession(self._skills, routes, functions, self._slots, step)

    async def close(self) -> None:
        """释放 HTTP 连接池并回收本地 C++ 子进程。"""
        await asyncio.gather(*(client.close() for client in self._clients.values()))


async def _discover(client: ToolClient) -> list[dict]:
    """给工具发现一个总时限，避免远程服务断网时所有聊天一起等待。"""
    try:
        async with asyncio.timeout(5):
            return await client.discover()
    except TimeoutError:
        raise ToolError("工具发现超时") from None
