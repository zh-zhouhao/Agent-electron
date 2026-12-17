"""面向标题层级的 Markdown 语义切片。"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

from .text import normalize_markdown

_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*$")
_PAGE_MARKER_RE = re.compile(r"^\s*<!--\s*page:(\d+)\s*-->\s*$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_HTML_TABLE_RE = re.compile(r"<table\b.*?</table>", re.IGNORECASE | re.DOTALL)
_MD_TABLE_RE = re.compile(
    r"((?:^[ \t]*\|.*\|[ \t]*\n)"
    r"(?:^[ \t]*\|[ \t]*[-:]+[-| :]*\|[ \t]*\n)"
    r"(?:^[ \t]*\|.*\|[ \t]*(?:\n|$))*)",
    re.MULTILINE,
)
_SENTENCE_SEPARATORS = (
    "\n\n",
    "\n",
    "。",
    "！",
    "？",
    "；",
    ". ",
    "! ",
    "? ",
    "; ",
    "，",
    " ",
)


@dataclass(frozen=True, slots=True)
class Chunk:
    """进入向量索引的最小片段，保留标题路径与页码来源。"""

    index: int
    title: str
    parent_title: str
    content: str
    page_start: int | None = None
    page_end: int | None = None


def build_chunk_id(document_id: str, version: int, chunk_index: int) -> str:
    """使用文档版本与片段序号生成稳定主键，重试时覆盖同一向量记录。"""
    raw = f"{document_id}:{version}:{chunk_index}".encode()
    return "chk_" + hashlib.sha256(raw).hexdigest()[:32]


class MarkdownTableLinearizer:
    """把 HTML 或 Markdown 表格转换成保留行列关系的线性文本。"""

    @classmethod
    def process(cls, content: str) -> str:
        result = _HTML_TABLE_RE.sub(cls._replace_html_table, content)
        return _MD_TABLE_RE.sub(cls._replace_md_table, result)

    @classmethod
    def _replace_html_table(cls, match: re.Match[str]) -> str:
        soup = BeautifulSoup(match.group(0), "html.parser")
        table = soup.find("table")
        if table is None:
            return match.group(0)
        rows = table.find_all("tr")
        if not rows:
            return match.group(0)
        grid: list[list[str]] = [[] for _ in rows]
        for row_index, row in enumerate(rows):
            column = 0
            for cell in row.find_all(["td", "th"]):
                while column < len(grid[row_index]) and grid[row_index][column]:
                    column += 1
                rowspan = _safe_span(cell.get("rowspan"))
                colspan = _safe_span(cell.get("colspan"))
                text = cell.get_text(separator=" ", strip=True)
                for target_row in range(row_index, row_index + rowspan):
                    while len(grid) <= target_row:
                        grid.append([])
                    while len(grid[target_row]) < column + colspan:
                        grid[target_row].append("")
                    for target_column in range(column, column + colspan):
                        grid[target_row][target_column] = text
                column += colspan
        return cls._grid_to_text(grid, first_row_header=bool(table.find_all("th")))

    @classmethod
    def _replace_md_table(cls, match: re.Match[str]) -> str:
        rows: list[list[str]] = []
        for line in match.group(0).strip().split("\n"):
            if re.match(r"^[ \t]*\|[ \t\-|:]+\|[ \t]*$", line):
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            rows.append(cells)
        return cls._grid_to_text(rows, first_row_header=True)

    @staticmethod
    def _grid_to_text(grid: list[list[str]], *, first_row_header: bool) -> str:
        if not grid or not any(grid):
            return ""
        column_count = max(len(row) for row in grid)
        normalized = [row + [""] * (column_count - len(row)) for row in grid]
        if not first_row_header and column_count == 2:
            lines = []
            for key, value in normalized:
                if key or value:
                    lines.append(f"- 【{key or '未知属性'}】：{value or '无'}。")
            return "\n".join(lines)

        headers = normalized[0]
        lines = []
        for row in normalized[1:]:
            if not any(row):
                continue
            subject = row[0] or "未知项目"
            lines.append(f"- {subject}：")
            for column in range(1, column_count):
                if row[column]:
                    header = headers[column] or f"列{column + 1}"
                    lines.append(f"  - {header}：{row[column]}")
        return "\n".join(lines)


def split_markdown(
    text: str,
    *,
    max_chars: int = 1000,
    min_chars: int = 500,
) -> list[Chunk]:
    """按标题切片，再拆长段、合并同源短段，并保留页码与标题路径。

    步骤：
    1. 规范化正文并扫描标题，同时忽略代码块中的 `#`。
    2. 按一级到六级标题形成章节，记录父标题和页码范围。
    3. 对超长章节按段落和句末递归切分。
    4. 对同一父标题下的过短章节做贪心合并。
    5. 为最终片段生成稳定顺序号与引用所需元数据。
    """
    if max_chars <= 0 or min_chars < 0 or min_chars > max_chars:
        raise ValueError("切片长度配置无效")
    normalized = normalize_markdown(text)
    sections = _split_sections(normalized)
    if not sections:
        raise ValueError("文档没有可索引的正文")

    expanded: list[_Section] = []
    for section in sections:
        expanded.extend(_split_long_section(section, max_chars))
    merged = _merge_short_sections(expanded, min_chars=min_chars, max_chars=max_chars)

    chunks: list[Chunk] = []
    for index, section in enumerate(merged):
        content = f"{section.title}\n\n{section.body}".strip()
        if not content:
            continue
        chunks.append(
            Chunk(
                index=index,
                title=section.title,
                parent_title=section.parent_title,
                content=content,
                page_start=section.page_start,
                page_end=section.page_end,
            )
        )
    if not chunks:
        raise ValueError("文档没有可索引的正文")
    return chunks


@dataclass
class _Section:
    title: str
    parent_title: str
    body: str
    page_start: int | None = None
    page_end: int | None = None


def _split_sections(markdown: str) -> list[_Section]:
    lines = markdown.split("\n")
    hierarchy = [""] * 7
    current_title = ""
    current_level = 0
    current_page: int | None = None
    body: list[str] = []
    sections: list[_Section] = []
    in_fence = False

    def flush() -> None:
        content = "\n".join(body).strip()
        if not current_title and not content:
            return
        parent = ""
        for level in range(current_level - 1, 0, -1):
            if hierarchy[level]:
                parent = hierarchy[level]
                break
        title = current_title or "正文"
        sections.append(
            _Section(
                title=title,
                parent_title=parent or title,
                body=content,
                page_start=current_page,
                page_end=current_page,
            )
        )

    for line in lines:
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            body.append(line)
            continue
        page_match = _PAGE_MARKER_RE.match(line) if not in_fence else None
        if page_match:
            flush()
            body = []
            current_page = int(page_match.group(1))
            continue
        heading = _HEADING_RE.match(line) if not in_fence else None
        if heading:
            flush()
            current_level = len(heading.group(1))
            current_title = f"{heading.group(1)} {heading.group(2).strip()}"
            hierarchy[current_level] = current_title
            for lower in range(current_level + 1, 7):
                hierarchy[lower] = ""
            body = []
            continue
        body.append(line)
    flush()

    # 只有标题或页码标记而没有正文的章节不进入索引，避免生成只有标题的噪声向量。
    return [section for section in sections if section.body.strip()]


def _split_long_section(section: _Section, max_chars: int) -> list[_Section]:
    body = section.body
    if "<table" in body.lower():
        body = MarkdownTableLinearizer.process(body)
    body = MarkdownTableLinearizer.process(body) if "|" in body and "\n|" in body else body
    title = section.title if len(section.title) <= 50 else section.title[:50]
    prefix_length = len(title) + 2
    if prefix_length + len(body) <= max_chars:
        return [_Section(title, section.parent_title, body, section.page_start, section.page_end)]

    budget = max(120, max_chars - prefix_length)
    pieces = _recursive_split(body, budget)
    return [
        _Section(
            title=f"{title} - {index + 1}" if len(pieces) > 1 else title,
            parent_title=section.parent_title,
            body=piece,
            page_start=section.page_start,
            page_end=section.page_end,
        )
        for index, piece in enumerate(pieces)
        if piece.strip()
    ]


def _recursive_split(
    text: str,
    max_chars: int,
    separators: tuple[str, ...] = _SENTENCE_SEPARATORS,
) -> list[str]:
    """按优先级选择分隔符递归切分，避免超过上下文预算。"""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    separator = ""
    for candidate in separators:
        if candidate in text:
            separator = candidate
            break
    if not separator:
        return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]

    remaining = tuple(item for item in separators if item != separator)
    units = [unit.strip() for unit in text.split(separator) if unit.strip()]
    pieces: list[str] = []
    buffer = ""
    for unit in units:
        candidate = f"{buffer}{separator}{unit}" if buffer else unit
        if len(candidate) <= max_chars:
            buffer = candidate
            continue
        if buffer:
            pieces.append(buffer)
        if len(unit) <= max_chars:
            buffer = unit
        else:
            pieces.extend(_recursive_split(unit, max_chars, remaining))
            buffer = ""
    if buffer:
        pieces.append(buffer)
    return pieces


def _merge_short_sections(
    sections: list[_Section], *, min_chars: int, max_chars: int
) -> list[_Section]:
    if not sections:
        return []
    merged: list[_Section] = []
    current = sections[0]
    for candidate in sections[1:]:
        combined_body = f"{current.body.rstrip()}\n\n{candidate.body.lstrip()}".strip()
        same_source = current.parent_title == candidate.parent_title
        within_budget = len(current.title) + 2 + len(combined_body) <= max_chars
        if same_source and len(current.body.strip()) < min_chars and within_budget:
            current.body = combined_body
            if current.page_end is None:
                current.page_end = candidate.page_end
            continue
        merged.append(current)
        current = candidate
    merged.append(current)
    return merged


def _safe_span(value: object) -> int:
    try:
        return max(1, min(50, int(str(value))))
    except (TypeError, ValueError):
        return 1
