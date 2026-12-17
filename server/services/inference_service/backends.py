"""推理后端实现：本地 BGE、远端模型 API 和开发期确定性后端。"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Protocol

import httpx

from packages.contracts.inference import EmbeddingVector, RerankResult
from packages.rag_core.fusion import sigmoid

from .config import InferenceSettings

logger = logging.getLogger(__name__)
_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+|[\u3400-\u9fff]")


class BackendError(RuntimeError):
    """模型后端初始化或推理失败。"""


@dataclass(frozen=True)
class BackendInfo:
    name: str
    embedding_model: str
    reranker_model: str
    dimension: int


class InferenceBackend(Protocol):
    info: BackendInfo

    def embed(self, texts: list[str], kind: str) -> list[EmbeddingVector]: ...

    def rerank(
        self, query: str, documents: list[str], top_n: int | None
    ) -> tuple[str, list[RerankResult]]: ...


class HashDevBackend:
    """仅用于无模型环境的开发与联调，结果确定性可复现，不具备语义理解能力。"""

    def __init__(self, dimension: int) -> None:
        self.dimension = dimension
        self.info = BackendInfo("hash_dev", "hash-dev-embedding", "hash-dev-rerank", dimension)

    def embed(self, texts: list[str], kind: str) -> list[EmbeddingVector]:
        del kind
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> EmbeddingVector:
        dense = [0.0] * self.dimension
        sparse: dict[int, float] = {}
        for token, count in Counter(_tokens(text)).items():
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=16).digest()
            index = int.from_bytes(digest[:8], "big") % self.dimension
            sign = 1.0 if digest[8] & 1 else -1.0
            dense[index] += sign * (1.0 + math.log1p(count))
            sparse_id = int.from_bytes(digest[9:13], "big") % 2_000_000_000 + 1
            sparse[sparse_id] = 1.0 + math.log1p(count)
        norm = math.sqrt(sum(value * value for value in dense)) or 1.0
        return EmbeddingVector(
            dense=[value / norm for value in dense],
            sparse=sparse,
        )

    def rerank(
        self, query: str, documents: list[str], top_n: int | None
    ) -> tuple[str, list[RerankResult]]:
        query_tokens = set(_tokens(query))
        scored: list[RerankResult] = []
        for index, document in enumerate(documents):
            document_tokens = set(_tokens(document))
            overlap = len(query_tokens & document_tokens)
            union = max(1, len(query_tokens | document_tokens))
            score = overlap / union
            scored.append(
                RerankResult(
                    index=index,
                    score=score,
                    normalized_score=score,
                )
            )
        scored.sort(key=lambda item: (-item.normalized_score, item.index))
        return self.info.reranker_model, scored[:top_n] if top_n else scored


class LocalBgeBackend:
    """加载本地 BGE-M3 与 BGE-Reranker，适合 GPU 或高内存服务节点。"""

    def __init__(self, settings: InferenceSettings) -> None:
        try:
            from FlagEmbedding import FlagReranker
            from pymilvus.model.hybrid import BGEM3EmbeddingFunction
        except ImportError as error:
            raise BackendError(
                "本地推理依赖未安装，请使用 --extra local-models 或切换到远端后端"
            ) from error

        try:
            self._embedder = BGEM3EmbeddingFunction(
                model_name=settings.bge_m3_path,
                device=settings.device,
                use_fp16=settings.use_fp16,
            )
            self._reranker = FlagReranker(
                settings.bge_reranker_path,
                device=settings.device,
                use_fp16=settings.use_fp16,
            )
        except Exception as error:  # noqa: BLE001 - 第三方模型加载异常类型不稳定
            raise BackendError(f"本地推理模型加载失败：{error}") from error

        self.info = BackendInfo(
            name="local",
            embedding_model=settings.bge_m3_path,
            reranker_model=settings.bge_reranker_path,
            dimension=settings.embedding_dimension,
        )
        logger.info("本地推理模型已加载：%s / %s", settings.bge_m3_path, settings.bge_reranker_path)

    def embed(self, texts: list[str], kind: str) -> list[EmbeddingVector]:
        try:
            result = (
                self._embedder.encode_queries(texts)
                if kind == "query"
                else self._embedder.encode_documents(texts)
            )
            dense = result["dense"]
            sparse = result["sparse"]
            vectors: list[EmbeddingVector] = []
            for index in range(len(texts)):
                start = sparse.indptr[index]
                end = sparse.indptr[index + 1]
                sparse_map = {
                    int(token_id): float(weight)
                    for token_id, weight in zip(
                        sparse.indices[start:end],
                        sparse.data[start:end],
                        strict=True,
                    )
                }
                vectors.append(
                    EmbeddingVector(
                        dense=[float(value) for value in dense[index]],
                        sparse=sparse_map,
                    )
                )
            return vectors
        except Exception as error:  # noqa: BLE001
            raise BackendError("本地 Embedding 推理失败") from error

    def rerank(
        self, query: str, documents: list[str], top_n: int | None
    ) -> tuple[str, list[RerankResult]]:
        try:
            raw_scores = self._reranker.compute_score([(query, document) for document in documents])
        except Exception as error:  # noqa: BLE001
            raise BackendError("本地 Reranker 推理失败") from error
        if isinstance(raw_scores, (int, float)):
            raw_scores = [float(raw_scores)]
        scored = [
            RerankResult(
                index=index,
                score=float(score),
                normalized_score=sigmoid(float(score)),
            )
            for index, score in enumerate(raw_scores)
        ]
        scored.sort(key=lambda item: (-item.normalized_score, item.index))
        return self.info.reranker_model, scored[:top_n] if top_n else scored


class RemoteBackend:
    """通过 OpenAI 兼容 Embedding 与标准 Rerank HTTP 接口调用远端模型。"""

    def __init__(self, settings: InferenceSettings) -> None:
        if not settings.remote_embedding_url:
            raise BackendError("INFERENCE_REMOTE_EMBEDDING_URL 未配置")
        if not settings.remote_rerank_url:
            raise BackendError("INFERENCE_REMOTE_RERANK_URL 未配置")
        self._settings = settings
        self._client = httpx.Client(timeout=settings.remote_timeout_seconds)
        self.info = BackendInfo(
            name="remote",
            embedding_model=settings.remote_embedding_model,
            reranker_model=settings.remote_rerank_model,
            dimension=settings.embedding_dimension,
        )

    def embed(self, texts: list[str], kind: str) -> list[EmbeddingVector]:
        del kind
        try:
            response = self._client.post(
                self._settings.remote_embedding_url,
                headers=self._headers(self._settings.remote_embedding_api_key),
                json={"model": self._settings.remote_embedding_model, "input": texts},
            )
            response.raise_for_status()
            payload = response.json()
            rows = sorted(payload["data"], key=lambda item: item["index"])
            return [
                EmbeddingVector(dense=[float(value) for value in row["embedding"]], sparse={})
                for row in rows
            ]
        except Exception as error:  # noqa: BLE001
            raise BackendError("远端 Embedding 调用失败") from error

    def rerank(
        self, query: str, documents: list[str], top_n: int | None
    ) -> tuple[str, list[RerankResult]]:
        try:
            response = self._client.post(
                self._settings.remote_rerank_url,
                headers=self._headers(self._settings.remote_rerank_api_key),
                json={
                    "model": self._settings.remote_rerank_model,
                    "query": query,
                    "documents": documents,
                    **({"top_n": top_n} if top_n else {}),
                },
            )
            response.raise_for_status()
            rows = response.json().get("results", [])
            results: list[RerankResult] = []
            for row in rows:
                raw = float(row.get("relevance_score", row.get("score", 0.0)))
                normalized = raw if 0.0 <= raw <= 1.0 else sigmoid(raw)
                results.append(
                    RerankResult(
                        index=int(row["index"]),
                        score=raw,
                        normalized_score=normalized,
                    )
                )
            results.sort(key=lambda item: (-item.normalized_score, item.index))
            return self._settings.remote_rerank_model, results[:top_n] if top_n else results
        except Exception as error:  # noqa: BLE001
            raise BackendError("远端 Reranker 调用失败") from error

    @staticmethod
    def _headers(api_key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def close(self) -> None:
        self._client.close()


def create_backend(settings: InferenceSettings) -> InferenceBackend:
    if settings.backend == "hash_dev":
        logger.warning("正在使用 hash_dev 后端，仅适用于开发联调，不具备真实语义检索能力")
        return HashDevBackend(settings.embedding_dimension)
    if settings.backend == "remote":
        return RemoteBackend(settings)
    return LocalBgeBackend(settings)


def _tokens(text: str) -> list[str]:
    raw = _TOKEN_RE.findall(text.casefold())
    tokens: list[str] = []
    for item in raw:
        if re.fullmatch(r"[\u3400-\u9fff]", item):
            tokens.append(item)
        else:
            tokens.append(item)
    return tokens
