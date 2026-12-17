"""平台 HTTP API 端到端测试，使用内存数据库、存储和向量库。"""

from __future__ import annotations

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from apps.platform_api.api.deps import ServiceOverrides
from apps.platform_api.config import PlatformSettings
from apps.platform_api.main import create_app
from apps.platform_worker.config import WorkerSettings
from apps.platform_worker.pipeline import ImportPipeline

from .fakes import (
    FakeInferenceClient,
    FakeLlm,
    InMemoryObjectStorage,
    InMemoryPlatformRepository,
    InMemoryVectorStore,
    RecordingJobQueue,
)


def test_runtime_requires_service_token():
    with pytest.raises(RuntimeError, match="PLATFORM_SERVICE_TOKEN"):
        create_app(PlatformSettings(service_token=""))


def build_test_app():
    repository = InMemoryPlatformRepository()
    storage = InMemoryObjectStorage()
    vector_store = InMemoryVectorStore()
    inference = FakeInferenceClient(16)
    queue = RecordingJobQueue()
    settings = PlatformSettings(
        service_token="test-token",
        embedding_dimension=16,
        max_upload_bytes=1024 * 1024,
    )
    app = create_app(
        settings,
        ServiceOverrides(
            repository=repository,
            storage=storage,
            vector_store=vector_store,
            inference=inference,
            llm=FakeLlm(),
            job_queue=queue,
            managed=False,
            enable_outbox_relay=False,
        ),
    )
    pipeline = ImportPipeline(
        repository,
        storage,
        vector_store,
        inference,
        WorkerSettings(
            embedding_dimension=16,
            max_chunk_chars=300,
            min_chunk_chars=80,
            embed_batch_size=4,
        ),
    )
    return app, repository, queue, pipeline


def test_upload_job_search_delete_lifecycle():
    app, _repository, queue, pipeline = build_test_app()
    headers = {"Authorization": "Bearer test-token"}
    text = "直流电压测量时，将旋转开关置于 DCV 档位。"
    data = text.encode("utf-8")

    with TestClient(app) as client:
        assert client.get("/v1/health").status_code == 200
        assert client.get("/v1/workspaces").status_code == 401
        workspaces = client.get("/v1/workspaces", headers=headers)
        assert workspaces.status_code == 200
        assert workspaces.json()[0]["id"] == "default"

        uploaded = client.post(
            "/v1/workspaces/default/uploads",
            headers=headers,
            json={
                "name": "manual.md",
                "contentType": "text/markdown",
                "sizeBytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            },
        )
        assert uploaded.status_code == 201
        upload_id = uploaded.json()["uploadId"]
        put = client.put(
            f"/v1/uploads/{upload_id}/content",
            headers={**headers, "Content-Type": "application/octet-stream"},
            content=data,
        )
        assert put.status_code == 200
        assert put.json()["receivedBytes"] == len(data)
        idempotency_headers = {**headers, "Idempotency-Key": "complete-1"}
        completed = client.post(f"/v1/uploads/{upload_id}/complete", headers=idempotency_headers)
        assert completed.status_code == 200
        body = completed.json()
        job_id = body["jobId"]
        assert queue.enqueued == [job_id]
        repeated = client.post(f"/v1/uploads/{upload_id}/complete", headers=idempotency_headers)
        assert repeated.status_code == 200
        assert repeated.json() == body
        assert queue.enqueued == [job_id]

        before = client.get("/v1/workspaces/default/documents", headers=headers).json()
        assert before["total"] == 1
        assert before["documents"][0]["chunks"] == 0

        pipeline.run(job_id, attempt=1)
        job = client.get(f"/v1/workspaces/default/import-jobs/{job_id}", headers=headers).json()
        assert job["status"] == "SUCCEEDED"
        assert job["progress"] == 100
        assert len(job["steps"]) == 8

        events = client.get(f"/v1/workspaces/default/import-jobs/{job_id}/events", headers=headers)
        assert events.status_code == 200
        assert "event: done" in events.text

        search = client.post(
            "/v1/workspaces/default/search",
            headers=headers,
            json={"query": "直流电压测量", "limit": 5},
        )
        assert search.status_code == 200
        result = search.json()
        assert result["matches"]
        assert result["matches"][0]["documentName"] == "manual.md"
        assert "rerankScore" in result["matches"][0]
        assert result["diagnostics"]["traceId"]

        document_id = before["documents"][0]["id"]
        detail = client.get(
            f"/v1/workspaces/default/documents/{document_id}", headers=headers
        ).json()
        assert detail["versions"][0]["status"] == "PUBLISHED"

        deleted = client.delete(f"/v1/workspaces/default/documents/{document_id}", headers=headers)
        assert deleted.status_code == 200
        assert deleted.json()["total"] == 0
        after_delete = client.post(
            "/v1/workspaces/default/search",
            headers=headers,
            json={"query": "直流电压测量"},
        ).json()
        assert after_delete["matches"] == []


def test_api_problem_details_and_idempotent_upload_conflict():
    app, _repository, _queue, _pipeline = build_test_app()
    headers = {"Authorization": "Bearer test-token"}
    with TestClient(app) as client:
        invalid = client.post("/v1/workspaces/default/search", headers=headers, json={"query": ""})
        assert invalid.status_code == 422
        payload = invalid.json()
        assert payload["traceId"]
        assert payload["title"] == "请求参数无效"
        assert "input" not in json.dumps(payload, ensure_ascii=False)

        unauthorized = client.get("/v1/capabilities")
        assert unauthorized.status_code == 401
        assert unauthorized.json()["traceId"]

        capabilities = client.get("/v1/capabilities", headers=headers)
        assert capabilities.status_code == 200
        assert capabilities.json()["features"]["serviceAgent"] is False

        missing_workspace = client.post(
            "/v1/workspaces/missing/uploads",
            headers=headers,
            json={
                "name": "a.md",
                "contentType": "text/markdown",
                "sizeBytes": 10,
            },
        )
        assert missing_workspace.status_code == 404
