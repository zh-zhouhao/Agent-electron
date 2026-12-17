"""Markdown 输入契约与离线检索所需的纯文本处理。"""

import hashlib
import math
import re
import unicodedata
import zlib
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

from sqlite_vec import serialize_float32

MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
CHUNK_SIZE = 800
OVERLAP = 100
DIMENSIONS = 1024


@dataclass(frozen=True)
class MarkdownDocument:
    """按文件名定义文档身份。重传同名文档可更新，重传相同内容可跳过。"""

    id: str
    name: str
    text: str

    @classmethod
    def parse(cls, name: str, text: str) -> "MarkdownDocument":
        # 1. 文档名仅用于展示和生成 ID，绝不把调用者传来的路径交给文件系统。
        name = unicodedata.normalize("NFC", name.strip())
        stem, _, suffix = name.rpartition(".")
        if (
            not stem.strip()
            or suffix.casefold() not in {"md", "markdown"}
            or len(name) > 255
            or any(c in name for c in "/\\:")
            or not name.isprintable()
        ):
            raise ValueError("请选择有效的 .md 或 .markdown 文件。")

        # 2. 入口处统一检查，远程和本地使用完全相同的限制。
        if len(text.encode("utf-8")) > MAX_DOCUMENT_BYTES:
            raise ValueError("单份 Markdown 文档不能超过 2 MiB。")
        text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        if not text.strip() or "\x00" in text:
            raise ValueError("请上传非空的 UTF-8 Markdown 文档。")

        # 3. 文件名忽略大小写，保证 Windows 上更改扩展名大小写不会新增副本。
        doc_id = hashlib.sha256(name.casefold().encode("utf-8")).hexdigest()
        return cls(doc_id, name, text)


def split_markdown(text: str) -> Iterator[str]:
    """优先在段落或换行处切片，长段保留交叠，降低答案跨边界丢失的概率。"""
    start = 0
    while start < len(text):
        # 1. 只在窗口后半段寻找分隔符，防止短行过多产生大量碎片。
        end = min(start + CHUNK_SIZE, len(text))
        if end < len(text):
            for separator in ("\n\n", "\n", "。", ". "):
                pos = text.rfind(separator, start + CHUNK_SIZE // 2, end)
                if pos != -1:
                    end = pos + len(separator)
                    break

        # 2. 跳过空白段，最后一段不再回退，避免重复产生末尾片段。
        if text[start:end].strip():
            yield text[start:end]
        if end == len(text):
            break
        start = end - OVERLAP


def tokenize(text: str) -> Iterator[str]:
    """中文按连续双字切词，英文和数字保留完整词，例如“贷款利率”含“款利”。"""
    clean = text.casefold()
    yield from re.findall(r"[a-z0-9]{2,}", clean)
    for segment in re.findall(r"[\u3400-\u9fff]+", clean):
        for index in range(len(segment) - 1):
            yield segment[index : index + 2]


def vectorize(terms: Iterator[str]) -> bytes:
    """生成可离线复现的词频向量。该表示适合字面匹配，无法可靠识别同义词。"""
    # 1. 进程间固定特征位置，避免 Python 内置 hash 在重启后发生变化。
    vector = [0.0] * DIMENSIONS
    for term, count in Counter(terms).items():
        code = zlib.crc32(term.encode("utf-8"))
        sign = 1 if code & DIMENSIONS else -1
        vector[code % DIMENSIONS] += sign * (1 + math.log(count))

    # 2. 极短文档可能没有词元，使用占位值避免零向量的余弦距离未定义。
    if not any(vector):
        vector[0] = 1.0
    return serialize_float32(vector)
