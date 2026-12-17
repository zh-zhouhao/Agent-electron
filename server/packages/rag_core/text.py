"""文档输入校验与文本规范化。"""

from pathlib import PurePosixPath

SUPPORTED_EXTENSIONS = frozenset({".md", ".markdown", ".pdf"})
MARKDOWN_CONTENT_TYPES = frozenset(
    {"text/markdown", "text/x-markdown", "text/plain", "application/octet-stream"}
)


def validate_document_name(name: str) -> str:
    """校验展示文件名，拒绝路径字符、控制字符和不支持的扩展名。"""
    cleaned = name.strip()
    if not cleaned or len(cleaned) > 255 or not cleaned.isprintable():
        raise ValueError("文档名称无效")
    if any(char in cleaned for char in ("/", "\\", ":", "\x00")) or cleaned in {".", ".."}:
        raise ValueError("文档名称不能包含路径或特殊字符")
    suffix = PurePosixPath(cleaned).suffix.casefold()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError("仅支持 Markdown 或 PDF 文档")
    return cleaned


def validate_content_type(name: str, content_type: str | None) -> str:
    """根据扩展名选择规范 MIME，忽略客户端伪造的正文类型。"""
    suffix = PurePosixPath(name).suffix.casefold()
    if suffix == ".pdf":
        return "application/pdf"
    normalized = (content_type or "").split(";", 1)[0].strip().casefold()
    if normalized in MARKDOWN_CONTENT_TYPES:
        return "text/markdown"
    return "text/markdown"


def normalize_markdown(text: str) -> str:
    """统一换行符并移除 BOM，保留 Markdown 标题、列表和表格结构。"""
    normalized = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if "\x00" in normalized:
        raise ValueError("文档正文包含无效的空字符")
    lines = [line.rstrip() for line in normalized.split("\n")]
    return "\n".join(lines).strip() + "\n"
