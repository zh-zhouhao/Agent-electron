"""在临时目录里验证真实 sqlite-vec 索引和旧版记忆文件。"""

import asyncio
import json
import sqlite3

import pytest

from desktop_agent.knowledge import KnowledgeBase
from knowledge_core import sqlite_store
from knowledge_core.documents import CHUNK_SIZE, MAX_DOCUMENT_BYTES, split_markdown


@pytest.fixture
def knowledge(tmp_path, monkeypatch):
    monkeypatch.delenv("KNOWLEDGE_API_URL", raising=False)
    return KnowledgeBase(tmp_path)


async def test_local_document_lifecycle(knowledge, tmp_path):
    assert await knowledge.list_documents() == {"mode": "local", "documents": []}
    original = await knowledge.import_document(
        "手册.MD", "\ufeff# 政策\r\n蓝鲸项目报销限额为 800 元。"
    )
    assert len(original["documents"]) == 1
    first = original["documents"][0]
    assert first["name"] == "手册.MD"
    assert first["chunks"] == 1

    # 1. 同一份 UTF-8 文档仅变更换行或扩展名大小写，保留文档 ID 和时间戳。
    assert (
        await knowledge.import_document("手册.md", "# 政策\n蓝鲸项目报销限额为 800 元。")
        == original
    )
    await knowledge.import_document("培训.markdown", "入职当天需要领取办公电脑。")

    # 2. 新实例应直接使用已有索引。返回片段与来源，跳过不相关文档。
    reopened = KnowledgeBase(tmp_path)
    assert await reopened.search("蓝鲸项目报销限额是多少？") == [
        {"source": "手册.MD", "text": "# 政策\n蓝鲸项目报销限额为 800 元。"}
    ]
    assert await reopened.search("天气预报") == []
    assert await reopened.search("培训", 0) == []

    # 3. 更新后旧片段和向量必须都消失，删除文档不影响其他记录。
    updated = await reopened.import_document("手册.md", "北斗计划每年审批一次。")
    assert len(updated["documents"]) == 2
    assert await reopened.search("蓝鲸项目") == []
    assert (await reopened.search("北斗计划"))[0]["text"] == "北斗计划每年审批一次。"
    listed = await reopened.delete_document(first["id"])
    assert [doc["name"] for doc in listed["documents"]] == ["培训.markdown"]
    assert await reopened.search("北斗计划") == []
    assert (await reopened.search("办公电脑"))[0]["source"] == "培训.markdown"


async def test_long_paragraph_and_cross_chunk_query(knowledge):
    text = "一" * (CHUNK_SIZE - 3) + "年度预算 ABC2026" + "二" * CHUNK_SIZE
    parts = list(split_markdown(text))
    assert all(len(part) <= CHUNK_SIZE for part in parts)
    assert len(parts) > 1
    listed = await knowledge.import_document("计划.md", text)
    assert listed["documents"][0]["chunks"] == len(parts)
    hits = await knowledge.search("年度预算 abc2026", limit=1)
    assert len(hits) == 1
    assert "年度预算 ABC2026" in hits[0]["text"]


async def test_query_fillers_do_not_expose_unrelated_documents(knowledge):
    await knowledge.import_document("旅游.md", "什么是海岸线？\nThe coastline is a boundary.")
    assert await knowledge.search("什么是自动化？") == []
    assert await knowledge.search("What is the reporting schedule?") == []
    assert (await knowledge.search("什么是海岸线？"))[0]["source"] == "旅游.md"


async def test_concurrent_imports_are_idempotent(knowledge):
    await asyncio.gather(*(knowledge.import_document("政策.md", "差旅交通费用") for _ in range(4)))
    assert len((await knowledge.list_documents())["documents"]) == 1
    assert len(await knowledge.search("交通费用")) == 1


async def test_update_rollback_on_index_error(knowledge, monkeypatch):
    original = await knowledge.import_document("住宿.md", "原始酒店价格。")

    def fail(_terms):
        raise sqlite3.OperationalError("private SQL details")

    with monkeypatch.context() as patch:
        patch.setattr(sqlite_store, "vectorize", fail)
        with pytest.raises(ValueError, match="读写失败") as exc:
            await knowledge.import_document("住宿.md", "新版本不可见。")
        assert "private" not in str(exc.value)
    assert await knowledge.list_documents() == original
    assert (await knowledge.search("酒店价格"))[0]["text"] == "原始酒店价格。"


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("demo.txt", "内容"),
        ("../demo.md", "内容"),
        ("C:\\demo.md", "内容"),
        ("demo.md", "\ufeff \r\n"),
        ("demo.md", "二进制\x00"),
        pytest.param("demo.md", "中" * (MAX_DOCUMENT_BYTES // 3 + 1), id="too-large"),
    ],
)
async def test_reject_bad_input_before_any_io(knowledge, tmp_path, name, text):
    with pytest.raises(ValueError):
        await knowledge.import_document(name, text)
    with pytest.raises(ValueError):
        await knowledge.delete_document("../documents")
    assert not list(tmp_path.iterdir())


async def test_reflection_memory_compatibility(knowledge, tmp_path):
    path = tmp_path / "knowledge.json"
    entry = {"id": "legacy", "createdAt": 10, "updatedAt": 20, "learning": "贷款年限 30 年"}
    path.write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
    assert await knowledge.recall("贷款年限？") == ["贷款年限 30 年"]
    await asyncio.gather(knowledge.remember([" 贷款年限 30 年 ", ""]), knowledge.remember(["指南"]))
    rows = json.loads(path.read_text(encoding="utf-8"))["entries"]
    assert len(rows) == 2
    assert any(r["id"] == "legacy" and r["updatedAt"] > 20 for r in rows)
    assert await knowledge.search("贷款年限") == []
    await knowledge.remember([f"事实 {n}" for n in range(250)])
    assert len(json.loads(path.read_text(encoding="utf-8"))["entries"]) == 200


async def test_corrupted_memory_is_never_overwritten(knowledge, tmp_path):
    path = tmp_path / "knowledge.json"
    path.write_text("{", encoding="utf-8")
    await knowledge.remember(["新增条目"])
    assert await knowledge.recall("新增") == []
    assert path.read_text(encoding="utf-8") == "{"
