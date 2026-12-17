"""固定导入流水线：校验、解析、规范化、切片、向量化、索引和发布。"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass
from typing import Any

from packages.platform_infra import (
    InferenceClient,
    InferenceError,
    InferenceUnavailableError,
    MilvusVectorStore,
    ObjectStorage,
    StorageError,
)
from packages.platform_infra.storage import NORMALIZED_BUCKET, RAW_BUCKET
from packages.rag_core import build_chunk_id, normalize_markdown, split_markdown

from ..platform_api.domain.ports import PlatformRepository
from .config import WorkerSettings
from .parsers import DocumentParseError, ParserRegistry

logger = logging.getLogger(__name__)

SUCCESS_STATUSES = {"SUCCEEDED", "CANCELLED"}


class ImportCancelledError(RuntimeError):
    """用户取消后停止后续阶段，不视为失败。"""


class ImportFatalError(RuntimeError):
    """不可重试的业务或格式错误。"""

    def __init__(self, message: str, *, code: str = "IMPORT_FAILED") -> None:
        super().__init__(message)
        self.code = code


class RetryableImportError(RuntimeError):
    """存储、推理或临时连接失败，可退避重试。"""


@dataclass
class ImportContext:
    job_id: str
    workspace_id: str
    document_id: str
    document_name: str
    version: int
    generation: str
    generation_dimension: int
    attempt: int
    raw_bytes: bytes = b""
    markdown: str = ""
    normalized_key: str = ""
    chunks: list[Any] | None = None
    records: list[dict[str, Any]] | None = None


class ImportPipeline:
    def __init__(
        self,
        repository: PlatformRepository,
        storage: ObjectStorage,
        vector_store: MilvusVectorStore,
        inference: InferenceClient,
        settings: WorkerSettings,
        parsers: ParserRegistry | None = None,
    ) -> None:
        self._repository = repository
        self._storage = storage
        self._vector_store = vector_store
        self._inference = inference
        self._settings = settings
        self._parsers = parsers or ParserRegistry()

    def run(self, job_id: str, *, attempt: int = 1) -> None:
        """执行完整导入状态机，失败时记录状态并决定是否可重试。"""
        job = self._repository.get_job(job_id)
        if not job:
            raise ImportFatalError("导入任务不存在", code="JOB_NOT_FOUND")
        if job.status in SUCCESS_STATUSES:
            return
        version = self._repository.get_version(job.document_id, job.version)
        if not version:
            raise ImportFatalError("导入任务对应的文档版本不存在", code="VERSION_NOT_FOUND")
        generation = self._repository.get_active_generation(job.workspace_id)
        context = ImportContext(
            job_id=job.id,
            workspace_id=job.workspace_id,
            document_id=job.document_id,
            document_name=job.document_name or "文档",
            version=job.version,
            generation=generation.generation,
            generation_dimension=generation.dimension,
            attempt=attempt,
        )
        self._repository.update_job(
            job_id,
            status="PROCESSING",
            current_stage="VALIDATING",
            progress=3,
            error_code="",
            error_message="",
            started=True,
        )
        self._repository.mark_version_failed(job.document_id, job.version, "PROCESSING")

        try:
            self._run_stage(context, "VALIDATING", 8, self._validate_stage)
            self._run_stage(context, "PARSING", 25, self._parse_stage)
            self._run_stage(context, "NORMALIZING", 35, self._normalize_stage)
            self._run_stage(context, "CHUNKING", 48, self._chunk_stage)
            self._run_stage(context, "EMBEDDING", 72, self._embed_stage)
            self._run_stage(context, "INDEXING", 84, self._index_stage)
            self._run_stage(context, "VALIDATING_INDEX", 90, self._validate_index_stage)
            self._run_stage(context, "PUBLISHING", 98, self._publish_stage)
            self._repository.update_job(
                job_id,
                status="SUCCEEDED",
                current_stage="SUCCEEDED",
                progress=100,
                error_code="",
                error_message="",
                finished=True,
            )
        except ImportCancelledError:
            self._repository.mark_version_failed(job.document_id, job.version, "CANCELLED")
            raise
        except RetryableImportError as error:
            self._repository.update_job(
                job_id,
                status="RETRY_WAIT",
                error_code="RETRYABLE_IMPORT_ERROR",
                error_message=str(error),
                increment_retry=True,
            )
            self._repository.mark_version_failed(job.document_id, job.version, "UPLOADED")
            logger.warning("导入任务可重试失败 job=%s: %s", job_id, error)
            raise
        except Exception as error:  # noqa: BLE001 - 统一写入失败终态
            error_code = error.code if isinstance(error, ImportFatalError) else "IMPORT_FAILED"
            message = str(error) or "导入失败"
            self._repository.update_job(
                job_id,
                status="FAILED",
                error_code=error_code,
                error_message=message[:500],
                finished=True,
            )
            self._repository.mark_version_failed(job.document_id, job.version, "FAILED")
            logger.exception("导入任务失败 job=%s", job_id)
            raise

    def mark_permanently_failed(self, job_id: str, error: Exception) -> None:
        job = self._repository.get_job(job_id)
        if not job or job.status in SUCCESS_STATUSES:
            return
        self._repository.update_job(
            job_id,
            status="FAILED",
            error_code="RETRY_EXHAUSTED",
            error_message=str(error)[:500],
            finished=True,
        )
        self._repository.mark_version_failed(job.document_id, job.version, "FAILED")

    def _run_stage(self, context: ImportContext, stage: str, progress: int, handler):
        current = self._repository.get_job(context.job_id)
        if not current or current.status == "CANCELLED":
            raise ImportCancelledError("任务已取消")
        self._repository.update_job(
            context.job_id,
            status="PROCESSING",
            current_stage=stage,
            progress=progress,
        )
        started = time.perf_counter()
        try:
            summary = handler(context) or {}
        except (ImportCancelledError, ImportFatalError, RetryableImportError) as error:
            duration = _elapsed_ms(started)
            self._repository.add_job_step(
                context.job_id,
                stage=stage,
                status="FAILED",
                attempt=context.attempt,
                duration_ms=duration,
                error_code=getattr(error, "code", type(error).__name__),
            )
            raise
        except Exception as error:  # noqa: BLE001
            duration = _elapsed_ms(started)
            translated = self._translate_stage_error(stage, error)
            self._repository.add_job_step(
                context.job_id,
                stage=stage,
                status="FAILED",
                attempt=context.attempt,
                duration_ms=duration,
                error_code=getattr(translated, "code", type(translated).__name__),
            )
            raise translated from error
        duration = _elapsed_ms(started)
        self._repository.add_job_step(
            context.job_id,
            stage=stage,
            status="SUCCEEDED",
            attempt=context.attempt,
            duration_ms=duration,
            output_summary=summary,
        )

    def _translate_stage_error(self, stage: str, error: Exception) -> Exception:
        if isinstance(error, (StorageError, InferenceUnavailableError, InferenceError)):
            return RetryableImportError(f"{stage} 依赖暂时不可用")
        if stage == "VALIDATING" and isinstance(error, ValueError):
            return ImportFatalError(str(error), code="VALIDATION_FAILED")
        if isinstance(error, DocumentParseError):
            return ImportFatalError(str(error), code="PARSE_FAILED")
        return ImportFatalError("导入阶段执行失败", code=f"{stage}_FAILED")

    def _validate_stage(self, context: ImportContext) -> dict:
        version = self._repository.get_version(context.document_id, context.version)
        if not version:
            raise ImportFatalError("文档版本不存在", code="VERSION_NOT_FOUND")
        data = self._storage.get_bytes(RAW_BUCKET, version.object_key)
        if len(data) > self._settings.max_upload_bytes:
            raise ImportFatalError("上传文件超过大小限制", code="FILE_TOO_LARGE")
        if hashlib.sha256(data).hexdigest() != version.content_sha256:
            raise ImportFatalError("上传文件摘要校验失败", code="CHECKSUM_MISMATCH")
        context.raw_bytes = data
        return {"bytes": len(data)}

    def _parse_stage(self, context: ImportContext) -> dict:
        try:
            context.markdown = self._parsers.parse(context.document_name, context.raw_bytes)
        except DocumentParseError as error:
            raise ImportFatalError(str(error), code="PARSE_FAILED") from error
        return {"chars": len(context.markdown)}

    def _normalize_stage(self, context: ImportContext) -> dict:
        context.markdown = normalize_markdown(context.markdown)
        key = (
            f"normalized/{context.workspace_id}/{context.document_id}/"
            f"v{context.version}/document.md"
        )
        self._storage.put_bytes(
            NORMALIZED_BUCKET,
            key,
            context.markdown.encode("utf-8"),
            "text/markdown; charset=utf-8",
        )
        context.normalized_key = key
        return {"chars": len(context.markdown), "objectKey": key}

    def _chunk_stage(self, context: ImportContext) -> dict:
        try:
            context.chunks = split_markdown(
                context.markdown,
                max_chars=self._settings.max_chunk_chars,
                min_chars=self._settings.min_chunk_chars,
            )
        except ValueError as error:
            raise ImportFatalError(str(error), code="EMPTY_DOCUMENT") from error
        return {"chunks": len(context.chunks)}

    def _embed_stage(self, context: ImportContext) -> dict:
        chunks = context.chunks or []
        raw_records: list[dict[str, Any]] = []
        batch_size = self._settings.embed_batch_size
        for offset in range(0, len(chunks), batch_size):
            batch = chunks[offset : offset + batch_size]
            texts = [f"{context.document_name}\n{chunk.content}" for chunk in batch]
            try:
                model, vectors = self._inference.embed(texts, kind="document")
            except (InferenceUnavailableError, InferenceError) as error:
                raise RetryableImportError("Embedding 服务暂时不可用") from error
            if len(vectors) != len(batch):
                raise RetryableImportError("Embedding 返回数量与切片数量不一致")
            for chunk, vector in zip(batch, vectors, strict=True):
                if len(vector.dense) != context.generation_dimension:
                    raise ImportFatalError(
                        "Embedding 维度与索引配置不一致",
                        code="DIMENSION_MISMATCH",
                    )
                raw_records.append(
                    {
                        "chunk_id": build_chunk_id(
                            context.document_id, context.version, chunk.index
                        ),
                        "workspace_id": context.workspace_id,
                        "document_id": context.document_id,
                        "document_version": context.version,
                        "chunk_index": chunk.index,
                        "document_name": context.document_name,
                        "title": chunk.title[:512],
                        "parent_title": chunk.parent_title[:512],
                        "text": chunk.content,
                        "page_start": chunk.page_start if chunk.page_start is not None else -1,
                        "page_end": chunk.page_end if chunk.page_end is not None else -1,
                        "content_hash": hashlib.sha256(chunk.content.encode("utf-8")).hexdigest(),
                        "is_active": False,
                        "dense_vector": vector.dense,
                        "sparse_vector": vector.sparse,
                    }
                )
        context.records = raw_records
        return {"vectors": len(raw_records), "model": self._settings.embedding_model}

    def _index_stage(self, context: ImportContext) -> dict:
        records = context.records or []
        self._vector_store.ensure_collection(context.generation, context.generation_dimension)
        count = self._vector_store.stage_vectors(context.generation, records)
        return {"inserted": count, "generation": context.generation}

    def _validate_index_stage(self, context: ImportContext) -> dict:
        records = context.records or []
        chunks = context.chunks or []
        if not records or len(records) != len(chunks):
            raise ImportFatalError("索引片段数量校验失败", code="INDEX_VALIDATION_FAILED")
        if any(not item["chunk_id"] or not item["dense_vector"] for item in records):
            raise ImportFatalError("索引记录缺少稳定编号或向量", code="INDEX_VALIDATION_FAILED")
        return {"records": len(records)}

    def _publish_stage(self, context: ImportContext) -> dict:
        records = context.records or []
        # 1. 先让新版本向量处于可读状态，但暂不删除旧版本，避免数据库切换前丢失旧命中。
        self._vector_store.activate_vectors(
            context.generation,
            records,
            document_id=context.document_id,
            document_version=context.version,
            cleanup_old=False,
        )
        # 2. 数据库事务切换活动版本。查询会二次校验活动版本，防止短暂新旧并存泄漏。
        self._repository.mark_version_published(
            workspace_id=context.workspace_id,
            document_id=context.document_id,
            version=context.version,
            chunk_count=len(records),
            normalized_key=context.normalized_key,
            generation=context.generation,
        )
        # 3. 清理旧版本向量；即使清理失败，旧版本也会被数据库活动版本过滤。
        try:
            self._vector_store.delete_other_versions(
                context.generation, context.document_id, context.version
            )
        except Exception:  # noqa: BLE001
            logger.warning(
                "旧版本向量清理失败，等待后台补偿 document_id=%s version=%s",
                context.document_id,
                context.version,
            )
        return {"version": context.version, "chunks": len(records)}


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
