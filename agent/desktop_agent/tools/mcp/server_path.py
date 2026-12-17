"""查找本地 MCP 可执行文件。宿主只需提供根目录和可选的部署覆盖项。"""

import os
from collections.abc import Iterator, Mapping
from pathlib import Path


def _candidates(env: Mapping[str, str]) -> Iterator[Path]:
    name = "mcp-server.exe" if os.name == "nt" else "mcp-server"
    resources = env.get("AGENT_RESOURCES_DIR", "").strip()

    # 1. 安装版优先使用同一发行包中的原生程序。
    if resources:
        yield Path(resources) / "native" / name

    # 2. 独立运行时允许指定程序。桌面端依次传递环境变量和本地配置的覆盖路径。
    for key in ("MCP_SERVER_PATH", "MCP_CPP_EXE", "MCP_CPP_CONFIG_EXE"):
        if value := env.get(key, "").strip():
            yield Path(value)

    # 3. 开发版先查 C++ 构建目录，再查项目的打包暂存目录。
    if resources:
        return
    project = env.get("AGENT_PROJECT_DIR", "").strip()
    cpp_project = env.get("MCP_CPP_PROJECT_DIR", "").strip()
    if cpp_project or project:
        source = Path(cpp_project) if cpp_project else Path(project) / "native" / "mcp-server"
        yield source / "build" / "exe" / "mcp-server" / name
    if project:
        yield Path(project) / ".packaging" / "native" / name


def resolve_mcp_server(env: Mapping[str, str]) -> Path | None:
    """跳过缺失或无法访问的候选项，返回第一个普通文件的绝对路径。"""
    for candidate in _candidates(env):
        try:
            if candidate.is_file():
                return candidate.resolve()
        except (OSError, ValueError):
            continue
    return None
