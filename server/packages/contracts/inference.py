"""inference-service 的请求与响应契约。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class InferenceModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


class EmbedRequest(InferenceModel):
    texts: list[str] = Field(min_length=1, max_length=128)
    kind: Literal["document", "query"] = "document"


class EmbeddingVector(InferenceModel):
    dense: list[float]
    sparse: dict[int, float] = Field(default_factory=dict)


class EmbedResponse(InferenceModel):
    model: str
    dimension: int = Field(ge=1)
    vectors: list[EmbeddingVector]


class RerankRequest(InferenceModel):
    query: str = Field(min_length=1, max_length=32_768)
    documents: list[str] = Field(min_length=1, max_length=100)
    top_n: int | None = Field(default=None, ge=1, le=100)


class RerankResult(InferenceModel):
    index: int = Field(ge=0)
    score: float
    normalized_score: float = Field(ge=0.0, le=1.0)


class RerankResponse(InferenceModel):
    model: str
    results: list[RerankResult]


class InferenceHealthResponse(InferenceModel):
    status: Literal["ok"]
    ready: bool
    backend: str
    embedding_model: str
    reranker_model: str
