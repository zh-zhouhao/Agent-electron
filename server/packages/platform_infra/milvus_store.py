"""Milvus 向量集合管理与稠密/稀疏混合检索。"""

from __future__ import annotations

import logging
import re
from typing import Any

from pymilvus import AnnSearchRequest, DataType, MilvusClient, WeightedRanker

logger = logging.getLogger(__name__)

_SAFE_IDENTIFIER = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_OUTPUT_FIELDS = [
    "chunk_id",
    "workspace_id",
    "document_id",
    "document_version",
    "chunk_index",
    "document_name",
    "title",
    "parent_title",
    "text",
    "page_start",
    "page_end",
    "content_hash",
    "is_active",
]


class VectorStoreError(RuntimeError):
    """向量库写入或检索失败。"""


class MilvusVectorStore:
    def __init__(
        self,
        uri: str,
        *,
        token: str = "",
        collection_prefix: str = "kb_chunks_",
        client: MilvusClient | None = None,
    ) -> None:
        self._uri = uri
        self._token = token
        self._prefix = collection_prefix
        self._client = client

    @property
    def client(self) -> MilvusClient:
        if self._client is None:
            self._client = MilvusClient(uri=self._uri, token=self._token or None)
        return self._client

    def collection_name(self, generation: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_]{1,48}", generation):
            raise VectorStoreError("索引代次名称格式无效")
        return f"{self._prefix}{generation}"

    def ensure_collection(self, generation: str, dimension: int) -> str:
        """创建带稠密余弦索引和稀疏倒排索引的切片集合。"""
        name = self.collection_name(generation)
        client = self.client
        if client.has_collection(name):
            return name

        schema = client.create_schema(enable_dynamic_field=True)
        schema.add_field("chunk_id", DataType.VARCHAR, is_primary=True, max_length=64)
        schema.add_field("workspace_id", DataType.VARCHAR, max_length=128)
        schema.add_field("document_id", DataType.VARCHAR, max_length=64)
        schema.add_field("document_version", DataType.INT64)
        schema.add_field("chunk_index", DataType.INT64)
        schema.add_field("document_name", DataType.VARCHAR, max_length=255)
        schema.add_field("title", DataType.VARCHAR, max_length=512)
        schema.add_field("parent_title", DataType.VARCHAR, max_length=512)
        schema.add_field("text", DataType.VARCHAR, max_length=65535)
        schema.add_field("page_start", DataType.INT64)
        schema.add_field("page_end", DataType.INT64)
        schema.add_field("content_hash", DataType.VARCHAR, max_length=64)
        schema.add_field("is_active", DataType.BOOL)
        schema.add_field("dense_vector", DataType.FLOAT_VECTOR, dim=dimension)
        schema.add_field("sparse_vector", DataType.SPARSE_FLOAT_VECTOR)

        index = client.prepare_index_params()
        index.add_index(
            field_name="dense_vector",
            index_name="dense_vector_index",
            index_type="AUTOINDEX",
            metric_type="COSINE",
        )
        index.add_index(
            field_name="sparse_vector",
            index_name="sparse_vector_index",
            index_type="SPARSE_INVERTED_INDEX",
            metric_type="IP",
        )
        client.create_collection(collection_name=name, schema=schema, index_params=index)
        logger.info("创建 Milvus 集合 %s，维度 %s", name, dimension)
        return name

    def stage_vectors(self, generation: str, records: list[dict[str, Any]]) -> int:
        if not records:
            return 0
        name = self.collection_name(generation)
        self.client.insert(
            collection_name=name, data=[_record_for_milvus(item) for item in records]
        )
        return len(records)

    def activate_vectors(
        self,
        generation: str,
        records: list[dict[str, Any]],
        *,
        document_id: str,
        document_version: int,
        cleanup_old: bool = True,
    ) -> None:
        """把 staged 向量切换为活动状态，可按需清理旧版本。"""
        name = self.collection_name(generation)
        active_records = [_record_for_milvus({**record, "is_active": True}) for record in records]
        if active_records:
            self.client.upsert(collection_name=name, data=active_records)
        if cleanup_old:
            self.delete_other_versions(generation, document_id, document_version)

    def delete_other_versions(self, generation: str, document_id: str, keep_version: int) -> None:
        name = self.collection_name(generation)
        safe_document_id = _require_identifier(document_id, "document_id")
        self.client.delete(
            collection_name=name,
            filter=(
                f'document_id == "{safe_document_id}" and document_version != {int(keep_version)}'
            ),
        )

    def delete_document_vectors(self, generation: str, document_id: str) -> None:
        name = self.collection_name(generation)
        safe_document_id = _require_identifier(document_id, "document_id")
        self.client.delete(collection_name=name, filter=f'document_id == "{safe_document_id}"')

    def hybrid_search(
        self,
        *,
        generation: str,
        workspace_id: str,
        dense_vector: list[float],
        sparse_vector: dict[int, float],
        limit: int,
        dense_weight: float = 0.7,
        sparse_weight: float = 0.3,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """执行当前活动版本的稠密与稀疏混合召回。"""
        name = self.collection_name(generation)
        safe_workspace_id = _require_identifier(workspace_id, "workspace_id")
        expression = f'workspace_id == "{safe_workspace_id}" and is_active == true'
        if document_ids:
            safe_ids = [_require_identifier(item, "document_id") for item in document_ids]
            joined = ",".join(f'"{item}"' for item in safe_ids)
            expression += f" and document_id in [{joined}]"

        try:
            if not sparse_vector:
                response = self.client.search(
                    collection_name=name,
                    data=[dense_vector],
                    anns_field="dense_vector",
                    search_params={"metric_type": "COSINE"},
                    filter=expression,
                    limit=limit,
                    output_fields=_OUTPUT_FIELDS,
                )
            elif not dense_vector:
                response = self.client.search(
                    collection_name=name,
                    data=[sparse_vector],
                    anns_field="sparse_vector",
                    search_params={"metric_type": "IP"},
                    filter=expression,
                    limit=limit,
                    output_fields=_OUTPUT_FIELDS,
                )
            else:
                dense_request = AnnSearchRequest(
                    data=[dense_vector],
                    anns_field="dense_vector",
                    param={"metric_type": "COSINE"},
                    expr=expression,
                    limit=limit,
                )
                sparse_request = AnnSearchRequest(
                    data=[sparse_vector],
                    anns_field="sparse_vector",
                    param={"metric_type": "IP"},
                    expr=expression,
                    limit=limit,
                )
                ranker = WeightedRanker(dense_weight, sparse_weight, norm_score=True)
                response = self.client.hybrid_search(
                    collection_name=name,
                    reqs=[dense_request, sparse_request],
                    ranker=ranker,
                    limit=limit,
                    output_fields=_OUTPUT_FIELDS,
                )
        except Exception as error:  # pragma: no cover - 依赖真实 Milvus 响应
            raise VectorStoreError("Milvus 混合检索失败") from error
        if not response or not response[0]:
            return []
        return [_hit_to_dict(hit) for hit in response[0]]

    def health_check(self) -> bool:
        try:
            self.client.list_collections()
            return True
        except Exception:  # noqa: BLE001 - 健康检查只返回布尔状态
            return False

    def close(self) -> None:
        if self._client is not None:
            self._client.close()


def _require_identifier(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not _SAFE_IDENTIFIER.fullmatch(value):
        raise VectorStoreError(f"{field_name} 格式无效")
    return value


def _hit_to_dict(hit: Any) -> dict[str, Any]:
    if isinstance(hit, dict):
        entity = hit.get("entity") or {}
        distance = hit.get("distance")
    else:
        entity = dict(getattr(hit, "entity", {}) or {})
        distance = getattr(hit, "distance", None)
    page_start = _optional_int(entity.get("page_start"))
    page_end = _optional_int(entity.get("page_end"))
    return {
        "chunk_id": str(entity.get("chunk_id") or ""),
        "workspace_id": str(entity.get("workspace_id") or ""),
        "document_id": str(entity.get("document_id") or ""),
        "document_version": int(entity.get("document_version") or 0),
        "chunk_index": int(entity.get("chunk_index") or 0),
        "document_name": str(entity.get("document_name") or ""),
        "title": str(entity.get("title") or ""),
        "parent_title": str(entity.get("parent_title") or ""),
        "text": str(entity.get("text") or ""),
        "page_start": page_start,
        "page_end": page_end,
        "score": float(distance) if distance is not None else 0.0,
    }


def _optional_int(value: Any) -> int | None:
    if value is None or value < 0:
        return None
    return int(value)


def _record_for_milvus(record: dict[str, Any]) -> dict[str, Any]:
    """远端 Embedding 可能只返回稠密向量，稀疏字段用极小占位保证集合写入合法。"""
    prepared = dict(record)
    if not prepared.get("sparse_vector"):
        prepared["sparse_vector"] = {1: 1e-6}
    return prepared
