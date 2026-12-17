"""inference-service 合约与鉴权测试。"""

from __future__ import annotations

import httpx

from packages.platform_infra import InferenceClient
from services.inference_service.app import create_app
from services.inference_service.backends import HashDevBackend
from services.inference_service.config import InferenceSettings


def build_service():
    settings = InferenceSettings(
        backend="hash_dev",
        embedding_dimension=16,
        service_token="inference-secret",
        max_batch_size=2,
    )
    return create_app(settings, HashDevBackend(16))


async def test_embed_rerank_and_auth():
    app = build_service()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://inference") as client:
        headers = {"Authorization": "Bearer inference-secret"}
        health = await client.get("/v1/health")
        assert health.status_code == 200
        assert health.json()["ready"] is True
        assert (
            await client.post("/v1/embed", json={"texts": ["a"], "kind": "query"})
        ).status_code == 401

        embed = await client.post(
            "/v1/embed",
            headers=headers,
            json={"texts": ["直流电压测量", "电阻测量"], "kind": "document"},
        )
        assert embed.status_code == 200
        payload = embed.json()
        assert payload["dimension"] == 16
        assert len(payload["vectors"]) == 2
        assert len(payload["vectors"][0]["dense"]) == 16
        assert payload["vectors"][0]["sparse"]

        rerank = await client.post(
            "/v1/rerank",
            headers=headers,
            json={
                "query": "如何测直流电压",
                "documents": ["如何测直流电压", "保修政策说明"],
            },
        )
        assert rerank.status_code == 200
        results = rerank.json()["results"]
        assert results[0]["index"] == 0
        assert 0 <= results[0]["normalizedScore"] <= 1

        empty = await client.post(
            "/v1/embed", headers=headers, json={"texts": ["   "], "kind": "query"}
        )
        assert empty.status_code == 422
        too_many = await client.post(
            "/v1/embed", headers=headers, json={"texts": ["a", "b", "c"], "kind": "query"}
        )
        assert too_many.status_code == 413


async def test_inference_client_contract_round_trip():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer inference-secret"
        if request.url.path == "/v1/embed":
            return httpx.Response(
                200,
                json={
                    "model": "hash-dev-embedding",
                    "dimension": 16,
                    "vectors": [{"dense": [0.1] * 16, "sparse": {"1": 0.5}}],
                },
            )
        return httpx.Response(
            200,
            json={
                "model": "hash-dev-rerank",
                "results": [{"index": 0, "score": 0.8, "normalizedScore": 0.8}],
            },
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = InferenceClient(
        "http://inference",
        token="inference-secret",
        http_client=http_client,
    )
    try:
        model, vectors = client.embed(["测试文本"], kind="query")
        assert model
        assert len(vectors) == 1
        assert len(vectors[0].dense) == 16
        reranked = client.rerank("测试文本", ["测试文本", "其他内容"])
        assert reranked.results
    finally:
        client.close()
