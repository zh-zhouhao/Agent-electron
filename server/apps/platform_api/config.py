"""platform-api 的环境配置。"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class PlatformSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PLATFORM_",
        env_file=".env",
        extra="ignore",
    )

    version: str = "0.1.0"
    service_token: str = ""
    default_workspace_id: str = "default"
    default_workspace_name: str = "默认知识空间"
    default_user_id: str = "local-user"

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
    inference_timeout_seconds: float = Field(default=30.0, ge=1.0, le=300.0)

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = Field(default=15.0, ge=1.0, le=120.0)

    max_upload_bytes: int = Field(default=16 * 1024 * 1024, ge=1024)
    upload_session_ttl_minutes: int = Field(default=30, ge=1, le=1440)
    max_search_candidates: int = Field(default=100, ge=1, le=200)

    def validate_runtime(self) -> None:
        """生产启动前检查无法安全降级的配置。"""
        if not self.service_token.strip():
            raise RuntimeError("请设置 PLATFORM_SERVICE_TOKEN 作为服务端访问凭据。")
