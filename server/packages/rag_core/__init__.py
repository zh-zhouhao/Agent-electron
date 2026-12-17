"""与框架无关的 RAG 纯算法：文本处理、切片、融合、重排截断和引用。"""

from .chunking import Chunk, build_chunk_id, split_markdown
from .fusion import FusedHit, RankedRoute, cliff_cutoff, rrf_merge, sigmoid
from .text import (
    normalize_markdown,
    validate_content_type,
    validate_document_name,
)

__all__ = [
    "Chunk",
    "FusedHit",
    "RankedRoute",
    "build_chunk_id",
    "cliff_cutoff",
    "normalize_markdown",
    "rrf_merge",
    "sigmoid",
    "split_markdown",
    "validate_content_type",
    "validate_document_name",
]
