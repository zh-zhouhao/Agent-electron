"""验证企业知识库 HTTP 契约，整个测试过程无需外部服务。"""

import hashlib
import json
from functools import partial

import httpx
import pytest

from desktop_agent.knowledge import KnowledgeBase


@pytest.fixture
def remote(tmp_path, monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_API_URL", "https://knowledge.example.org/api/")
    monkeypatch.setenv("KNOWLEDGE_API_TOKEN", "test-token")

    def setup(handler):
        client = partial(httpx.AsyncClient, transport=httpx.MockTransport(handler))
        monkeypatch.setattr(httpx, "AsyncClient", client)
        return KnowledgeBase(tmp_path)

    return setup


async def test_remote_contract_and_private_reflections(remote, tmp_path):
    doc_id = hashlib.sha256(b"policy.md").hexdigest()
    document = {"id": doc_id, "name": "Policy.MD", "updatedAt": "2026-12-01T00:00:00Z", "chunks": 1}
    hit = {"source": "Policy.MD", "text": "每周三开放会议室。"}
    calls = []

    def respond(request):
        assert request.headers["authorization"] == "Bearer test-token"
        calls.append((request.method, request.url.path))
        if request.method == "PUT":
            assert json.loads(request.content) == {"name": "Policy.MD", "text": hit["text"]}
        if request.method == "POST":
            assert json.loads(request.content) == {"query": "会议室", "limit": 1}
            return httpx.Response(200, json={"matches": [{**hit, "extra": "internal"}, hit]})
        if request.method == "DELETE":
            return httpx.Response(200, json={"documents": []})
        return httpx.Response(200, json={"documents": [document]})

    knowledge = remote(respond)
    await knowledge.remember(["仅保存在本地"])
    assert await knowledge.recall("本地") == ["仅保存在本地"]
    listed = await knowledge.import_document("Policy.MD", hit["text"])
    assert listed == {"mode": "remote", "documents": [document]}
    assert await knowledge.list_documents() == listed
    assert await knowledge.search("会议室", 1) == [hit]
    assert await knowledge.delete_document(doc_id) == {"mode": "remote", "documents": []}
    assert calls == [
        ("PUT", f"/api/documents/{doc_id}"),
        ("GET", "/api/documents"),
        ("POST", "/api/search"),
        ("DELETE", f"/api/documents/{doc_id}"),
    ]
    assert not (tmp_path / "knowledge.sqlite3").exists()


@pytest.mark.parametrize(
    ("status", "message"), [(500, "HTTP 500"), (200, "格式异常"), (None, "超时")]
)
async def test_no_silent_local_fallback(remote, tmp_path, status, message):
    def fail(_request):
        if status is None:
            raise httpx.ReadTimeout("private details")
        return httpx.Response(status, json={"error": "private details"})

    knowledge = remote(fail)
    with pytest.raises(ValueError, match=message) as exc:
        await knowledge.import_document("内部.md", "仅上传指定的服务")
    assert "private" not in str(exc.value)
    assert not list(tmp_path.iterdir())
