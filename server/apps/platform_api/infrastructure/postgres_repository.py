"""PostgreSQL 仓储实现，所有写操作保持显式事务边界。"""

from __future__ import annotations

import uuid

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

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


class RepositoryError(RuntimeError):
    """仓储状态不满足业务前置条件。"""


class PostgresRepository:
    def __init__(
        self,
        pool: ConnectionPool,
        *,
        default_generation: str = "v1",
        embedding_model: str = "BAAI/bge-m3",
        embedding_dimension: int = 1024,
    ) -> None:
        self._pool = pool
        self._default_generation = default_generation
        self._embedding_model = embedding_model
        self._embedding_dimension = embedding_dimension

    def ensure_workspace(self, workspace_id: str, name: str) -> None:
        with self._pool.connection() as conn, conn.transaction():
            conn.execute(
                """
                INSERT INTO workspaces (id, name)
                VALUES (%s, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (workspace_id, name),
            )
            conn.execute(
                """
                INSERT INTO index_generations (
                    workspace_id, generation, embedding_model, dimension, status, activated_at
                )
                VALUES (%s, %s, %s, %s, 'ACTIVE', NOW())
                ON CONFLICT (workspace_id, generation) DO NOTHING
                """,
                (
                    workspace_id,
                    self._default_generation,
                    self._embedding_model,
                    self._embedding_dimension,
                ),
            )

    def list_workspaces(self) -> list[WorkspaceRecord]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                "SELECT id, name FROM workspaces ORDER BY created_at, id"
            ).fetchall()
        return [WorkspaceRecord(id=row["id"], name=row["name"]) for row in rows]

    def create_upload(self, upload: UploadSessionRecord) -> None:
        with self._pool.connection() as conn, conn.transaction():
            conn.execute(
                """
                INSERT INTO upload_sessions (
                    id, workspace_id, name, content_type, expected_size,
                    received_bytes, sha256, temp_object_key, status, document_id,
                    version, created_at, expires_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    upload.id,
                    upload.workspace_id,
                    upload.name,
                    upload.content_type,
                    upload.expected_size,
                    upload.received_bytes,
                    upload.sha256,
                    upload.temp_object_key,
                    upload.status,
                    upload.document_id,
                    upload.version,
                    upload.created_at,
                    upload.expires_at,
                ),
            )

    def get_upload(self, upload_id: str) -> UploadSessionRecord | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT id, workspace_id, name, content_type, expected_size,
                       received_bytes, sha256, temp_object_key, status,
                       document_id, version, created_at, expires_at
                FROM upload_sessions WHERE id = %s
                """,
                (upload_id,),
            ).fetchone()
        return _upload_from_row(row) if row else None

    def update_upload_content(self, upload_id: str, received_bytes: int, sha256: str) -> None:
        with self._pool.connection() as conn, conn.transaction():
            result = conn.execute(
                """
                UPDATE upload_sessions
                SET received_bytes = %s, sha256 = %s, status = 'UPLOADED',
                    temp_object_key = COALESCE(temp_object_key, %s)
                WHERE id = %s AND status IN ('CREATED', 'UPLOADED')
                """,
                (received_bytes, sha256, f"uploads/{upload_id}", upload_id),
            )
            if result.rowcount == 0:
                raise RepositoryError("上传会话不存在或状态不允许写入")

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
        with self._pool.connection() as conn, conn.transaction():
            upload = conn.execute(
                """
                SELECT * FROM upload_sessions
                WHERE id = %s
                FOR UPDATE
                """,
                (upload_id,),
            ).fetchone()
            if not upload:
                raise RepositoryError("上传会话不存在")
            if upload["status"] != "UPLOADED":
                raise RepositoryError("上传会话尚未完成文件写入或已经完成")
            if upload["sha256"] != content_sha256:
                raise RepositoryError("上传文件摘要不一致")

            document_row = conn.execute(
                """
                SELECT id FROM documents
                WHERE workspace_id = %s AND LOWER(name) = LOWER(%s) AND deleted_at IS NULL
                FOR UPDATE
                """,
                (upload["workspace_id"], upload["name"]),
            ).fetchone()
            if document_row:
                document_id = document_row["id"]
                version = conn.execute(
                    """
                    SELECT COALESCE(MAX(version), 0) + 1 AS next
                    FROM document_versions
                    WHERE document_id = %s
                    """,
                    (document_id,),
                ).fetchone()["next"]
                conn.execute(
                    "UPDATE documents SET name = %s, updated_at = NOW() WHERE id = %s",
                    (upload["name"], document_id),
                )
            else:
                document_id = uuid.uuid4().hex
                version = 1
                conn.execute(
                    """
                    INSERT INTO documents (id, workspace_id, name)
                    VALUES (%s, %s, %s)
                    """,
                    (document_id, upload["workspace_id"], upload["name"]),
                )

            version_id = uuid.uuid4().hex
            conn.execute(
                """
                INSERT INTO document_versions (
                    id, workspace_id, document_id, version, content_sha256,
                    byte_size, content_type, object_key, chunk_count, status,
                    index_generation, active
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 0, 'UPLOADED', %s, FALSE)
                """,
                (
                    version_id,
                    upload["workspace_id"],
                    document_id,
                    version,
                    content_sha256,
                    byte_size,
                    content_type,
                    object_key,
                    generation,
                ),
            )
            conn.execute(
                """
                INSERT INTO import_jobs (
                    id, workspace_id, document_id, version, status,
                    current_stage, progress
                )
                VALUES (%s, %s, %s, %s, 'QUEUED', 'QUEUED', 0)
                """,
                (job_id, upload["workspace_id"], document_id, version),
            )
            conn.execute(
                """
                UPDATE upload_sessions
                SET status = 'COMPLETED', document_id = %s, version = %s
                WHERE id = %s
                """,
                (document_id, version, upload_id),
            )
            outbox_row = conn.execute(
                """
                INSERT INTO outbox_events (topic, payload)
                VALUES ('import.requested', %s)
                RETURNING id
                """,
                (
                    Jsonb(
                        {
                            "jobId": job_id,
                            "workspaceId": upload["workspace_id"],
                            "documentId": document_id,
                            "version": version,
                        }
                    ),
                ),
            ).fetchone()
            version_row = conn.execute(
                "SELECT * FROM document_versions WHERE id = %s", (version_id,)
            ).fetchone()
            job_row = conn.execute(
                """
                SELECT j.*, d.name AS document_name
                FROM import_jobs j JOIN documents d ON d.id = j.document_id
                WHERE j.id = %s
                """,
                (job_id,),
            ).fetchone()
        return _version_from_row(version_row), _job_from_row(job_row, []), int(outbox_row["id"])

    def list_documents(self, workspace_id: str) -> list[DocumentSummaryRecord]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT d.id, d.name,
                       COALESCE(v.chunk_count, 0) AS chunks,
                       COALESCE(v.version, 0) AS version,
                       COALESCE(v.status, 'UPLOADED') AS status,
                       d.updated_at
                FROM documents d
                LEFT JOIN LATERAL (
                    SELECT version, chunk_count, status
                    FROM document_versions
                    WHERE document_id = d.id
                    ORDER BY version DESC
                    LIMIT 1
                ) v ON TRUE
                WHERE d.workspace_id = %s AND d.deleted_at IS NULL
                ORDER BY d.updated_at DESC, d.name
                """,
                (workspace_id,),
            ).fetchall()
        return [
            DocumentSummaryRecord(
                id=row["id"],
                name=row["name"],
                chunks=row["chunks"],
                version=row["version"],
                status=row["status"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def get_document_detail(
        self, workspace_id: str, document_id: str
    ) -> DocumentDetailRecord | None:
        with self._pool.connection() as conn:
            document = conn.execute(
                """
                SELECT id, name, updated_at
                FROM documents
                WHERE id = %s AND workspace_id = %s AND deleted_at IS NULL
                """,
                (document_id, workspace_id),
            ).fetchone()
            if not document:
                return None
            rows = conn.execute(
                """
                SELECT * FROM document_versions
                WHERE document_id = %s AND workspace_id = %s
                ORDER BY version DESC
                """,
                (document_id, workspace_id),
            ).fetchall()
        versions = [_version_from_row(row) for row in rows]
        latest = versions[0] if versions else None
        return DocumentDetailRecord(
            id=document["id"],
            name=document["name"],
            chunks=latest.chunk_count if latest else 0,
            version=latest.version if latest else 0,
            status=latest.status if latest else "UPLOADED",
            updated_at=document["updated_at"],
            versions=versions,
        )

    def soft_delete_document(self, workspace_id: str, document_id: str) -> bool:
        with self._pool.connection() as conn, conn.transaction():
            result = conn.execute(
                """
                UPDATE documents
                SET deleted_at = NOW(), updated_at = NOW()
                WHERE id = %s AND workspace_id = %s AND deleted_at IS NULL
                """,
                (document_id, workspace_id),
            )
            if result.rowcount == 0:
                return False
            conn.execute(
                "UPDATE document_versions SET active = FALSE WHERE document_id = %s",
                (document_id,),
            )
            conn.execute(
                """
                UPDATE import_jobs
                SET status = 'CANCELLED',
                    finished_at = COALESCE(finished_at, NOW()),
                    updated_at = NOW()
                WHERE document_id = %s
                  AND status IN ('QUEUED','PROCESSING','RETRY_WAIT')
                """,
                (document_id,),
            )
        return True

    def create_reindex_job(
        self, workspace_id: str, document_id: str
    ) -> tuple[ImportJobRecord, int] | None:
        with self._pool.connection() as conn, conn.transaction():
            document = conn.execute(
                """
                SELECT id, name FROM documents
                WHERE id = %s AND workspace_id = %s AND deleted_at IS NULL
                FOR UPDATE
                """,
                (document_id, workspace_id),
            ).fetchone()
            if not document:
                return None
            latest = conn.execute(
                """
                SELECT * FROM document_versions
                WHERE document_id = %s
                ORDER BY version DESC LIMIT 1
                """,
                (document_id,),
            ).fetchone()
            if not latest:
                return None
            version = latest["version"] + 1
            version_id = uuid.uuid4().hex
            job_id = uuid.uuid4().hex
            generation = self._active_generation_in_conn(conn, workspace_id).generation
            conn.execute(
                """
                INSERT INTO document_versions (
                    id, workspace_id, document_id, version, content_sha256,
                    byte_size, content_type, object_key, chunk_count, status,
                    index_generation, active
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 0, 'UPLOADED', %s, FALSE)
                """,
                (
                    version_id,
                    workspace_id,
                    document_id,
                    version,
                    latest["content_sha256"],
                    latest["byte_size"],
                    latest["content_type"],
                    latest["object_key"],
                    generation,
                ),
            )
            conn.execute(
                """
                INSERT INTO import_jobs (
                    id, workspace_id, document_id, version, status, current_stage, progress
                )
                VALUES (%s, %s, %s, %s, 'QUEUED', 'QUEUED', 0)
                """,
                (job_id, workspace_id, document_id, version),
            )
            outbox_row = conn.execute(
                """
                INSERT INTO outbox_events (topic, payload)
                VALUES ('import.requested', %s)
                RETURNING id
                """,
                (
                    Jsonb(
                        {
                            "jobId": job_id,
                            "workspaceId": workspace_id,
                            "documentId": document_id,
                            "version": version,
                        }
                    ),
                ),
            ).fetchone()
            job_row = conn.execute(
                """
                SELECT j.*, d.name AS document_name
                FROM import_jobs j JOIN documents d ON d.id = j.document_id
                WHERE j.id = %s
                """,
                (job_id,),
            ).fetchone()
        return _job_from_row(job_row, []), int(outbox_row["id"])

    def get_version(self, document_id: str, version: int) -> DocumentVersionRecord | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT * FROM document_versions WHERE document_id = %s AND version = %s",
                (document_id, version),
            ).fetchone()
        return _version_from_row(row) if row else None

    def get_job(self, job_id: str) -> ImportJobRecord | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT j.*, d.name AS document_name
                FROM import_jobs j JOIN documents d ON d.id = j.document_id
                WHERE j.id = %s
                """,
                (job_id,),
            ).fetchone()
            if not row:
                return None
            step_rows = conn.execute(
                """
                SELECT stage, status, attempt, duration_ms, error_code, created_at
                FROM import_job_steps WHERE job_id = %s ORDER BY id
                """,
                (job_id,),
            ).fetchall()
        steps = [
            ImportJobStepRecord(
                stage=step["stage"],
                status=step["status"],
                attempt=step["attempt"],
                duration_ms=step["duration_ms"],
                error_code=step["error_code"],
                created_at=step["created_at"],
            )
            for step in step_rows
        ]
        return _job_from_row(row, steps)

    def list_jobs(self, workspace_id: str, limit: int = 50) -> list[ImportJobRecord]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT j.*, d.name AS document_name
                FROM import_jobs j JOIN documents d ON d.id = j.document_id
                WHERE j.workspace_id = %s
                ORDER BY j.created_at DESC
                LIMIT %s
                """,
                (workspace_id, max(1, min(limit, 200))),
            ).fetchall()
        return [_job_from_row(row, []) for row in rows]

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
        assignments: list[str] = ["updated_at = NOW()"]
        values: list[object] = []
        for column, value in (
            ("status", status),
            ("current_stage", current_stage),
            ("progress", progress),
            ("error_code", error_code),
            ("error_message", error_message),
        ):
            if value is not None:
                assignments.append(f"{column} = %s")
                values.append(value)
        if increment_retry:
            assignments.append("retry_count = retry_count + 1")
        if started:
            assignments.append("started_at = COALESCE(started_at, NOW())")
        if finished:
            assignments.append("finished_at = NOW()")
        values.append(job_id)
        with self._pool.connection() as conn, conn.transaction():
            conn.execute(
                f"UPDATE import_jobs SET {', '.join(assignments)} WHERE id = %s",
                values,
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
        with self._pool.connection() as conn, conn.transaction():
            conn.execute(
                """
                INSERT INTO import_job_steps (
                    job_id, stage, status, attempt, input_summary,
                    output_summary, duration_ms, error_code
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    job_id,
                    stage,
                    status,
                    attempt,
                    Jsonb(input_summary or {}),
                    Jsonb(output_summary or {}),
                    duration_ms,
                    error_code,
                ),
            )

    def get_active_generation(self, workspace_id: str) -> IndexGenerationRecord:
        with self._pool.connection() as conn, conn.transaction():
            return self._active_generation_in_conn(conn, workspace_id)

    def _active_generation_in_conn(self, conn, workspace_id: str) -> IndexGenerationRecord:
        conn.execute(
            """
            INSERT INTO index_generations (
                workspace_id, generation, embedding_model, dimension, status, activated_at
            )
            VALUES (%s, %s, %s, %s, 'ACTIVE', NOW())
            ON CONFLICT (workspace_id, generation) DO NOTHING
            """,
            (
                workspace_id,
                self._default_generation,
                self._embedding_model,
                self._embedding_dimension,
            ),
        )
        row = conn.execute(
            """
            SELECT workspace_id, generation, embedding_model, dimension, status
            FROM index_generations
            WHERE workspace_id = %s AND status = 'ACTIVE'
            ORDER BY activated_at DESC NULLS LAST, generation DESC
            LIMIT 1
            """,
            (workspace_id,),
        ).fetchone()
        if not row:
            raise RepositoryError("工作空间没有可用的索引代次")
        return IndexGenerationRecord(
            workspace_id=row["workspace_id"],
            generation=row["generation"],
            embedding_model=row["embedding_model"],
            dimension=row["dimension"],
            status=row["status"],
        )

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
        with self._pool.connection() as conn, conn.transaction():
            conn.execute(
                """
                UPDATE document_versions
                SET active = FALSE
                WHERE document_id = %s AND active = TRUE AND version <> %s
                """,
                (document_id, version),
            )
            result = conn.execute(
                """
                UPDATE document_versions
                SET active = TRUE, status = 'PUBLISHED', chunk_count = %s,
                    normalized_key = %s, index_generation = %s, published_at = NOW()
                WHERE document_id = %s AND version = %s
                """,
                (chunk_count, normalized_key, generation, document_id, version),
            )
            if result.rowcount == 0:
                raise RepositoryError("待发布的文档版本不存在")
            conn.execute(
                "UPDATE documents SET updated_at = NOW() WHERE id = %s AND workspace_id = %s",
                (document_id, workspace_id),
            )
            conn.execute(
                """
                INSERT INTO outbox_events (topic, payload)
                VALUES ('document.published', %s)
                """,
                (
                    Jsonb(
                        {
                            "workspaceId": workspace_id,
                            "documentId": document_id,
                            "version": version,
                            "generation": generation,
                        }
                    ),
                ),
            )

    def mark_version_failed(self, document_id: str, version: int, status: str) -> None:
        with self._pool.connection() as conn, conn.transaction():
            conn.execute(
                "UPDATE document_versions SET status = %s WHERE document_id = %s AND version = %s",
                (status, document_id, version),
            )

    def get_active_document_versions(
        self, workspace_id: str, pairs: set[tuple[str, int]]
    ) -> set[tuple[str, int]]:
        if not pairs:
            return set()
        values: list[tuple[str, int]] = list(pairs)
        placeholders = ",".join("(%s,%s)" for _ in values)
        params: list[object] = [workspace_id]
        for document_id, version in values:
            params.extend([document_id, version])
        with self._pool.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT dv.document_id, dv.version
                FROM document_versions dv
                JOIN documents d ON d.id = dv.document_id
                WHERE dv.workspace_id = %s
                  AND d.deleted_at IS NULL
                  AND dv.active = TRUE
                  AND (dv.document_id, dv.version) IN ({placeholders})
                """,
                params,
            ).fetchall()
        return {(row["document_id"], row["version"]) for row in rows}

    def list_pending_outbox(self, limit: int = 20) -> list[OutboxEventRecord]:
        with self._pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, topic, payload, status
                FROM outbox_events
                WHERE status = 'PENDING'
                ORDER BY id
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [
            OutboxEventRecord(
                id=row["id"], topic=row["topic"], payload=row["payload"], status=row["status"]
            )
            for row in rows
        ]

    def mark_outbox_processed(self, event_id: int) -> None:
        with self._pool.connection() as conn, conn.transaction():
            conn.execute(
                "UPDATE outbox_events SET status = 'PROCESSED', processed_at = NOW() WHERE id = %s",
                (event_id,),
            )

    def get_idempotency(self, scope: str, key: str) -> dict | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT response FROM idempotency_keys WHERE scope = %s AND key = %s",
                (scope, key),
            ).fetchone()
        return row["response"] if row else None

    def save_idempotency(self, scope: str, key: str, response: dict) -> None:
        with self._pool.connection() as conn, conn.transaction():
            conn.execute(
                """
                INSERT INTO idempotency_keys (scope, key, response)
                VALUES (%s, %s, %s)
                ON CONFLICT (scope, key) DO UPDATE SET response = EXCLUDED.response
                """,
                (scope, key, Jsonb(response)),
            )

    def health_check(self) -> bool:
        try:
            with self._pool.connection() as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except Exception:  # noqa: BLE001 - 健康检查仅返回状态
            return False

    def open(self, *, wait: bool = True, timeout: float = 30.0) -> None:
        self._pool.open(wait=wait, timeout=timeout)

    def close(self) -> None:
        self._pool.close()


def _upload_from_row(row: dict) -> UploadSessionRecord:
    return UploadSessionRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        name=row["name"],
        content_type=row["content_type"],
        expected_size=row["expected_size"],
        received_bytes=row["received_bytes"],
        sha256=row["sha256"],
        temp_object_key=row["temp_object_key"],
        status=row["status"],
        document_id=row["document_id"],
        version=row["version"],
        created_at=row["created_at"],
        expires_at=row["expires_at"],
    )


def _version_from_row(row: dict) -> DocumentVersionRecord:
    return DocumentVersionRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        document_id=row["document_id"],
        version=row["version"],
        content_sha256=row["content_sha256"],
        byte_size=row["byte_size"],
        content_type=row["content_type"],
        object_key=row["object_key"],
        normalized_key=row["normalized_key"],
        chunk_count=row["chunk_count"],
        status=row["status"],
        index_generation=row["index_generation"],
        active=row["active"],
        created_at=row["created_at"],
        published_at=row["published_at"],
    )


def _job_from_row(row: dict, steps: list[ImportJobStepRecord]) -> ImportJobRecord:
    return ImportJobRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        document_id=row["document_id"],
        document_name=row.get("document_name"),
        version=row["version"],
        status=row["status"],
        current_stage=row["current_stage"],
        progress=row["progress"],
        error_code=row["error_code"],
        error_message=row["error_message"],
        retry_count=row["retry_count"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        steps=steps,
    )
