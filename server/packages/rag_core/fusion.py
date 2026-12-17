"""RRF 多路融合、分数归一化与断崖检测。"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class RankedRoute:
    """一路检索结果及其融合权重。"""

    name: str
    hits: list[dict[str, Any]]
    weight: float = 1.0


@dataclass(slots=True)
class FusedHit:
    """融合后的候选片段，记录贡献过该片段的所有检索路径。"""

    chunk: dict[str, Any]
    score: float
    routes: list[str]


def rrf_merge(routes: list[RankedRoute], *, k: int = 60, limit: int = 10) -> list[FusedHit]:
    """按 Reciprocal Rank Fusion 合并多路结果并去重。"""
    if k < 0:
        raise ValueError("RRF 平滑参数不能小于 0")
    scores: dict[str, float] = {}
    chunks: dict[str, dict[str, Any]] = {}
    contributors: dict[str, list[str]] = {}

    for route in routes:
        seen_in_route: set[str] = set()
        for rank, hit in enumerate(route.hits, start=1):
            chunk_id = str(hit.get("chunk_id") or hit.get("id") or "").strip()
            if not chunk_id or chunk_id in seen_in_route:
                continue
            seen_in_route.add(chunk_id)
            scores[chunk_id] = scores.get(chunk_id, 0.0) + route.weight / (k + rank)
            chunks.setdefault(chunk_id, dict(hit))
            contributors.setdefault(chunk_id, []).append(route.name)

    ordered = sorted(
        scores.items(),
        key=lambda item: (-item[1], item[0]),
    )
    return [
        FusedHit(chunk=chunks[chunk_id], score=score, routes=contributors[chunk_id])
        for chunk_id, score in ordered[: max(0, limit)]
    ]


def sigmoid(score: float) -> float:
    """把 Reranker 的原始 logit 映射到 0 到 1，便于断崖阈值判断。"""
    if score >= 0:
        ratio = math.exp(-score)
        return 1.0 / (1.0 + ratio)
    ratio = math.exp(score)
    return ratio / (1.0 + ratio)


def cliff_cutoff(
    hits: list[dict[str, Any]],
    *,
    min_top_k: int = 3,
    max_top_k: int = 10,
    gap_abs: float = 0.15,
    score_key: str = "score",
) -> list[dict[str, Any]]:
    """在降序分数中寻找最大断崖，并保证返回数量在上下界之间。"""
    upper = min(max(0, max_top_k), len(hits))
    lower = min(max(0, min_top_k), upper)
    if upper <= 1:
        return hits[:upper]

    cutoff = upper
    largest_gap = 0.0
    for index in range(upper - 1):
        current = hits[index].get(score_key)
        following = hits[index + 1].get(score_key)
        if current is None or following is None:
            continue
        gap = float(current) - float(following)
        if gap >= gap_abs and gap > largest_gap:
            largest_gap = gap
            cutoff = index + 1
    return hits[: max(lower, cutoff)]
