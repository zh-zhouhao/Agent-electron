"""本地 Agent 的流程入口。阅读顺序是 build_graph → 路由函数 → nodes.py。"""

import os
from collections.abc import Callable
from typing import cast

from langchain_core.messages import AIMessage
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from ..deepseek_model import DeepSeekModel
from ..knowledge import KnowledgeBase
from ..tools import ToolHub
from . import nodes
from .state import RunContext, State


def _after_model(state: State) -> str:
    answer = cast(AIMessage, state["messages"][-1])
    return "execute" if answer.tool_calls else END


def _next_round(state: State) -> str:
    return "ask" if state["rounds"] < nodes.MAX_ROUNDS else "exhausted"


def _after_tools(state: State, runtime: Runtime[RunContext]) -> str:
    # 单独激活技能只更新可用工具。下一轮由模型根据技能说明决定调用参数。
    if state["results"] and runtime.context.reflection_enabled:
        return "reflect"
    return _next_round(state)


def _after_reflection(state: State) -> str:
    return _next_round(state) if state["continue_research"] else "finalize"


def build_graph():
    """只编译一次。每次 ainvoke 传入新状态和请求上下文。"""
    graph = StateGraph(State, context_schema=RunContext)
    for node in (
        nodes.prepare,
        nodes.ask,
        nodes.execute,
        nodes.reflect,
        nodes.finalize,
        nodes.exhausted,
    ):
        graph.add_node(node)

    # LangGraph 工作流
    #
    #       ┌───────────────────────┐
    #       │ START                 │
    #       └───────────┬───────────┘
    #                   ▼
    #       ┌───────────────────────┐
    #       │ prepare · 准备上下文  │
    #       └───────────┬───────────┘
    #                   ▼
    #       ┌───────────────────────┐
    # ┌────▶│ ask · 请求模型        ├── 无工具请求 ──▶ END
    # │     └───────────┬───────────┘
    # │                 │ 有工具请求
    # │                 ▼
    # │     ┌───────────────────────┐
    # │     │ execute · 执行工具    ├── 其余情况 ────────────┐
    # │     └───────────┬───────────┘                        │
    # │                 │ 有普通工具结果且开启反思           │
    # │                 ▼                                    │
    # │     ┌───────────────────────┐                        │
    # │     │ reflect · 判断信息    ├── 需要继续 ────────────┤
    # │     └───────────┬───────────┘                        ▼
    # │                 │ 信息足够                 ┌───────────────────┐
    # │                 ▼                          │ _next_round()     │
    # │     ┌───────────────────────┐              └─────────┬─────────┘
    # │     │ finalize · 生成答复   │                        ├── 达到上限 ──▶ exhausted ──▶ END
    # │     └───────────┬───────────┘                        │
    # │                 ▼                                    │
    # │                END                                   │
    # └─────────────── 尚有轮次，回到 ask ───────────────────┘

    # 1. 检索后询问模型，直接回答时结束。
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "ask")
    graph.add_conditional_edges("ask", _after_model, ["execute", END])
    # 2. 模型要求调用工具时执行。普通工具可以进入反思，单独激活技能则跳过反思。
    graph.add_conditional_edges("execute", _after_tools, ["reflect", "ask", "exhausted"])
    graph.add_conditional_edges("reflect", _after_reflection, ["finalize", "ask", "exhausted"])
    # 3. 信息足够与轮数耗尽是两条独立的结束路径。
    graph.add_edge("finalize", END)
    graph.add_edge("exhausted", END)
    return graph.compile()


class Agent:
    def __init__(self, knowledge: KnowledgeBase):
        self.knowledge = knowledge
        self.model = DeepSeekModel()
        self.hub = ToolHub(knowledge)
        self.graph = build_graph()
        self.reflect = os.getenv("AGENT_REFLECTION", "true").lower() not in {"0", "false"}

    async def run(
        self, message: str, history: list[dict], emit: Callable[[str, str], None]
    ) -> dict:
        steps: list[str] = []

        def step(text: str) -> None:
            # 步骤立即推送，最终结果同时附带完整步骤，供界面统一刷新。
            steps.append(text)
            emit("step", text)

        session = await self.hub.open_session(step)
        context = RunContext(
            self.model,
            self.knowledge,
            session,
            lambda text: emit("token", text),
            step,
            self.reflect,
        )
        result = await self.graph.ainvoke(
            {"question": message, "history": history},
            context=context,
            config={"recursion_limit": 3 * nodes.MAX_ROUNDS + 6},
        )
        return {
            "reply": result["reply"],
            "steps": steps,
            "metrics": context.metrics(result["rounds"]),
        }

    async def close(self) -> None:
        await self.hub.close()
        await self.model.close()
