"""platform-worker 环境配置。"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PLATFORM_",
        env_file=".env",
        extra="ignore",
    )

    database_url: str = "postgresql://platform:platform@postgres:5432/platform"
    redis_url: str = "redis://redis:6379/0"
    milvus_uri: str = "http://milvus:19530"
    milvus_token: str = ""
    milvus_collection_prefix: str = "kb_chunks_"
    default_index_generation: str = "v1"
    embedding_model: str = "BAAI/bge-m3"
    embedding_dimension: int = Field(default=1024, ge=1, le=8192)

    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_secure: bool = False

    inference_service_url: str = "http://inference-service:8002"
    inference_service_token: str = ""
    inference_timeout_seconds: float = Field(default=60.0, ge=1.0, le=300.0)

    max_chunk_chars: int = Field(default=1000, ge=100, le=4000)
    min_chunk_chars: int = Field(default=500, ge=0, le=4000)
    embed_batch_size: int = Field(default=16, ge=1, le=128)
    max_upload_bytes: int = Field(default=16 * 1024 * 1024, ge=1024)
