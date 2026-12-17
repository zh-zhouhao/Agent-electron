"""供 Agent 工作流和文档管理界面共用的知识库入口。"""

import asyncio
import os
import re
import sqlite3
from collections.abc import Callable
from pathlib import Path

from knowledge_core.documents import MarkdownDocument
from knowledge_core.sqlite_store import LocalDocuments

from .reflection_memory import ReflectionMemory
from .remote_client import RemoteDocuments


async def _in_worker[**P, T](operation: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    """将文件、数据库和分块计算移出事件循环，避免暴露用户目录和 SQL 细节。"""
    try:
        return await asyncio.to_thread(operation, *args, **kwargs)
    except (OSError, sqlite3.Error):
        raise ValueError("本地知识库读写失败，请检查目录权限、可用空间和数据库状态。") from None


class KnowledgeBase:
    """文档只写入当前配置的后端。反思记忆始终在本地读写。"""

    def __init__(self, data_dir: Path):
        url = os.environ.get("KNOWLEDGE_API_URL", "").strip()
        token = os.environ.get("KNOWLEDGE_API_TOKEN", "").strip()
        workspace_id = os.environ.get("KNOWLEDGE_WORKSPACE_ID", "").strip() or None
        self._remote = RemoteDocuments(url, token, workspace_id) if url else None
        self._local = LocalDocuments(data_dir)
        self._memory = ReflectionMemory(data_dir)

    @property
    def mode(self) -> str:
        return "remote" if self._remote else "local"

    async def import_document(self, name: str, text: str) -> dict:
        """1. 校验文件名、格式和大小。2. 在选中的后端建立索引。3. 返回最新列表。"""
        doc = await _in_worker(MarkdownDocument.parse, name, text)
        if self._remote:
            documents = await self._remote.import_document(doc)
        else:
            documents = await _in_worker(self._local.import_document, doc)
        return {"mode": self.mode, "documents": documents}

    async def import_bytes(self, name: str, data: bytes, content_type: str) -> dict:
        """接收 Electron 读取的 PDF 或 Markdown 原文件，企业模式走服务端导入流水线。"""
        if self._remote:
            documents = await self._remote.import_bytes(name, data, content_type)
            return {"mode": self.mode, "documents": documents}
        lowered = name.casefold()
        if lowered.endswith((".pdf",)):
            raise ValueError("PDF 文档需要连接企业知识服务后才能导入。")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("本地模式只支持 UTF-8 编码的 Markdown 文档。") from None
        return await self.import_document(name, text)

    async def list_documents(self) -> dict:
        if self._remote:
            documents = await self._remote.list_documents()
        else:
            documents = await _in_worker(self._local.list_documents)
        return {"mode": self.mode, "documents": documents}

    async def delete_document(self, id: str) -> dict:
        # ID 由界面回传，拼接远程路径前再次约束格式。
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", id):
            raise ValueError("文档标识无效。")
        if self._remote:
            documents = await self._remote.delete_document(id)
        else:
            documents = await _in_worker(self._local.delete_document, id)
        return {"mode": self.mode, "documents": documents}

    async def search(self, query: str, limit: int = 5) -> list[dict]:
        """返回带来源的片段，约束单次检索量，避免意外撑满模型上下文。"""
        if not query.strip() or limit <= 0:
            return []
        limit = min(limit, 20)
        if self._remote:
            return await self._remote.search(query, limit)
        return await _in_worker(self._local.search, query, limit)

    async def recall(self, query: str, limit: int = 5) -> list[str]:
        return await _in_worker(self._memory.recall, query, max(0, limit))

    async def remember(self, facts: list[str]) -> None:
        await _in_worker(self._memory.remember, facts)
