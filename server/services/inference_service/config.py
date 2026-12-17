"""推理服务配置。"""

from __future__ import annotations

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class InferenceSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="INFERENCE_",
        env_file=".env",
        extra="ignore",
    )

    backend: Literal["local", "remote", "hash_dev"] = "local"
    service_token: str = ""
    embedding_dimension: int = Field(default=1024, ge=1, le=8192)
    max_batch_size: int = Field(default=32, ge=1, le=256)
    max_documents: int = Field(default=100, ge=1, le=500)

    bge_m3_path: str = "BAAI/bge-m3"
    bge_reranker_path: str = "BAAI/bge-reranker-large"
    device: str = "cpu"
    use_fp16: bool = False

    remote_embedding_url: str = ""
    remote_embedding_api_key: str = ""
    remote_embedding_model: str = "text-embedding-v4"
    remote_rerank_url: str = ""
    remote_rerank_api_key: str = ""
    remote_rerank_model: str = "BAAI/bge-reranker-large"
    remote_timeout_seconds: float = Field(default=30.0, ge=1.0, le=300.0)
