"""服务端共享的技术适配器：数据库连接池、对象存储、Milvus 和推理客户端。"""

from .db import create_pool
from .inference_client import (
    InferenceClient,
    InferenceError,
    InferenceUnavailableError,
)
from .logging import configure_logging, new_trace_id
from .milvus_store import MilvusVectorStore, VectorStoreError
from .storage import MinioObjectStorage, ObjectStorage, StorageError

__all__ = [
    "InferenceClient",
    "InferenceError",
    "InferenceUnavailableError",
    "MilvusVectorStore",
    "MinioObjectStorage",
    "ObjectStorage",
    "StorageError",
    "VectorStoreError",
    "configure_logging",
    "create_pool",
    "new_trace_id",
]
