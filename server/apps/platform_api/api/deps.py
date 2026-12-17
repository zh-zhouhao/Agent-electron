"""应用依赖装配，测试可通过 ServiceOverrides 替换外部适配器。"""

from __future__ import annotations

from dataclasses import dataclass

from packages.platform_infra import (
    InferenceClient,
    MilvusVectorStore,
    MinioObjectStorage,
    ObjectStorage,
    create_pool,
)

from ..application.documents import DocumentService
from ..application.jobs import JobService
from ..application.search import SearchService
from ..application.uploads import UploadService
from ..config import PlatformSettings
from ..domain.ports import FixedLlmPort, JobQueue, PlatformRepository
from ..infrastructure.fixed_llm import FixedLlmClient
from ..infrastructure.postgres_repository import PostgresRepository
from ..infrastructure.queue import CeleryJobQueue


@dataclass
class ServiceOverrides:
    repository: PlatformRepository | None = None
    storage: ObjectStorage | None = None
    vector_store: MilvusVectorStore | None = None
    inference: InferenceClient | None = None
    llm: FixedLlmPort | None = None
    job_queue: JobQueue | None = None
    managed: bool = True
    enable_outbox_relay: bool = True


@dataclass
class AppServices:
    settings: PlatformSettings
    repository: PlatformRepository
    storage: ObjectStorage
    vector_store: MilvusVectorStore
    inference: InferenceClient
    llm: FixedLlmPort | None
    job_queue: JobQueue
    uploads: UploadService
    documents: DocumentService
    jobs: JobService
    search: SearchService
    managed: bool
    enable_outbox_relay: bool


def build_services(
    settings: PlatformSettings,
    overrides: ServiceOverrides | None = None,
) -> AppServices:
    resolved = overrides or ServiceOverrides()
    repository: PlatformRepository
    if resolved.repository is not None:
        repository = resolved.repository
    else:
        pool = create_pool(settings.database_url)
        repository = PostgresRepository(
            pool,
            default_generation=settings.default_index_generation,
            embedding_model=settings.embedding_model,
            embedding_dimension=settings.embedding_dimension,
        )
    storage = resolved.storage or MinioObjectStorage(
        settings.minio_endpoint,
        settings.minio_access_key,
        settings.minio_secret_key,
        secure=settings.minio_secure,
    )
    vector_store = resolved.vector_store or MilvusVectorStore(
        settings.milvus_uri,
        token=settings.milvus_token,
        collection_prefix=settings.milvus_collection_prefix,
    )
    inference = resolved.inference or InferenceClient(
        settings.inference_service_url,
        token=settings.inference_service_token,
        timeout_seconds=settings.inference_timeout_seconds,
    )
    llm = resolved.llm
    if llm is None and settings.llm_base_url.strip() and settings.llm_model.strip():
        llm = FixedLlmClient(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    job_queue = resolved.job_queue or CeleryJobQueue(settings.redis_url)

    uploads = UploadService(repository, storage, job_queue, settings)
    documents = DocumentService(repository, vector_store, job_queue)
    jobs = JobService(repository, job_queue)
    search = SearchService(repository, vector_store, inference, llm)
    return AppServices(
        settings=settings,
        repository=repository,
        storage=storage,
        vector_store=vector_store,
        inference=inference,
        llm=llm,
        job_queue=job_queue,
        uploads=uploads,
        documents=documents,
        jobs=jobs,
        search=search,
        managed=resolved.managed,
        enable_outbox_relay=resolved.enable_outbox_relay,
    )
