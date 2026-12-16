"""区分图节点间传递的业务数据与单次运行持有的资源。"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypedDict

from langchain_core.messages import BaseMessage

from ..deepseek_model import DeepSeekModel
from ..knowledge import KnowledgeBase
from ..tools import ToolSession


class State(TypedDict):
    question: str
    history: list[dict]
    messages: list[BaseMessage]
    facts: list[str]
    rounds: int
    results: list[str]
    continue_research: bool
    reply: str


@dataclass
class RunContext:
    """连接可在进程内复用。技能、回调、计数器必须按请求隔离。"""

    model: DeepSeekModel
    knowledge: KnowledgeBase
    tools: ToolSession
    token: Callable[[str], None]
    step: Callable[[str], None]
    reflection_enabled: bool
    calls: Counter[str] = field(default_factory=Counter)
    reflections: int = 0
    prompt_chars: int = 0
    finished_early: bool = False

    def metrics(self, rounds: int) -> dict:
        return {
            "rounds": rounds,
            "toolCalls": self.calls.total(),
            "duplicateToolCalls": self.calls.total() - len(self.calls),
            "reflectionCalls": self.reflections,
            "estimatedPromptChars": self.prompt_chars,
            "finishedEarly": self.finished_early,
        }
