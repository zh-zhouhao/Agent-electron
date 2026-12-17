"""Markdown 与 PDF 解析器。"""

from __future__ import annotations

import io
from pathlib import PurePosixPath
from typing import Protocol

from pypdf import PdfReader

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


class PdfParser:
    """提取文本 PDF 的页面内容并插入页码标记，扫描件 OCR 留待后续解析适配器。"""

    def parse(self, name: str, data: bytes) -> str:
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise DocumentParseError("暂不支持加密 PDF")
            title = PurePosixPath(name).stem or "PDF 文档"
            parts = [f"# {title}"]
            extracted_pages = 0
            for page_number, page in enumerate(reader.pages, start=1):
                text = (page.extract_text() or "").strip()
                if not text:
                    continue
                extracted_pages += 1
                parts.append(f"<!-- page:{page_number} -->\n\n{text}")
            if extracted_pages == 0:
                raise DocumentParseError("PDF 未提取到文本，扫描件需要 OCR 解析能力")
            return normalize_markdown("\n\n".join(parts))
        except DocumentParseError:
            raise
        except Exception as error:  # noqa: BLE001 - pypdf 异常类型较多
            raise DocumentParseError("PDF 文档解析失败") from error


class ParserRegistry:
    def __init__(self) -> None:
        self._markdown = MarkdownParser()
        self._pdf = PdfParser()

    def parse(self, name: str, data: bytes) -> str:
        suffix = PurePosixPath(name).suffix.casefold()
        if suffix in {".md", ".markdown"}:
            return self._markdown.parse(name, data)
        if suffix == ".pdf":
            return self._pdf.parse(name, data)
        raise DocumentParseError("不支持的文档格式")
