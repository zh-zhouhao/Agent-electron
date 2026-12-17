"""Celery 导入任务入口。"""

from __future__ import annotations

import logging
from functools import lru_cache

from packages.platform_infra import (
    InferenceClient,
    MilvusVectorStore,
    MinioObjectStorage,
    create_pool,
)

from ..platform_api.infrastructure.postgres_repository import PostgresRepository
from .celery_app import celery_app
from .config import WorkerSettings
from .pipeline import ImportCancelledError, ImportPipeline, RetryableImportError

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_pipeline() -> ImportPipeline:
    settings = WorkerSettings()
    pool = create_pool(settings.database_url)
    pool.open(wait=True, timeout=30)
    repository = PostgresRepository(
        pool,
        default_generation=settings.default_index_generation,
        embedding_model=settings.embedding_model,
        embedding_dimension=settings.embedding_dimension,
    )
    storage = MinioObjectStorage(
        settings.minio_endpoint,
        settings.minio_access_key,
        settings.minio_secret_key,
        secure=settings.minio_secure,
    )
    vector_store = MilvusVectorStore(
        settings.milvus_uri,
        token=settings.milvus_token,
        collection_prefix=settings.milvus_collection_prefix,
    )
    inference = InferenceClient(
        settings.inference_service_url,
        token=settings.inference_service_token,
        timeout_seconds=settings.inference_timeout_seconds,
    )
    return ImportPipeline(
        repository=repository,
        storage=storage,
        vector_store=vector_store,
        inference=inference,
        settings=settings,
    )


@celery_app.task(
    bind=True,
    name="apps.platform_worker.tasks.import_document",
    max_retries=3,
)
def import_document(self, job_id: str) -> None:
    pipeline = get_pipeline()
    attempt = self.request.retries + 1
    try:
        pipeline.run(job_id, attempt=attempt)
    except ImportCancelledError:
        logger.info("导入任务已取消，Worker 停止处理：%s", job_id)
        return
    except RetryableImportError as error:
        if self.request.retries >= self.max_retries:
            pipeline.mark_permanently_failed(job_id, error)
            raise
        countdown = min(60, 5 * 2**self.request.retries)
        logger.warning("导入任务第 %s 次失败，将在 %s 秒后重试：%s", attempt, countdown, job_id)
        raise self.retry(exc=error, countdown=countdown) from error
