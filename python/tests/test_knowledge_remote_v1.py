"""验证新版企业知识库 /v1 协议、二进制上传和 knowledge_search 本地工具。"""

from __future__ import annotations

import hashlib
import json
from functools import partial
from unittest.mock import AsyncMock

import httpx
import pytest
from langchain_core.messages import AIMessage

from desktop_agent.ipc.protocol import Document
from desktop_agent.knowledge import KnowledgeBase
from desktop_agent.tools.hub import ToolHub
from desktop_agent.tools.knowledge_tool import KnowledgeToolClient
from desktop_agent.tools.mcp.transports import ToolError
from desktop_agent.workflow.graph import Agent


@pytest.fixture
def v1_remote(tmp_path, monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_API_URL", "https://knowledge.example.org")
    monkeypatch.setenv("KNOWLEDGE_API_TOKEN", "test-token")
    monkeypatch.setenv("KNOWLEDGE_WORKSPACE_ID", "default")

    def setup(handler):
        client = partial(httpx.AsyncClient, transport=httpx.MockTransport(handler))
        monkeypatch.setattr(httpx, "AsyncClient", client)
        return KnowledgeBase(tmp_path)

    return setup


async def test_v1_upload_poll_search_and_delete_contract(v1_remote):
    calls = []
    markdown = "# 手册\n\n直流电压测量。".encode()
    document = {
        "id": "doc1",
        "name": "manual.md",
        "chunks": 2,
        "updatedAt": "2026-12-01T00:00:00Z",
        "version": 1,
        "status": "PUBLISHED",
    }
    hit = {
        "documentId": "doc1",
        "documentName": "manual.md",
        "version": 1,
        "chunkId": "chk_1",
        "pageStart": None,
        "pageEnd": None,
        "titlePath": ["# 手册", "## 直流电压"],
        "text": "将旋钮置于 DCV 档位。",
        "rrfScore": 0.03,
        "rerankScore": 0.92,
        "routes": ["primary"],
    }

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer test-token"
        calls.append((request.method, request.url.path))
        path = request.url.path
        if request.method == "POST" and path.endswith("/uploads"):
            payload = json.loads(request.content)
            assert payload == {
                "name": "manual.md",
                "contentType": "text/markdown",
                "sizeBytes": len(markdown),
            }
            return httpx.Response(
                201,
                json={"uploadId": "u1", "expiresAt": "2099-01-01T00:00:00Z"},
            )
        if request.method == "PUT" and path == "/v1/uploads/u1/content":
            assert request.content == markdown
            return httpx.Response(
                200,
                json={
                    "uploadId": "u1",
                    "receivedBytes": len(markdown),
                    "sha256": hashlib.sha256(markdown).hexdigest(),
                },
            )
        if request.method == "POST" and path.endswith("/complete"):
            return httpx.Response(
                200,
                json={
                    "uploadId": "u1",
                    "documentId": "doc1",
                    "version": 1,
                    "jobId": "job1",
                    "status": "QUEUED",
                },
            )
        if request.method == "GET" and path.endswith("/import-jobs/job1"):
            return httpx.Response(
                200,
                json={
                    "id": "job1",
                    "status": "SUCCEEDED",
                    "errorMessage": None,
                },
            )
        if request.method == "POST" and path.endswith("/search"):
            assert json.loads(request.content) == {"query": "电压", "limit": 2}
            return httpx.Response(200, json={"matches": [hit]})
        if request.method == "DELETE":
            return httpx.Response(200, json={"documents": [], "total": 0})
        return httpx.Response(200, json={"documents": [document], "total": 1})

    knowledge = v1_remote(respond)
    snapshot = await knowledge.import_document("manual.md", markdown.decode())
    assert snapshot["mode"] == "remote"
    assert snapshot["documents"][0]["id"] == "doc1"
    results = await knowledge.search("电压", 2)
    assert results[0]["source"] == "manual.md"
    assert results[0]["citation"]["chunkId"] == "chk_1"
    assert results[0]["rerankScore"] == 0.92
    deleted = await knowledge.delete_document("doc1")
    assert deleted == {"mode": "remote", "documents": []}
    assert ("POST", "/v1/workspaces/default/uploads") in calls
    assert ("POST", "/v1/workspaces/default/search") in calls


async def test_v1_pdf_upload_reports_terminal_import_failure(v1_remote):
    pdf = b"%PDF-1.4\nhello"
    uploaded = {}

    def respond(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path.endswith("/uploads"):
            uploaded["payload"] = json.loads(request.content)
            return httpx.Response(
                201,
                json={"uploadId": "pdf-up", "expiresAt": "2099-01-01T00:00:00Z"},
            )
        if request.method == "PUT":
            uploaded["bytes"] = request.content
            return httpx.Response(
                200,
                json={
                    "uploadId": "pdf-up",
                    "receivedBytes": len(pdf),
                    "sha256": hashlib.sha256(pdf).hexdigest(),
                },
            )
        if request.method == "POST":
            return httpx.Response(
                200,
                json={
                    "uploadId": "pdf-up",
                    "documentId": "doc-pdf",
                    "version": 1,
                    "jobId": "job-pdf",
                    "status": "QUEUED",
                },
            )
        return httpx.Response(
            200,
            json={
                "id": "job-pdf",
                "status": "FAILED",
                "errorMessage": "PDF 未提取到文本，扫描件需要 OCR",
            },
        )

    knowledge = v1_remote(respond)
    with pytest.raises(ValueError, match="文档导入失败（FAILED）"):
        await knowledge.import_bytes("scan.pdf", pdf, "application/pdf")
    assert uploaded["payload"]["contentType"] == "application/pdf"
    assert uploaded["bytes"] == pdf


async def test_knowledge_tool_is_discovered_and_returns_citations(tmp_path, monkeypatch):
    for key in ("MCP_SERVER_PATH", "MCP_CPP_EXE", "MCP_CPP_CONFIG_EXE", "MCP_REMOTE_URL"):
        monkeypatch.delenv(key, raising=False)
    knowledge = KnowledgeBase(tmp_path)
    knowledge.search = AsyncMock(
        return_value=[
            {
                "source": "manual.md",
                "text": "直流电压测量。",
                "citation": {"pageStart": 2},
            }
        ]
    )
    hub = ToolHub(knowledge)
    try:
        session = await hub.open_session(lambda _: None)
        assert "knowledge_search" in [schema["function"]["name"] for schema in session.schemas]
        outputs = await session.execute(
            [
                {
                    "id": "call-1",
                    "name": "knowledge_search",
                    "args": {"query": "如何测量直流电压", "limit": 2},
                }
            ]
        )
        payload = json.loads(outputs[0])
        assert payload["results"][0]["source"] == "manual.md"
        assert payload["results"][0]["citation"]["pageStart"] == 2
        knowledge.search.assert_awaited_once_with("如何测量直流电压", 2)
    finally:
        await hub.close()


async def test_knowledge_tool_rejects_invalid_arguments(tmp_path):
    client = KnowledgeToolClient(KnowledgeBase(tmp_path))
    with pytest.raises(ToolError):
        await client.call("knowledge_search", {"query": ""})
    with pytest.raises(ToolError):
        await client.call("knowledge_search", {"query": "测试", "limit": 99})
    with pytest.raises(ToolError):
        await client.call("other-tool", {})


async def test_remote_mode_does_not_prefetch_before_model_decides(tmp_path, monkeypatch):
    for key in (
        "MCP_SERVER_PATH",
        "MCP_CPP_EXE",
        "MCP_CPP_CONFIG_EXE",
        "MCP_REMOTE_URL",
        "DEEPSEEK_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    knowledge = KnowledgeBase(tmp_path)
    knowledge._remote = object()
    knowledge.search = AsyncMock(return_value=[])
    agent = Agent(knowledge)
    agent.model.complete = AsyncMock(return_value=AIMessage(content="直接回答"))
    try:
        result = await agent.run("你好", [], lambda *_: None)
        assert result["reply"] == "直接回答"
        knowledge.search.assert_not_awaited()
    finally:
        await agent.close()


def test_document_protocol_accepts_markdown_or_base64():
    markdown = Document.model_validate({"name": "a.md", "text": "# A"})
    assert markdown.text == "# A"
    pdf = Document.model_validate(
        {"name": "a.pdf", "contentBase64": "JVBERi0=", "contentType": "application/pdf"}
    )
    assert pdf.contentBase64
    with pytest.raises(ValueError):
        Document.model_validate({"name": "a.md"})
