"""验证 Skill 激活、工具配对、两种 MCP 传输和可取消的故障恢复。"""

import asyncio
import json
import os
import sys
from pathlib import Path

import httpx
import pytest

from desktop_agent.tools import ToolHub
from desktop_agent.tools.mcp import client
from desktop_agent.tools.mcp.server_path import resolve_mcp_server
from desktop_agent.tools.mcp.transports import StdioTransport, ToolError, TransientError
from desktop_agent.tools.mcp.workspace import file_arguments

ROOT = Path(__file__).resolve().parents[2]
LOAN = {"principal": 2000000, "annualRate": 3.25, "years": 30}


@pytest.fixture(autouse=True)
def isolated_configuration(monkeypatch, tmp_path):
    """单元测试不连接用户配置的服务，也不触碰其真实文件目录。"""
    for key in (
        "AGENT_PROJECT_DIR",
        "AGENT_RESOURCES_DIR",
        "MCP_SERVER_PATH",
        "MCP_CPP_EXE",
        "MCP_CPP_CONFIG_EXE",
        "MCP_CPP_PROJECT_DIR",
        "MCP_REMOTE_URL",
        "MCP_REMOTE_TOKEN",
        "SKILLS_DIR",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("MCP_FILES_ROOT", str(tmp_path / "workspace"))


def call(tool, **args):
    return {"id": tool, "type": "tool_call", "name": tool, "args": args}


def names(session):
    return [schema["function"]["name"] for schema in session.schemas]


def test_packaged_mcp_prefers_bundled_server_and_falls_back_to_overrides(tmp_path):
    name = "mcp-server.exe" if os.name == "nt" else "mcp-server"
    bundled = tmp_path / "resources" / "native" / name
    bundled.parent.mkdir(parents=True)
    bundled.touch()
    override = tmp_path / "external.exe"
    override.touch()
    env = {"AGENT_RESOURCES_DIR": str(bundled.parents[1]), "MCP_CPP_EXE": str(override)}

    assert resolve_mcp_server(env) == bundled
    bundled.unlink()
    assert resolve_mcp_server(env) == override


def test_development_mcp_checks_config_build_and_staging_in_order(tmp_path):
    name = "mcp-server.exe" if os.name == "nt" else "mcp-server"
    cpp_project = tmp_path / "external-project"
    built = cpp_project / "build" / "exe" / "mcp-server" / name
    staged = tmp_path / ".packaging" / "native" / name
    configured = tmp_path / "configured.exe"
    for path in (built, staged, configured):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    env = {
        "AGENT_PROJECT_DIR": str(tmp_path),
        "MCP_CPP_PROJECT_DIR": str(cpp_project),
        "MCP_CPP_EXE": str(tmp_path / "missing.exe"),
        "MCP_CPP_CONFIG_EXE": str(configured),
    }

    assert resolve_mcp_server(env) == configured
    configured.unlink()
    assert resolve_mcp_server(env) == built
    built.unlink()
    assert resolve_mcp_server(env) == staged
    staged.unlink()
    assert resolve_mcp_server(env) is None


async def test_skill_isolation_and_activation_order():
    steps = []
    hub = ToolHub()
    first = await hub.open_session(steps.append)
    second = await hub.open_session(steps.append)
    activate = call("activate-skill", name="loan-calculator")
    loan = call("loan-calculator", **LOAN)

    assert "loan-calculator" in first.catalog
    assert names(first) == ["activate-skill"]
    assert "等额本息" in (await first.execute([activate]))[0]
    assert names(first) == ["activate-skill", "loan-calculator"]
    assert "需先激活" in (await second.execute([loan]))[0]

    # 即使模型将激活排在计算后面，也应先注册函数，再按原位置交回两个结果。
    calculation, instructions = await second.execute([loan, activate])
    assert "已激活" in instructions
    assert json.loads(calculation) == {"月供": 8704.13, "还款总额": 3133485.5, "总利息": 1133485.5}
    await first.execute([activate])
    assert names(first).count("loan-calculator") == 1
    assert "参数" in (await first.execute([call("loan-calculator", years=0)]))[0]
    await hub.close()


async def test_markdown_only_and_legacy_skill(monkeypatch, tmp_path):
    hub = ToolHub()
    session = await hub.open_session(print)
    result = await session.execute([call("activate-skill", name="meeting-summary")])
    assert "会议纪要" in result[0]
    assert names(session) == ["activate-skill"]
    await hub.close()

    monkeypatch.setenv("SKILLS_DIR", str(tmp_path))
    (tmp_path / "invalid.md").write_text("no header", encoding="utf-8")
    (tmp_path / "legacy.md").write_text(
        "---\nname: legacy\ndescription: 测试\ntools: [calculate-loan-payment]\n---\n计算贷款",
        encoding="utf-8-sig",
    )
    hub = ToolHub()
    steps = []
    session = await hub.open_session(steps.append)
    assert any("invalid.md" in step for step in steps)
    _, result = await session.execute(
        [
            call("activate-skill", name="legacy"),
            call("calculate-loan-payment", principal=1200, annualRate=0, years=1),
        ]
    )
    assert result == "无息贷款，每月需还 100.00 元"
    await hub.close()


async def test_remote_json_sse_and_concurrency(monkeypatch):
    """模拟没有本地程序、只接入远程 HTTP 的部署，包含通知和乱序完成。"""
    discovery_count = peak = concurrent = 0

    async def respond(request):
        nonlocal discovery_count, peak, concurrent
        assert request.headers["Authorization"] == "Bearer test-token"
        packet = json.loads(request.content)
        envelope = {"jsonrpc": "2.0", "id": packet["id"]}
        if packet["method"] == "tools/list":
            discovery_count += 1
            schema = {"name": "lookup", "inputSchema": {"type": "object"}}
            return httpx.Response(200, json={**envelope, "result": {"tools": [schema]}})

        concurrent += 1
        peak = max(peak, concurrent)
        index = packet["params"]["arguments"]["index"]
        await asyncio.sleep((10 - index) / 1000)
        concurrent -= 1
        message = {"content": [{"type": "text", "text": str(index)}]}
        data = json.dumps({**envelope, "result": message})
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=f'data: {{"method":"notice"}}\r\n\r\ndata: {data}\r\n\r\n',
        )

    monkeypatch.setenv("MCP_SERVER_PATH", "missing-file")
    monkeypatch.setenv("MCP_REMOTE_URL", "https://example.invalid/mcp")
    monkeypatch.setenv("MCP_REMOTE_TOKEN", "test-token")
    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(respond), **kw)
    )
    hub = ToolHub()
    try:
        first, second = await asyncio.gather(hub.open_session(print), hub.open_session(print))
        assert discovery_count == 1 and "lookup" in names(second)
        results = await first.execute([call("lookup", index=i) for i in range(8)])
        assert results == list(map(str, range(8)))
        assert peak == 4
    finally:
        await hub.close()


class FlakyTransport:
    def __init__(self):
        self.attempts = 0

    async def exchange(self, request):
        self.attempts += 1
        if self.attempts == 1:
            raise TransientError("临时中断")
        result = {"content": [{"type": "text", "text": "42"}]}
        return {"id": request["id"], "jsonrpc": "2.0", "result": result}

    async def close(self):
        pass


async def test_retry_is_limited_to_safe_local_reads(tmp_path):
    transport = FlakyTransport()
    local = client.McpClient(transport, local=True, workspace=tmp_path)
    assert await local.call("calculator", {}) == "42"
    assert transport.attempts == 2

    transport.attempts = 0
    with pytest.raises(TransientError):
        await local.call("write-file", {"path": "demo.txt", "content": "ok"})
    assert transport.attempts == 1

    transport.attempts = 0
    remote = client.McpClient(transport, local=False)
    with pytest.raises(TransientError):
        await remote.call("calculator", {})
    assert transport.attempts == 1


async def test_timeout_and_cancellation(monkeypatch):
    started = asyncio.Event()

    async def block(request):
        started.set()
        await asyncio.Event().wait()

    transport = FlakyTransport()
    transport.exchange = block
    remote = client.McpClient(transport, local=False)
    task = asyncio.create_task(remote.call("lookup", {}))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    monkeypatch.setattr(client, "CALL_TIMEOUT_SECONDS", 0.01)
    with pytest.raises(ToolError, match="超时"):
        await remote.call("lookup", {})


async def test_broken_remote_configuration_is_isolated(monkeypatch):
    """地址或令牌格式错误不能阻断正常聊天，也不能将配置值带进步骤日志。"""
    monkeypatch.setenv("MCP_REMOTE_URL", "https://example.invalid/mcp")
    monkeypatch.setenv("MCP_REMOTE_TOKEN", "invalid\nprivate-token")
    steps = []
    hub = ToolHub()
    session = await hub.open_session(steps.append)
    assert "activate-skill" in names(session)
    assert any("MCP_REMOTE_TOKEN" in step for step in steps)
    assert all("private-token" not in step for step in steps)
    await hub.close()


async def test_stdio_cancellation_reaps_child_and_can_restart(monkeypatch, tmp_path):
    """让一个真实子进程阻塞，验证取消后会回收它，下一次调用能重新建立管道。"""
    original = asyncio.create_subprocess_exec
    started = asyncio.Event()
    children = []
    script = """
import json, os, sys, time
request = json.loads(sys.stdin.readline())
if request["id"] == 1:
    time.sleep(30)
print(json.dumps({"id": request["id"], "leaked": "MCP_REMOTE_TOKEN" in os.environ}), flush=True)
"""

    async def launch(executable, **kwargs):
        proc = await original(executable, "-I", "-c", script, **kwargs)
        children.append(proc)
        started.set()
        return proc

    monkeypatch.setenv("MCP_REMOTE_TOKEN", "private-token")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    pipe = StdioTransport(Path(sys.executable), tmp_path)
    try:
        task = asyncio.create_task(pipe.exchange({"id": 1}))
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert children[0].returncode is not None
        assert await pipe.exchange({"id": 2}) == {"id": 2, "leaked": False}
    finally:
        await pipe.close()
    assert len(children) == 2 and all(child.returncode is not None for child in children)


def test_local_workspace_boundaries(tmp_path):
    home = tmp_path / "workspace"
    home.mkdir()
    path = home / "safe.txt"
    path.write_text("ok", encoding="utf-8")
    assert file_arguments(home, "read-file", {"path": str(path)})["path"] == "safe.txt"
    with pytest.raises(ToolError):
        file_arguments(home, "read-file", {"path": "../other.txt"})
    with pytest.raises(ToolError):
        file_arguments(home, "list-dir", {"path": str(tmp_path)})
    with pytest.raises(ToolError):
        file_arguments(home, "write-file", {"path": "safe.txt"})
    os.link(path, home / "hardlink.txt")
    with pytest.raises(ToolError):
        file_arguments(home, "write-file", {"path": "hardlink.txt", "content": "x"})


async def test_real_cpp_stdio(monkeypatch, tmp_path):
    """编译过 C++ 时，直接联调真实子进程；纯 Python 的 CI 可单独运行其余用例。"""
    executable = "mcp-server.exe" if os.name == "nt" else "mcp-server"
    binary = ROOT / "native/mcp-server/build/exe/mcp-server" / executable
    if not binary.is_file():
        pytest.skip("请先执行 npm run native:build")
    monkeypatch.setenv("MCP_SERVER_PATH", str(binary))
    hub = ToolHub()
    try:
        session = await hub.open_session(print)
        assert "calculator" in names(session)
        results = await session.execute(
            [
                call("calculator", a=6, b=7, op="mul"),
                call("calculator", a=6, b=0, op="div"),
                call("write-file", path="中文.txt", content="测试内容"),
            ]
        )
        assert results[0] == "6 mul 7 = 42"
        assert "除数不能为 0" in results[1]
        assert (tmp_path / "workspace/中文.txt").read_text(encoding="utf-8") == "测试内容"
        assert await session.execute([call("read-file", path="中文.txt")]) == ["测试内容"]
        directory = await session.execute([call("list-dir", path=".")])
        assert "中文.txt" in directory[0]
    finally:
        await hub.close()
