"""跨进程验收。使用临时目录和本地 SSE 服务，不依赖用户配置和真实模型账户。"""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SUFFIX = ".exe" if os.name == "nt" else ""


def tool(name: str, arguments: dict) -> list[dict]:
    """刻意拆分调用参数，验证 LangChain 能恢复流式 tool_calls。"""
    raw = json.dumps(arguments)
    call = {
        "index": 0,
        "id": name,
        "type": "function",
        "function": {"name": name, "arguments": raw[:5]},
    }
    rest = {"index": 0, "function": {"arguments": raw[5:]}}
    return [{"tool_calls": [call]}, {"tool_calls": [rest]}]


class FakeModel:
    """依次返回激活、贷款、可选 C++ 计算、反思、收尾分片。"""

    def __init__(self, native: bool):
        self.requests = []
        self.turns = [
            tool("activate-skill", {"name": "loan-calculator"}),
            tool("loan-calculator", {"principal": 2000000, "annualRate": 3.25, "years": 30}),
            [{"content": '{"learnings":["月供 8704.13"],"shouldContinue":false}'}],
            [{"content": "月供 "}, {"content": "8704.13"}],
        ]
        if native:
            extra = tool("calculator", {"a": 6, "b": 7, "op": "mul"})
            for delta, item in zip(self.turns[1], extra, strict=True):
                item["tool_calls"][0]["index"] = 1
                delta["tool_calls"].extend(item["tool_calls"])

    async def handle(self, reader, writer):
        try:
            headers = (await reader.readuntil(b"\r\n\r\n")).decode("ascii").lower()
            length = int(headers.split("content-length:")[1].splitlines()[0])
            self.requests.append(json.loads(await reader.readexactly(length)))
            deltas = self.turns.pop(0)
            reason = "tool_calls" if "tool_calls" in deltas[0] else "stop"
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n"
            )
            for i, delta in enumerate([*deltas, {}]):
                choice = {
                    "index": 0,
                    "delta": delta,
                    "finish_reason": reason if i == len(deltas) else None,
                }
                frame = {
                    "id": "offline",
                    "model": "deepseek-flash",
                    "created": 1,
                    "object": "chat.completion.chunk",
                    "choices": [choice],
                }
                writer.write(f"data: {json.dumps(frame)}\n\n".encode())
            writer.write(b"data: [DONE]\n\n")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()


async def request(child, command, **payload):
    key = command
    line = {"v": 1, "requestId": key, "command": command, "payload": payload}
    child.stdin.write(json.dumps(line).encode() + b"\n")
    await child.stdin.drain()
    events = []
    async with asyncio.timeout(40):
        while True:
            raw = await child.stdout.readline()
            assert raw, "Agent 在返回结果前退出"
            event = json.loads(raw)
            assert event["v"] == 1 and event["requestId"] == key
            assert event["type"] != "error", event
            if event["type"] == "done":
                return event["data"], events
            events.append((event["type"], event["data"]))


async def test_sidecar(tmp_path):
    # 1. 常规测试走源码。打包时切换到解包目录，验证没有依赖开发机解释器和源码。
    resources = os.getenv("TEST_AGENT_RESOURCES")
    if resources:
        root = Path(resources).resolve()
        command = [str(root / "agent" / f"desktop-agent{SUFFIX}")]
        native = root / "native" / f"mcp-server{SUFFIX}"
        assert native.is_file()
        skills = root / "skills"
        location = {"AGENT_RESOURCES_DIR": str(root)}
    else:
        command = [sys.executable, "-m", "desktop_agent"]
        root = ROOT.parent
        name = f"mcp-server{SUFFIX}"
        native = root / "native" / "mcp-server" / "build" / "exe" / "mcp-server" / name
        if not native.is_file():
            native = root / ".packaging" / "native" / name
        skills = ROOT / "skills"
        location = {"AGENT_PROJECT_DIR": str(root)}

    model = FakeModel(native.is_file())
    async with await asyncio.start_server(model.handle, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        keep = {"PATH", "TEMP", "TMP", "SYSTEMROOT", "WINDIR", "HOME", "USERPROFILE"}
        env = {key: value for key, value in os.environ.items() if key.upper() in keep}
        env.update(
            **location,
            AGENT_DATA_DIR=str(tmp_path),
            SKILLS_DIR=str(skills),
            DEEPSEEK_API_KEY="test-only",
            DEEPSEEK_BASE_URL=f"http://127.0.0.1:{port}",
            MCP_FILES_ROOT=str(tmp_path / "files"),
            NO_PROXY="localhost,127.0.0.1",
        )
        child = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            env=env,
            cwd=tmp_path if resources else ROOT,
        )
        try:
            # 2. 真正加载向量扩展、导入中文文档，再通过 LangGraph 调用模型与工具。
            listing, _ = await request(
                child, "knowledge.import", name="贷款.md", text="蓝湾贷款业务编号 ZX935"
            )
            assert listing["documents"][0]["chunks"] == 1
            result, events = await request(child, "chat", message="蓝湾贷款的月供是多少？")
            assert result["reply"] == "月供 8704.13"
            assert [data for kind, data in events if kind == "token"] == ["月供 ", "8704.13"]
            assert [data for kind, data in events if kind == "step"] == result["steps"]
            assert result["metrics"]["finishedEarly"] and result["metrics"]["rounds"] == 2
            assert len(model.requests) == 4
            first, second, review, last = model.requests
            assert "ZX935" in first["messages"][-1]["content"]
            assert "贷款.md" in first["messages"][-1]["content"]
            assert "loan-calculator" not in [item["function"]["name"] for item in first["tools"]]
            assert "loan-calculator" in [item["function"]["name"] for item in second["tools"]]
            assert "8704.13" in review["messages"][-1]["content"]
            if native.is_file():
                assert "[calculator]" in review["messages"][-1]["content"]
                assert "42" in review["messages"][-1]["content"]
            assert not review.get("tools") and not last.get("tools")
            assert (tmp_path / "knowledge.json").is_file()
        finally:
            # 3. 模拟 Electron 正常退出，超时时主动回收测试创建的进程。
            child.stdin.close()
            try:
                assert await asyncio.wait_for(child.wait(), 8) == 0
            except TimeoutError:
                child.kill()
                await child.wait()
                pytest.fail("关闭 stdin 后 Agent 没有退出")
