"""固定 RAG 检索流水线：改写、混合召回、RRF、Rerank、断崖截断和引用。"""

from __future__ import annotations

import logging
import time
from typing import Any

from packages.contracts.models import (
    RetrievalOptions,
    SearchDiagnostics,
    SearchMatch,
    SearchRequest,
    SearchResponse,
)
from packages.platform_infra import (
    InferenceClient,
    InferenceError,
    InferenceUnavailableError,
    MilvusVectorStore,
)
from packages.rag_core import RankedRoute, cliff_cutoff, rrf_merge

from ..domain.ports import FixedLlmPort, PlatformRepository
from .errors import NotFoundError, SearchUnavailableError

logger = logging.getLogger(__name__)


class SearchService:
    def __init__(
        self,
        repository: PlatformRepository,
        vector_store: MilvusVectorStore,
        inference: InferenceClient,
        llm: FixedLlmPort | None = None,
    ) -> None:
        self._repository = repository
        self._vector_store = vector_store
        self._inference = inference
        self._llm = llm

    def search(self, workspace_id: str, request: SearchRequest, trace_id: str) -> SearchResponse:
        """执行固定检索步骤，不生成最终回答，不保存对话状态。"""
        if not any(item.id == workspace_id for item in self._repository.list_workspaces()):
            raise NotFoundError("工作空间不存在")
        options = request.retrieval
        degradations_initial = ["web_unavailable"] if options.enable_web else []
        timings: dict[str, int] = {}
        degradations = list(degradations_initial)
        active_routes = ["dense", "sparse"]

        # 1. 读取活动索引代次，保证查询和索引向量空间一致。
        generation = self._repository.get_active_generation(workspace_id)
        query_text = request.query.strip()
        if options.mode == "multi_route" and self._llm:
            started = time.perf_counter()
            try:
                query_text = self._llm.rewrite_query(query_text) or query_text
            except Exception:  # noqa: BLE001 - 固定节点失败必须回退原问题
                degradations.append("query_rewrite_fallback")
            timings["rewrite"] = _elapsed_ms(started)

        # 2. 查询向量化，服务不可用时本次检索无法继续。
        started = time.perf_counter()
        try:
            _, vectors = self._inference.embed([query_text], kind="query")
        except InferenceError as error:
            raise SearchUnavailableError("检索服务暂时不可用") from error
        finally:
            timings["embed"] = _elapsed_ms(started)
        query_vector = vectors[0]
        if len(query_vector.dense) != generation.dimension:
            raise SearchUnavailableError("查询向量维度与活动索引不一致")

        # 3. 主检索路径：Milvus 稠密 + 稀疏混合召回。
        started = time.perf_counter()
        try:
            primary_hits = self._vector_store.hybrid_search(
                generation=generation.generation,
                workspace_id=workspace_id,
                dense_vector=query_vector.dense,
                sparse_vector=query_vector.sparse,
                limit=min(options.top_k_candidates, 100),
                dense_weight=options.dense_weight,
                sparse_weight=options.sparse_weight,
                document_ids=request.filters.document_ids or None,
            )
        except Exception as error:  # noqa: BLE001 - 向量库异常统一转为检索不可用
            raise SearchUnavailableError("知识库检索暂时不可用") from error
        finally:
            timings["primary_search"] = _elapsed_ms(started)

        routes = [RankedRoute("primary", primary_hits, 1.0)]

        # 4. 可选 HyDE 分支。LLM 或检索任一步失败时自动降级到主检索。
        if options.mode == "multi_route" and options.enable_hyde:
            hyde_hits = self._search_hyde(
                workspace_id=workspace_id,
                generation=generation.generation,
                dimension=generation.dimension,
                query_text=query_text,
                request=request,
                timings=timings,
                degradations=degradations,
            )
            if hyde_hits:
                routes.append(RankedRoute("hyde", hyde_hits, 1.0))
                active_routes.append("hyde")

        # 5. RRF 融合与去重。
        fused = rrf_merge(routes, k=options.rrf_k, limit=options.top_k_candidates)
        if not fused:
            return SearchResponse(
                matches=[],
                diagnostics=SearchDiagnostics(
                    routes=active_routes,
                    degradations=degradations,
                    index_generation=generation.generation,
                    trace_id=trace_id,
                    candidates=0,
                    timings_ms=timings,
                ),
            )

        # 6. Reranker 重排。推理失败时保留 RRF 顺序并记录降级。
        candidates = []
        for item in fused:
            chunk = dict(item.chunk)
            chunk["rrf_score"] = item.score
            chunk["routes"] = item.routes
            candidates.append(chunk)
        reranked = self._rerank(query_text, candidates, options, timings, degradations)

        # 7. 二次过滤已删除、已替换版本，阻断并发删除窗口。
        pairs = {
            (str(item.get("document_id", "")), int(item.get("document_version", 0)))
            for item in reranked
        }
        try:
            active_pairs = self._repository.get_active_document_versions(workspace_id, pairs)
        except Exception as error:  # noqa: BLE001
            raise SearchUnavailableError("文档状态校验失败") from error
        valid = [
            item
            for item in reranked
            if (str(item.get("document_id", "")), int(item.get("document_version", 0)))
            in active_pairs
        ]
        if len(valid) < len(reranked):
            degradations.append("stale_candidates_filtered")

        # 8. 断崖检测与动态 TopK。
        limited = cliff_cutoff(
            valid,
            min_top_k=min(options.rerank_min_top_k, request.limit),
            max_top_k=request.limit,
            gap_abs=options.cliff_threshold,
            score_key="cliff_score",
        )
        matches = [_to_match(item) for item in limited]
        if any(item.get("rerank_score") is not None for item in limited):
            active_routes.append("rerank")
        return SearchResponse(
            matches=matches,
            diagnostics=SearchDiagnostics(
                routes=list(dict.fromkeys(active_routes)),
                degradations=degradations,
                index_generation=generation.generation,
                trace_id=trace_id,
                candidates=len(fused),
                timings_ms=timings,
            ),
        )

    def _search_hyde(
        self,
        *,
        workspace_id: str,
        generation: str,
        dimension: int,
        query_text: str,
        request: SearchRequest,
        timings: dict[str, int],
        degradations: list[str],
    ) -> list[dict[str, Any]]:
        if not self._llm:
            degradations.append("hyde_unavailable")
            return []
        started = time.perf_counter()
        try:
            hypothetical_document = self._llm.generate_hypothetical_document(query_text)
            _, vectors = self._inference.embed(
                [f"{query_text}\n{hypothetical_document}"], kind="query"
            )
            if len(vectors[0].dense) != dimension:
                raise InferenceError("HyDE 向量维度不一致")
            hits = self._vector_store.hybrid_search(
                generation=generation,
                workspace_id=workspace_id,
                dense_vector=vectors[0].dense,
                sparse_vector=vectors[0].sparse,
                limit=min(request.retrieval.top_k_candidates, 100),
                dense_weight=request.retrieval.dense_weight,
                sparse_weight=request.retrieval.sparse_weight,
                document_ids=request.filters.document_ids or None,
            )
            return hits
        except Exception:  # noqa: BLE001 - HyDE 是可降级分支
            degradations.append("hyde_unavailable")
            return []
        finally:
            timings["hyde"] = _elapsed_ms(started)

    def _rerank(
        self,
        query: str,
        candidates: list[dict[str, Any]],
        options: RetrievalOptions,
        timings: dict[str, int],
        degradations: list[str],
    ) -> list[dict[str, Any]]:
        started = time.perf_counter()
        try:
            response = self._inference.rerank(
                query,
                [str(item.get("text") or "") for item in candidates],
                top_n=min(len(candidates), max(options.rerank_max_top_k * 2, 10)),
            )
            score_by_index = {item.index: item.normalized_score for item in response.results}
            reranked = []
            for index, item in enumerate(candidates):
                enriched = dict(item)
                score = score_by_index.get(index)
                enriched["rerank_score"] = score
                enriched["cliff_score"] = score if score is not None else float(item["rrf_score"])
                reranked.append(enriched)
            reranked.sort(
                key=lambda item: (
                    -(item["rerank_score"] if item["rerank_score"] is not None else -1.0),
                    -float(item["rrf_score"]),
                )
            )
            return reranked
        except (InferenceUnavailableError, InferenceError):
            degradations.append("rerank_unavailable")
            return [
                {
                    **item,
                    "rerank_score": None,
                    "cliff_score": float(item["rrf_score"]),
                }
                for item in candidates
            ]
        finally:
            timings["rerank"] = _elapsed_ms(started)


def _to_match(item: dict[str, Any]) -> SearchMatch:
    title = str(item.get("title") or "").strip()
    parent = str(item.get("parent_title") or "").strip()
    if parent and title and parent != title:
        title_path = [parent, title]
    else:
        title_path = [title or parent] if (title or parent) else []
    routes: list[str] = []
    for route in item.get("routes") or []:
        if route == "primary":
            routes.extend(["dense", "sparse"])
        elif route not in routes:
            routes.append(route)
    return SearchMatch(
        document_id=str(item.get("document_id") or ""),
        document_name=str(item.get("document_name") or ""),
        version=int(item.get("document_version") or 0),
        chunk_id=str(item.get("chunk_id") or ""),
        page_start=item.get("page_start"),
        page_end=item.get("page_end"),
        title_path=title_path,
        text=str(item.get("text") or ""),
        dense_score=None,
        sparse_score=None,
        rrf_score=float(item.get("rrf_score") or 0.0),
        rerank_score=item.get("rerank_score"),
        routes=list(dict.fromkeys(routes)),
    )


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
