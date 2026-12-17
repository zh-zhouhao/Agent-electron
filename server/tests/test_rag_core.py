"""RAG 纯算法单元测试。"""

from __future__ import annotations

from packages.rag_core import (
    RankedRoute,
    build_chunk_id,
    cliff_cutoff,
    rrf_merge,
    split_markdown,
)


def test_markdown_chunking_preserves_headings_pages_tables_and_code_fences():
    markdown = """# 万用表手册

<!-- page:2 -->
## 直流电压测量

将功能转盘置于 V DC 档位。

| 档位 | 用途 |
| --- | --- |
| DCV | 直流电压 |

```python
# 代码块里的井号不是标题
print("ok")
```

## 电阻测量

先断电，再测电阻。
"""
    chunks = split_markdown(markdown, max_chars=500, min_chars=20)
    contents = "\n".join(chunk.content for chunk in chunks)

    assert all(len(chunk.content) <= 520 for chunk in chunks)
    assert "代码块里的井号不是标题" in contents
    assert "DCV" in contents
    assert any(chunk.page_start == 2 for chunk in chunks)
    assert any(chunk.title == "## 直流电压测量" for chunk in chunks)
    assert any(chunk.parent_title == "# 万用表手册" for chunk in chunks)


def test_table_is_linearized_for_embedding():
    markdown = """# 设备
| 信号 | 含义 |
| --- | --- |
| RUN | 运行 |
| ERR | 故障 |
"""
    chunks = split_markdown(markdown, max_chars=500, min_chars=0)
    assert "RUN" in chunks[0].content
    assert "运行" in chunks[0].content
    assert "含义" in chunks[0].content


def test_long_section_is_recursively_split():
    markdown = "# 标题\n\n" + "\n\n".join(f"第{i}段。" + "内容" * 30 for i in range(8))
    chunks = split_markdown(markdown, max_chars=180, min_chars=0)
    assert len(chunks) > 2
    assert all(len(chunk.content) <= 200 for chunk in chunks)


def test_rrf_merge_deduplicates_and_weights_routes():
    route_a = RankedRoute("primary", [{"chunk_id": "a"}, {"chunk_id": "b"}, {"chunk_id": "c"}], 1.0)
    route_b = RankedRoute("hyde", [{"chunk_id": "c"}, {"chunk_id": "a"}, {"chunk_id": "d"}], 0.5)
    fused = rrf_merge([route_a, route_b], k=60, limit=10)
    ids = [item.chunk["chunk_id"] for item in fused]
    assert ids[0] == "a"
    assert set(ids) == {"a", "b", "c", "d"}
    assert fused[0].routes == ["primary", "hyde"]
    assert fused[0].score > 0


def test_cliff_cutoff_finds_largest_gap_and_respects_minimum():
    docs = [
        {"chunk_id": "1", "score": 0.95},
        {"chunk_id": "2", "score": 0.92},
        {"chunk_id": "3", "score": 0.20},
        {"chunk_id": "4", "score": 0.10},
    ]
    assert len(cliff_cutoff(docs, min_top_k=1, max_top_k=4, gap_abs=0.15)) == 2
    assert len(cliff_cutoff(docs, min_top_k=3, max_top_k=4, gap_abs=0.15)) == 3
    assert len(cliff_cutoff([], min_top_k=1, max_top_k=4)) == 0


def test_chunk_id_is_stable_for_same_version_and_index():
    assert build_chunk_id("doc1", 2, 3) == build_chunk_id("doc1", 2, 3)
    assert build_chunk_id("doc1", 2, 3) != build_chunk_id("doc1", 3, 3)
