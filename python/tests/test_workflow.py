"""覆盖图的分支、模型降级和应用异常路径，不访问网络。"""

from unittest.mock import AsyncMock

import httpx
import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage

from desktop_agent.deepseek_model import DeepSeekModel, ModelError, _validate_message
from desktop_agent.knowledge import KnowledgeBase
from desktop_agent.workflow.graph import Agent
from desktop_agent.workflow.nodes import MAX_ROUNDS


@pytest.fixture
async def agent(tmp_path, monkeypatch):
    for key in (
        "AGENT_PROJECT_DIR",
        "AGENT_RESOURCES_DIR",
        "MCP_SERVER_PATH",
        "MCP_CPP_EXE",
        "MCP_CPP_CONFIG_EXE",
        "MCP_CPP_PROJECT_DIR",
        "MCP_REMOTE_URL",
        "KNOWLEDGE_API_URL",
        "SKILLS_DIR",
        "AGENT_REFLECTION",
        "DEEPSEEK_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    instance = Agent(KnowledgeBase(tmp_path))
    try:
        yield instance
    finally:
        await instance.close()


def tool(tool_name="unknown", **args):
    return AIMessage(content="", tool_calls=[{"id": "one", "name": tool_name, "args": args}])


async def test_no_key_still_allows_documents(agent):
    assert (await agent.knowledge.list_documents())["documents"] == []
    with pytest.raises(ModelError, match="DEEPSEEK_API_KEY"):
        await agent.run("你好", [], lambda *_: None)


async def test_service_failure_retains_history_without_switching_store(agent):
    agent.knowledge.search = AsyncMock(side_effect=ValueError("服务暂不可用"))
    agent.model.complete = AsyncMock(return_value=AIMessage(content="直接回答"))
    history = [
        {"role": "user", "content": "上次问题"},
        {"role": "assistant", "content": "上次答复"},
    ]
    result = await agent.run("本次问题", history, lambda *_: None)
    messages = agent.model.complete.await_args.args[0]
    assert [m.content for m in messages[1:]] == ["上次问题", "上次答复", "本次问题"]
    assert "服务暂不可用" in "".join(result["steps"])
    assert result["metrics"]["toolCalls"] == 0
    assert result["reply"] == "直接回答"


async def test_round_limit_and_activation_only(agent):
    agent.model.complete = AsyncMock(return_value=tool("activate-skill", name="meeting-summary"))
    result = await agent.run("开会", [], lambda *_: None)
    assert "上限" in result["reply"]
    assert result["metrics"]["rounds"] == MAX_ROUNDS
    assert result["metrics"]["duplicateToolCalls"] == MAX_ROUNDS - 1
    assert result["metrics"]["reflectionCalls"] == 0


@pytest.mark.parametrize("reflection", [AIMessage(content="无效 JSON"), ModelError("模型超时")])
async def test_bad_reflection_keeps_original_tool_messages(agent, reflection):
    agent.model.complete = AsyncMock(side_effect=[tool(), reflection, AIMessage(content="已恢复")])
    result = await agent.run("问答", [], lambda *_: None)
    assert result["reply"] == "已恢复"
    assert result["metrics"]["reflectionCalls"] == 1
    assert "未知工具" in agent.model.complete.await_args.args[0][-1].content


async def test_reflection_can_be_disabled(agent):
    agent.reflect = False
    agent.model.complete = AsyncMock(side_effect=[tool(), AIMessage(content="下一轮")])
    result = await agent.run("问答", [], lambda *_: None)
    assert result["metrics"]["reflectionCalls"] == 0
    assert result["metrics"]["rounds"] == 2


def test_incomplete_tool_call_never_executes():
    chunk = AIMessageChunk(
        content="",
        tool_call_chunks=[
            {"name": "write-file", "id": "1", "index": 0, "args": '{"path":"memo.md"'}
        ],
    )
    with pytest.raises(ModelError):
        _validate_message(chunk)


@pytest.mark.parametrize("after_token", [True, False])
async def test_retry_only_before_output(monkeypatch, after_token):
    attempts = []
    tokens = []

    class Stream:
        async def astream(self, messages):
            attempts.append(messages)
            if len(attempts) == 1:
                if after_token:
                    yield AIMessageChunk(content="已发")
                raise httpx.ReadTimeout("模拟断开")
            yield AIMessageChunk(content="成功")

    model = DeepSeekModel()
    monkeypatch.setattr(model, "_connect", Stream)
    call = model.complete([HumanMessage("问题")], [], tokens.append)
    if after_token:
        with pytest.raises(ModelError):
            await call
        assert len(attempts) == 1 and tokens == ["已发"]
    else:
        assert (await call).content == "成功"
        assert len(attempts) == 2 and tokens == ["成功"]
