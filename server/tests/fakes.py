"""测试使用内存适配器，覆盖真实接口而不依赖外部容器。"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime

from apps.platform_api.domain.entities import (
    DocumentDetailRecord,
    DocumentSummaryRecord,
    DocumentVersionRecord,
    ImportJobRecord,
    ImportJobStepRecord,
    IndexGenerationRecord,
    OutboxEventRecord,
    UploadSessionRecord,
    WorkspaceRecord,
)
from packages.contracts.inference import RerankResponse
from packages.platform_infra import InferenceUnavailableError
from services.inference_service.backends import HashDevBackend


class InMemoryPlatformRepository:
    def __init__(self) -> None:
        self.workspaces: dict[str, WorkspaceRecord] = {}
        self.uploads: dict[str, UploadSessionRecord] = {}
        self.documents: dict[str, dict] = {}
        self.versions: dict[tuple[str, int], DocumentVersionRecord] = {}
        self.jobs: dict[str, ImportJobRecord] = {}
        self.steps: dict[str, list[ImportJobStepRecord]] = {}
        self.generations: dict[tuple[str, str], IndexGenerationRecord] = {}
        self.outbox: dict[int, OutboxEventRecord] = {}
        self.idempotency: dict[tuple[str, str], dict] = {}
        self._next_outbox = 1

    def ensure_workspace(self, workspace_id: str, name: str) -> None:
        self.workspaces.setdefault(workspace_id, WorkspaceRecord(id=workspace_id, name=name))
        self.generations.setdefault(
            (workspace_id, "v1"),
            IndexGenerationRecord(
                workspace_id=workspace_id,
                generation="v1",
                embedding_model="hash-dev",
                dimension=16,
                status="ACTIVE",
            ),
        )

    def list_workspaces(self) -> list[WorkspaceRecord]:
        return list(self.workspaces.values())

    def create_upload(self, upload: UploadSessionRecord) -> None:
        self.uploads[upload.id] = upload

    def get_upload(self, upload_id: str) -> UploadSessionRecord | None:
        return self.uploads.get(upload_id)

    def update_upload_content(self, upload_id: str, received_bytes: int, sha256: str) -> None:
        session = self.uploads[upload_id]
        self.uploads[upload_id] = replace(
            session,
            received_bytes=received_bytes,
            sha256=sha256,
            temp_object_key=f"uploads/{upload_id}",
            status="UPLOADED",
        )

    def complete_upload(
        self,
        upload_id: str,
        *,
        job_id: str,
        content_sha256: str,
        byte_size: int,
        content_type: str,
        object_key: str,
        generation: str,
    ) -> tuple[DocumentVersionRecord, ImportJobRecord, int]:
        upload = self.uploads[upload_id]
        assert upload.status == "UPLOADED" and upload.sha256 == content_sha256
        now = datetime.now(UTC)
        existing = next(
            (
                doc
                for doc in self.documents.values()
                if doc["workspace_id"] == upload.workspace_id
                and doc["name"].casefold() == upload.name.casefold()
                and doc["deleted_at"] is None
            ),
            None,
        )
        if existing:
            document_id = existing["id"]
            existing_versions = [
                item.version for item in self.versions.values() if item.document_id == document_id
            ]
            version = max(existing_versions, default=0) + 1
            existing["name"] = upload.name
            existing["updated_at"] = now
        else:
            document_id = uuid.uuid4().hex
            version = 1
            self.documents[document_id] = {
                "id": document_id,
                "workspace_id": upload.workspace_id,
                "name": upload.name,
                "created_at": now,
                "updated_at": now,
                "deleted_at": None,
            }
        version_record = DocumentVersionRecord(
            id=uuid.uuid4().hex,
            workspace_id=upload.workspace_id,
            document_id=document_id,
            version=version,
            content_sha256=content_sha256,
            byte_size=byte_size,
            content_type=content_type,
            object_key=object_key,
            normalized_key=None,
            chunk_count=0,
            status="UPLOADED",
            index_generation=generation,
            active=False,
            created_at=now,
            published_at=None,
        )
        self.versions[(document_id, version)] = version_record
        job = ImportJobRecord(
            id=job_id,
            workspace_id=upload.workspace_id,
            document_id=document_id,
            document_name=upload.name,
            version=version,
            status="QUEUED",
            current_stage="QUEUED",
            progress=0,
            error_code=None,
            error_message=None,
            retry_count=0,
            created_at=now,
            updated_at=now,
            steps=[],
        )
        self.jobs[job_id] = job
        self.steps[job_id] = []
        self.uploads[upload_id] = replace(
            upload,
            status="COMPLETED",
            document_id=document_id,
            version=version,
        )
        outbox_id = self._add_outbox("import.requested", {"jobId": job_id})
        return version_record, job, outbox_id

    def list_documents(self, workspace_id: str) -> list[DocumentSummaryRecord]:
        items = []
        for doc in self.documents.values():
            if doc["workspace_id"] != workspace_id or doc["deleted_at"] is not None:
                continue
            versions = [item for item in self.versions.values() if item.document_id == doc["id"]]
            latest = max(versions, key=lambda item: item.version) if versions else None
            items.append(
                DocumentSummaryRecord(
                    id=doc["id"],
                    name=doc["name"],
                    chunks=latest.chunk_count if latest else 0,
                    version=latest.version if latest else 0,
                    status=latest.status if latest else "UPLOADED",
                    updated_at=doc["updated_at"],
                )
            )
        return sorted(items, key=lambda item: item.name)

    def get_document_detail(
        self, workspace_id: str, document_id: str
    ) -> DocumentDetailRecord | None:
        doc = self.documents.get(document_id)
        if not doc or doc["workspace_id"] != workspace_id or doc["deleted_at"] is not None:
            return None
        versions = sorted(
            (item for item in self.versions.values() if item.document_id == document_id),
            key=lambda item: item.version,
            reverse=True,
        )
        latest = versions[0] if versions else None
        return DocumentDetailRecord(
            id=document_id,
            name=doc["name"],
            chunks=latest.chunk_count if latest else 0,
            version=latest.version if latest else 0,
            status=latest.status if latest else "UPLOADED",
            updated_at=doc["updated_at"],
            versions=versions,
        )

    def soft_delete_document(self, workspace_id: str, document_id: str) -> bool:
        doc = self.documents.get(document_id)
        if not doc or doc["workspace_id"] != workspace_id or doc["deleted_at"] is not None:
            return False
        doc["deleted_at"] = datetime.now(UTC)
        for key, version in list(self.versions.items()):
            if version.document_id == document_id:
                self.versions[key] = replace(version, active=False)
        for job_id, job in list(self.jobs.items()):
            if job.document_id == document_id and job.status in {
                "QUEUED",
                "PROCESSING",
                "RETRY_WAIT",
            }:
                self.jobs[job_id] = replace(job, status="CANCELLED", current_stage="CANCELLED")
        return True

    def create_reindex_job(
        self, workspace_id: str, document_id: str
    ) -> tuple[ImportJobRecord, int] | None:
        detail = self.get_document_detail(workspace_id, document_id)
        if not detail or not detail.versions:
            return None
        latest = detail.versions[0]
        now = datetime.now(UTC)
        version_number = latest.version + 1
        generation = self.get_active_generation(workspace_id)
        new_version = DocumentVersionRecord(
            id=uuid.uuid4().hex,
            workspace_id=workspace_id,
            document_id=document_id,
            version=version_number,
            content_sha256=latest.content_sha256,
            byte_size=latest.byte_size,
            content_type=latest.content_type,
            object_key=latest.object_key,
            normalized_key=None,
            chunk_count=0,
            status="UPLOADED",
            index_generation=generation.generation,
            active=False,
            created_at=now,
            published_at=None,
        )
        self.versions[(document_id, version_number)] = new_version
        job_id = uuid.uuid4().hex
        job = ImportJobRecord(
            id=job_id,
            workspace_id=workspace_id,
            document_id=document_id,
            document_name=detail.name,
            version=version_number,
            status="QUEUED",
            current_stage="QUEUED",
            progress=0,
            error_code=None,
            error_message=None,
            retry_count=0,
            created_at=now,
            updated_at=now,
            steps=[],
        )
        self.jobs[job_id] = job
        self.steps[job_id] = []
        return job, self._add_outbox("import.requested", {"jobId": job_id})

    def get_version(self, document_id: str, version: int) -> DocumentVersionRecord | None:
        return self.versions.get((document_id, version))

    def get_job(self, job_id: str) -> ImportJobRecord | None:
        job = self.jobs.get(job_id)
        if not job:
            return None
        return replace(job, steps=list(self.steps.get(job_id, [])))

    def list_jobs(self, workspace_id: str, limit: int = 50) -> list[ImportJobRecord]:
        jobs = [job for job in self.jobs.values() if job.workspace_id == workspace_id]
        return sorted(jobs, key=lambda item: item.created_at, reverse=True)[:limit]

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        current_stage: str | None = None,
        progress: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        increment_retry: bool = False,
        started: bool = False,
        finished: bool = False,
    ) -> None:
        del started, finished
        job = self.jobs[job_id]
        self.jobs[job_id] = replace(
            job,
            status=status if status is not None else job.status,
            current_stage=current_stage if current_stage is not None else job.current_stage,
            progress=progress if progress is not None else job.progress,
            error_code=error_code if error_code is not None else job.error_code,
            error_message=error_message if error_message is not None else job.error_message,
            retry_count=job.retry_count + 1 if increment_retry else job.retry_count,
            updated_at=datetime.now(UTC),
        )

    def add_job_step(
        self,
        job_id: str,
        *,
        stage: str,
        status: str,
        attempt: int,
        duration_ms: int | None,
        error_code: str | None = None,
        input_summary: dict | None = None,
        output_summary: dict | None = None,
    ) -> None:
        del input_summary, output_summary
        self.steps.setdefault(job_id, []).append(
            ImportJobStepRecord(
                stage=stage,
                status=status,
                attempt=attempt,
                duration_ms=duration_ms,
                error_code=error_code,
                created_at=datetime.now(UTC),
            )
        )

    def get_active_generation(self, workspace_id: str) -> IndexGenerationRecord:
        active = [
            generation
            for (ws, _), generation in self.generations.items()
            if ws == workspace_id and generation.status == "ACTIVE"
        ]
        if not active:
            generation = IndexGenerationRecord(
                workspace_id=workspace_id,
                generation="v1",
                embedding_model="hash-dev",
                dimension=16,
                status="ACTIVE",
            )
            self.generations[(workspace_id, "v1")] = generation
            return generation
        return active[0]

    def mark_version_published(
        self,
        *,
        workspace_id: str,
        document_id: str,
        version: int,
        chunk_count: int,
        normalized_key: str,
        generation: str,
    ) -> None:
        now = datetime.now(UTC)
        for key, item in list(self.versions.items()):
            if item.document_id == document_id and item.active and item.version != version:
                self.versions[key] = replace(item, active=False)
        current = self.versions[(document_id, version)]
        self.versions[(document_id, version)] = replace(
            current,
            active=True,
            status="PUBLISHED",
            chunk_count=chunk_count,
            normalized_key=normalized_key,
            index_generation=generation,
            published_at=now,
        )
        self.documents[document_id]["updated_at"] = now

    def mark_version_failed(self, document_id: str, version: int, status: str) -> None:
        current = self.versions[(document_id, version)]
        self.versions[(document_id, version)] = replace(current, status=status)

    def get_active_document_versions(
        self, workspace_id: str, pairs: set[tuple[str, int]]
    ) -> set[tuple[str, int]]:
        valid = set()
        for document_id, version in pairs:
            doc = self.documents.get(document_id)
            item = self.versions.get((document_id, version))
            if (
                doc
                and doc["workspace_id"] == workspace_id
                and doc["deleted_at"] is None
                and item
                and item.active
            ):
                valid.add((document_id, version))
        return valid

    def list_pending_outbox(self, limit: int = 20) -> list[OutboxEventRecord]:
        return [item for item in self.outbox.values() if item.status == "PENDING"][:limit]

    def mark_outbox_processed(self, event_id: int) -> None:
        event = self.outbox[event_id]
        self.outbox[event_id] = replace(event, status="PROCESSED")

    def get_idempotency(self, scope: str, key: str) -> dict | None:
        value = self.idempotency.get((scope, key))
        return dict(value) if value is not None else None

    def save_idempotency(self, scope: str, key: str, response: dict) -> None:
        self.idempotency[(scope, key)] = dict(response)

    def health_check(self) -> bool:
        return True

    def open(self, *, wait: bool = True, timeout: float = 30.0) -> None:
        del wait, timeout

    def close(self) -> None:
        return None

    def _add_outbox(self, topic: str, payload: dict) -> int:
        event_id = self._next_outbox
        self._next_outbox += 1
        self.outbox[event_id] = OutboxEventRecord(
            id=event_id, topic=topic, payload=payload, status="PENDING"
        )
        return event_id


class InMemoryObjectStorage:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def ensure_buckets(self) -> None:
        return None

    def put_bytes(self, bucket: str, object_key: str, data: bytes, content_type: str) -> None:
        del content_type
        self.objects[(bucket, object_key)] = data

    def get_bytes(self, bucket: str, object_key: str) -> bytes:
        return self.objects[(bucket, object_key)]

    def copy_object(
        self, source_bucket: str, source_key: str, target_bucket: str, target_key: str
    ) -> None:
        self.objects[(target_bucket, target_key)] = self.objects[(source_bucket, source_key)]

    def remove_object(self, bucket: str, object_key: str) -> None:
        self.objects.pop((bucket, object_key), None)


class RecordingJobQueue:
    def __init__(self) -> None:
        self.enqueued: list[str] = []
        self.fail_next = False

    def enqueue_import(self, job_id: str) -> None:
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("模拟队列不可用")
        self.enqueued.append(job_id)


class FakeInferenceClient:
    def __init__(self, dimension: int = 16) -> None:
        self.engine = HashDevBackend(dimension)
        self.fail_embed = False
        self.fail_rerank = False

    def embed(self, texts: list[str], *, kind: str = "document"):
        if self.fail_embed:
            raise InferenceUnavailableError("模拟 Embedding 不可用")
        return self.engine.info.embedding_model, self.engine.embed(texts, kind)

    def rerank(self, query: str, documents: list[str], *, top_n: int | None = None):
        if self.fail_rerank:
            raise InferenceUnavailableError("模拟 Reranker 不可用")
        model, results = self.engine.rerank(query, documents, top_n)
        return RerankResponse(model=model, results=list(results))

    def ready(self) -> bool:
        return True

    def close(self) -> None:
        return None


class InMemoryVectorStore:
    def __init__(self) -> None:
        self.collections: set[str] = set()
        self.records: dict[tuple[str, str], dict] = {}

    def collection_name(self, generation: str) -> str:
        return f"kb_chunks_{generation}"

    def ensure_collection(self, generation: str, dimension: int) -> str:
        del dimension
        name = self.collection_name(generation)
        self.collections.add(name)
        return name

    def stage_vectors(self, generation: str, records: list[dict]) -> int:
        name = self.collection_name(generation)
        for record in records:
            self.records[(name, record["chunk_id"])] = dict(record)
        return len(records)

    def activate_vectors(
        self,
        generation: str,
        records: list[dict],
        *,
        document_id: str,
        document_version: int,
        cleanup_old: bool = True,
    ) -> None:
        del document_id, document_version
        name = self.collection_name(generation)
        for record in records:
            self.records[(name, record["chunk_id"])] = {**record, "is_active": True}
        if cleanup_old:
            self.delete_other_versions(
                generation,
                records[0]["document_id"],
                records[0]["document_version"],
            )

    def delete_other_versions(self, generation: str, document_id: str, keep_version: int) -> None:
        name = self.collection_name(generation)
        for key, record in list(self.records.items()):
            if (
                key[0] == name
                and record["document_id"] == document_id
                and record["document_version"] != keep_version
            ):
                del self.records[key]

    def delete_document_vectors(self, generation: str, document_id: str) -> None:
        name = self.collection_name(generation)
        for key, record in list(self.records.items()):
            if key[0] == name and record["document_id"] == document_id:
                del self.records[key]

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
    ) -> list[dict]:
        name = self.collection_name(generation)
        scored = []
        for (collection, _), record in self.records.items():
            if collection != name or not record.get("is_active"):
                continue
            if record["workspace_id"] != workspace_id:
                continue
            if document_ids and record["document_id"] not in document_ids:
                continue
            dense_score = sum(
                left * right
                for left, right in zip(dense_vector, record["dense_vector"], strict=True)
            )
            sparse_score = sum(
                weight * float(record["sparse_vector"].get(token, 0.0))
                for token, weight in sparse_vector.items()
            )
            score = dense_weight * dense_score + sparse_weight * sparse_score
            scored.append(
                {
                    "chunk_id": record["chunk_id"],
                    "workspace_id": record["workspace_id"],
                    "document_id": record["document_id"],
                    "document_version": record["document_version"],
                    "chunk_index": record["chunk_index"],
                    "document_name": record["document_name"],
                    "title": record["title"],
                    "parent_title": record["parent_title"],
                    "text": record["text"],
                    "page_start": record["page_start"] if record["page_start"] >= 0 else None,
                    "page_end": record["page_end"] if record["page_end"] >= 0 else None,
                    "score": score,
                }
            )
        scored.sort(key=lambda item: (-item["score"], item["chunk_id"]))
        return scored[:limit]

    def health_check(self) -> bool:
        return True


class FakeLlm:
    def __init__(self) -> None:
        self.fail = False

    def rewrite_query(self, query: str) -> str:
        if self.fail:
            raise RuntimeError("模拟改写失败")
        return query

    def generate_hypothetical_document(self, query: str) -> str:
        if self.fail:
            raise RuntimeError("模拟 HyDE 失败")
        return f"关于 {query} 的通用技术说明"

    def close(self) -> None:
        return None
