"""LangGraph 节点返回状态增量，跳转规则统一在 graph.py 中定义。"""

from typing import cast

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.runtime import Runtime
from pydantic import ValidationError

from ..deepseek_model import ModelError
from .prompts import Reflection, conversation, reflection_prompt
from .state import RunContext, State

MAX_ROUNDS = 6


async def prepare(state: State, runtime: Runtime[RunContext]) -> dict:
    """步骤 1。本地模式自动检索，企业模式由模型按需调用 knowledge_search。"""
    ctx = runtime.context
    question = state["question"]
    # 1. 本地模式保留自动检索兼容；企业模式通过 ToolHub 的 knowledge_search 按需调用。
    matches: list[dict] = []
    if ctx.knowledge.mode == "local":
        try:
            matches = await ctx.knowledge.search(question, limit=4)
        except ValueError as error:
            matches = []
            ctx.step(f"知识库检索失败，本轮未使用文档。{error}")
    if matches:
        sources = "、".join(dict.fromkeys(item["source"] for item in matches))
        ctx.step(f"知识库命中 {len(matches)} 个片段，来源为 {sources}")
    try:
        memory = await ctx.knowledge.recall(question, limit=5)
    except ValueError:
        memory = []
        ctx.step("无法读取本地记忆，本轮已跳过")
    # 2. 原始问题单独保存在图状态中，避免反思时把检索到的内容当成用户请求。
    messages = conversation(question, state["history"], ctx.tools.catalog, memory, matches)
    return {"messages": messages, "facts": [], "rounds": 0}


async def _complete(
    ctx: RunContext, messages: list[BaseMessage], *, tools=False, stream=True
) -> AIMessage:
    """模型调用统一计量。工具目录按轮获取，因此激活后无需重建整张图。"""
    ctx.prompt_chars += sum(len(message.text) for message in messages)
    return await ctx.model.complete(
        messages, ctx.tools.schemas if tools else [], ctx.token if stream else None
    )


async def ask(state: State, runtime: Runtime[RunContext]) -> dict:
    """步骤 2。发送问题、历史和当前可用工具，接收文字或工具请求。"""
    answer = await _complete(runtime.context, state["messages"], tools=True)
    return {
        "messages": [*state["messages"], answer],
        "rounds": state["rounds"] + 1,
        "reply": str(answer.text) or "（空回复）",
    }


async def execute(state: State, runtime: Runtime[RunContext]) -> dict:
    """步骤 3。激活技能、并发执行普通工具，再按调用 ID 配对。"""
    ctx = runtime.context
    calls = cast(AIMessage, state["messages"][-1]).tool_calls
    ctx.calls.update(call["name"] for call in calls)
    texts = await ctx.tools.execute(calls)
    messages = []
    results = []
    for call, text in zip(calls, texts, strict=True):
        messages.append(ToolMessage(content=text, tool_call_id=call["id"]))
        # 只有真实的工具执行结果需要反思。激活 Skill 得到的说明直接留在上下文中。
        if call["name"] != "activate-skill":
            results.append(f"[{call['name']}] {text}")
    return {"messages": [*state["messages"], *messages], "results": results}


async def reflect(state: State, runtime: Runtime[RunContext]) -> dict:
    """步骤 4。反思失败时保留工具结果，按普通工具循环继续处理。"""
    ctx = runtime.context
    ctx.reflections += 1
    # 1. 反思的 JSON 不通过 token 事件展示给用户。
    try:
        prompt = reflection_prompt(state["question"], state["facts"], state["results"])
        answer = await _complete(ctx, prompt, stream=False)
        reflection = Reflection.parse(answer.text)
    except (ModelError, ValidationError):
        ctx.step("反思不可用，继续根据工具原始结果回答")
        return {"continue_research": True}

    # 2. 合并事实。写入本地记忆失败不影响本次回答。
    facts = list(dict.fromkeys([*state["facts"], *reflection.learnings]))
    new_facts = facts[len(state["facts"]) :]
    if new_facts:
        try:
            await ctx.knowledge.remember(new_facts)
        except ValueError:
            ctx.step("本次事实仅保留在当前请求中，未写入本地记忆")
    ctx.step(f"反思新增 {len(new_facts)} 条知识，继续 = {str(reflection.shouldContinue).lower()}")

    # 3. 后续模型仍能看到原始结果，同时附上已知事实和追问方向。
    messages = state["messages"]
    guidance = [*new_facts]
    if reflection.shouldContinue:
        guidance.extend(reflection.followUpQuestions)
    if guidance:
        messages = [*messages, HumanMessage("本轮整理的参考信息：\n" + "\n".join(guidance))]
    return {"facts": facts, "messages": messages, "continue_research": reflection.shouldContinue}


async def finalize(state: State, runtime: Runtime[RunContext]) -> dict:
    """步骤 5。关闭工具选项，保留原始结果和文档来源，流式生成最终答复。"""
    ctx = runtime.context
    ctx.finished_early = True
    ctx.step("信息已足够，生成最终答复")
    prompt = [*state["messages"], HumanMessage("请依据已有结果和资料，用中文回答原始问题。")]
    answer = await _complete(ctx, prompt)
    return {"reply": str(answer.text) or "（空回复）"}


async def exhausted(state: State) -> dict:
    """步骤 6。停止无限循环，返回可操作的提示。"""
    return {"reply": f"（已达最大 {state['rounds']} 轮工具调用上限，请尝试更明确的问题）"}
