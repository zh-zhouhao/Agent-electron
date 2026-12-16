"""真实 HTTP 客户端与 ASGI 服务直连，验证认证、索引、缓存和变更一致性。"""

import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from desktop_agent.knowledge import KnowledgeBase
from knowledge_core.documents import MarkdownDocument
from knowledge_core.sqlite_store import LocalDocuments
from knowledge_service import workspace
from knowledge_service.app import create_app


@pytest.fixture
def service(monkeypatch, tmp_path):
    # 同一测试进程同时配置客户端与服务端，保证服务只读写独立目录。
    monkeypatch.setenv("KNOWLEDGE_API_URL", "http://knowledge.test")
    monkeypatch.setenv("KNOWLEDGE_API_TOKEN", "reference-token")
    monkeypatch.setenv("KNOWLEDGE_SERVICE_TOKEN", "reference-token")
    monkeypatch.setenv("KNOWLEDGE_SERVICE_DIR", str(tmp_path / "service"))
    return create_app()


def test_service_requires_explicit_configuration(monkeypatch):
    monkeypatch.delenv("KNOWLEDGE_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("KNOWLEDGE_SERVICE_DIR", raising=False)
    with pytest.raises(RuntimeError, match="KNOWLEDGE_SERVICE_TOKEN"):
        create_app()
    monkeypatch.setenv("KNOWLEDGE_SERVICE_TOKEN", "example")
    with pytest.raises(RuntimeError, match="KNOWLEDGE_SERVICE_DIR"):
        create_app()


async def test_authentication_precedes_body_validation(service, tmp_path):
    transport = httpx.ASGITransport(app=service)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/documents")).status_code == 401
        client.headers["Authorization"] = "Bearer incorrect"
        assert (await client.put("/documents/bad", content=b"invalid")).status_code == 401
        client.headers["Authorization"] = "Bearer reference-token"
        url = "/documents/" + "f" * 64
        body = {"name": "手册.md", "text": "private"}
        assert (await client.put(url, json=body)).status_code == 409
        invalid = await client.put(url, json={**body, "extra": "private"})
        assert invalid.status_code == 422
        assert "private" not in invalid.text
        assert (
            await client.post("/search", json={"query": "手册", "limit": 21})
        ).status_code == 422
        too_large = await client.post("/search", headers={"Content-Length": "99999999"}, json={})
        assert too_large.status_code == 413
        assert not (tmp_path / "service").exists()


async def test_shared_cache_invalidated_on_update_and_delete(service, monkeypatch, tmp_path):
    client = partial(httpx.AsyncClient, transport=httpx.ASGITransport(app=service))
    monkeypatch.setattr(httpx, "AsyncClient", client)
    original = LocalDocuments.search
    calls = []

    def count_search(self, query, limit):
        calls.append(query)
        return original(self, query, limit)

    monkeypatch.setattr(LocalDocuments, "search", count_search)
    writer = KnowledgeBase(tmp_path / "writer")
    reader = KnowledgeBase(tmp_path / "reader")
    listing = await writer.import_document("Policy.md", "报销限额 100 元")
    assert listing["mode"] == "remote"
    assert listing == await reader.list_documents()
    first = await writer.search("报销限额")
    assert first == await reader.search("报销限额")
    assert first[0]["text"] == "报销限额 100 元"
    assert len(calls) == 1

    await writer.import_document("Policy.md", "报销限额 300 元")
    assert (await reader.search("报销限额"))[0]["text"] == "报销限额 300 元"
    assert len(calls) == 2
    await writer.delete_document(listing["documents"][0]["id"])
    assert await reader.search("报销限额") == []
    assert len(calls) == 3
    assert (tmp_path / "service" / "knowledge.sqlite3").is_file()
    assert not (tmp_path / "writer").exists()
    assert not (tmp_path / "reader").exists()


def test_expiry_and_lru_eviction(tmp_path, monkeypatch):
    # 使用可控时间验证过期，避免测试依赖机器速度。
    clock = Mock(return_value=100)
    monkeypatch.setattr(workspace, "time", SimpleNamespace(monotonic=clock))
    monkeypatch.setattr(workspace, "_CAPACITY", 2)
    shared = workspace.Workspace(tmp_path)
    search = Mock(return_value=[])
    monkeypatch.setattr(shared.documents, "search", search)

    for query in ("甲类", "乙类", "甲类", "丙类", "乙类"):
        shared.search(query, 1)
    assert search.call_count == 4
    shared.search("乙类", 2)
    assert search.call_count == 5
    clock.return_value += 61
    shared.search("乙类", 2)
    assert search.call_count == 6


def test_inflight_search_cannot_repopulate_stale_cache(tmp_path, monkeypatch):
    shared = workspace.Workspace(tmp_path)
    shared.import_document(MarkdownDocument.parse("价格.md", "产品价格 30 元"))
    read_done = threading.Event()
    release = threading.Event()
    original = shared.documents.search

    def pause_after_read(query, limit):
        result = original(query, limit)
        read_done.set()
        assert release.wait(timeout=5)
        return result

    monkeypatch.setattr(shared.documents, "search", pause_after_read)
    updated = MarkdownDocument.parse("价格.md", "产品价格 50 元")
    with ThreadPoolExecutor(max_workers=2) as workers:
        read = workers.submit(shared.search, "产品价格", 1)
        assert read_done.wait(timeout=5)
        write = workers.submit(shared.import_document, updated)
        release.set()
        assert read.result()[0]["text"] == "产品价格 30 元"
        write.result()
    assert shared.search("产品价格", 1)[0]["text"] == "产品价格 50 元"
