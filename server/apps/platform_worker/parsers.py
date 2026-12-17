"""Markdown 解析器。"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Protocol

from packages.rag_core import normalize_markdown


class DocumentParseError(RuntimeError):
    """文档格式错误或没有可提取文本，属于不可重试错误。"""


class DocumentParser(Protocol):
    def parse(self, name: str, data: bytes) -> str: ...


class MarkdownParser:
    def parse(self, name: str, data: bytes) -> str:
        del name
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise DocumentParseError("Markdown 文档必须是 UTF-8 编码") from error
        if not text.strip():
            raise DocumentParseError("Markdown 文档内容为空")
        return normalize_markdown(text)


class ParserRegistry:
    def __init__(self) -> None:
        self._markdown = MarkdownParser()

    def parse(self, name: str, data: bytes) -> str:
        suffix = PurePosixPath(name).suffix.casefold()
        if suffix in {".md", ".markdown"}:
            return self._markdown.parse(name, data)
        raise DocumentParseError("仅支持 Markdown 文档")
