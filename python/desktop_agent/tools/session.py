"""单次 Agent 请求的工具调用。模型决定调用什么，Python 负责实际执行和结果配对。"""

import asyncio
import json
from collections.abc import Callable

from .mcp.transports import ToolError
from .skill_catalog import ACTIVATE, REGISTRY, LocalTool, Skill, activation_schema
from .tool_client import ToolClient


class ToolSession:
    def __init__(
        self,
        skills: dict[str, Skill],
        routes: dict[str, ToolClient],
        functions: dict[str, dict],
        slots: asyncio.Semaphore,
        step: Callable[[str], None],
    ) -> None:
        self._skills = skills
        self._routes: dict[str, ToolClient] = routes
        self._functions = functions
        self._slots = slots
        self._step = step
        self._active: dict[str, LocalTool] = {}
        if skills:
            self._functions[ACTIVATE] = activation_schema(skills)

    @property
    def catalog(self) -> str:
        """初始提示词只需名称和简介，完整操作说明等待模型主动激活。"""
        return "\n".join(f"- {skill.name}：{skill.description}" for skill in self._skills.values())

    @property
    def schemas(self) -> list[dict]:
        """每轮取最新的 OpenAI 函数定义，已激活工具从下一次请求开始可见。"""
        return [{"type": "function", "function": item} for item in self._functions.values()]

    async def execute(self, calls: list[dict]) -> list[str]:
        """接收 LangChain AIMessage.tool_calls，返回顺序与调用 ID 的顺序一致。"""
        # 1. 串行处理 activate-skill。若本轮只收到激活，绝不自行推断参数执行计算。
        results = [""] * len(calls)
        ordinary: list[int] = []
        for index, call in enumerate(calls):
            if not isinstance(call.get("name"), str) or not isinstance(call.get("args"), dict):
                results[index] = "工具执行出错：请提供工具名和 JSON 对象参数"
            elif call["name"] == ACTIVATE:
                results[index] = self._activate(call["args"].get("name"))
            else:
                ordinary.append(index)

        # 2. 并发调度本轮已明确请求的工具，包括刚注册的专属工具。
        texts = await asyncio.gather(*(self._execute_one(calls[index]) for index in ordinary))

        # 3. 按原始位置返还结果，不受并发完成顺序影响。
        for index, text in zip(ordinary, texts, strict=True):
            results[index] = text
        return results

    def _activate(self, name: object) -> str:
        """函数按名称去重。Markdown 只声明步骤时，返回正文即可。"""
        if not isinstance(name, str) or name not in self._skills:
            return "工具执行出错：未知技能，请从目录中选择"
        skill = self._skills[name]
        self._step(f"→ 激活技能 {name}")
        for tool_name in skill.tools:
            tool = REGISTRY[tool_name]
            self._active[tool_name] = tool
            self._functions[tool_name] = {
                "name": tool_name,
                "description": tool.description,
                "parameters": tool.parameters.model_json_schema(),
            }
        self._step(f"已加载技能「{name}」的 {len(skill.tools)} 个工具")
        return f"技能「{name}」已激活，按以下步骤执行：\n{skill.instructions}"

    async def _execute_one(self, call: dict) -> str:
        """优先走已激活的本地实现，其余通过本次发现的 MCP 路由调用。"""
        name, args = call["name"], call["args"]
        # 1. 界面只展示计算类示例的入参和结果，避免把文件内容和远端业务数据写进日志。
        preview = name in self._active or (
            name in {"calculator", "prime-count", "get-current-time"}
            and name in self._routes
            and self._routes[name].local
        )
        detail = f"({json.dumps(args, ensure_ascii=False)[:300]})" if preview else ""
        self._step(f"→ 调用工具 {name}{detail}")

        # 2. 所有会话共享并发配额。取消时 async with 自动释放，并让取消信号传回工作流。
        try:
            async with self._slots:
                if name in self._active:
                    result = self._active[name].handler(args)
                elif name in self._routes:
                    result = await self._routes[name].call(name, args)
                else:
                    raise ToolError("未知工具，专属工具需先激活相应技能")
        except ToolError as error:
            result = f"工具执行出错：{error}"
        except (ValueError, TypeError, ArithmeticError, OSError):
            result = "工具执行出错：请检查参数及文件访问权限"

        # 3. 分开限制模型上下文与界面日志的长度，防止大文件挤占整轮对话。
        if result.startswith("工具执行出错"):
            self._step(f"✗ {name} 调用失败")
        else:
            self._step(f"结果：{result[:500]}" if preview else f"✓ {name} 调用完成")
        return result if len(result) <= 12000 else result[:12000] + "\n（工具结果已截断）"
