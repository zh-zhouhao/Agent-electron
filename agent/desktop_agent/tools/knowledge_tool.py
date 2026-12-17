"""把知识库检索封装为本地 Agent 可调用的 knowledge_search 工具。"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from .mcp.transports import ToolError

if TYPE_CHECKING:
    from ..knowledge import KnowledgeBase


class KnowledgeToolClient:
    """实现 ToolClient 协议，模型决定何时检索知识库。"""

    local = True

    def __init__(self, knowledge: KnowledgeBase) -> None:
        self._knowledge = knowledge

    async def discover(self) -> list[dict]:
        return [
            {
                "name": "knowledge_search",
                "description": (
                    "检索当前配置的企业或本地知识库，返回带文件名、片段和引用信息的资料。"
                    "涉及公司制度、手册、产品资料或用户上传文档时调用。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "需要检索的问题或关键词",
                        },
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 10,
                            "default": 5,
                            "description": "返回片段数量上限",
                        },
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            }
        ]

    async def call(self, name: str, args: dict) -> str:
        if name != "knowledge_search":
            raise ToolError("未知知识库工具")
        query = args.get("query")
        if not isinstance(query, str) or not query.strip() or len(query) > 4000:
            raise ToolError("query 必须是非空字符串，且不超过 4000 字符")
        limit = args.get("limit", 5)
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 10:
            raise ToolError("limit 必须是 1 到 10 之间的整数")
        try:
            matches = await self._knowledge.search(query.strip(), limit)
        except ValueError as error:
            raise ToolError(str(error)) from None
        if not matches:
            return "知识库未检索到相关片段。"
        return json.dumps({"results": matches}, ensure_ascii=False)

    async def close(self) -> None:
        return None
