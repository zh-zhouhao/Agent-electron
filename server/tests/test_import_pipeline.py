"""上传、导入 Worker、向量库、检索与 RRF/Rerank 的集成测试。"""

from __future__ import annotations

import hashlib

import pytest

from apps.platform_api.application.jobs import JobService
from apps.platform_api.application.search import SearchService
from apps.platform_api.application.uploads import UploadService
from apps.platform_api.config import PlatformSettings
from apps.platform_worker.config import WorkerSettings
from apps.platform_worker.pipeline import ImportPipeline, RetryableImportError
from packages.contracts.models import SearchRequest

from .fakes import (
    FakeInferenceClient,
    FakeLlm,
    InMemoryObjectStorage,
    InMemoryPlatformRepository,
    InMemoryVectorStore,
    RecordingJobQueue,
)


def setup_services():
    repository = InMemoryPlatformRepository()
    repository.ensure_workspace("default", "默认知识空间")
    storage = InMemoryObjectStorage()
    vector_store = InMemoryVectorStore()
    inference = FakeInferenceClient(16)
    queue = RecordingJobQueue()
    settings = PlatformSettings(
        service_token="test-token",
        embedding_dimension=16,
        max_upload_bytes=1024 * 1024,
    )
    upload_service = UploadService(repository, storage, queue, settings)
    worker_settings = WorkerSettings(
        embedding_dimension=16,
        max_chunk_chars=300,
        min_chunk_chars=80,
        embed_batch_size=4,
        inference_timeout_seconds=10,
    )
    pipeline = ImportPipeline(repository, storage, vector_store, inference, worker_settings)
    search_service = SearchService(repository, vector_store, inference, FakeLlm())
    return (
        repository,
        storage,
        vector_store,
        inference,
        queue,
        upload_service,
        pipeline,
        search_service,
    )


def upload_text(upload_service: UploadService, name: str, data: bytes) -> str:
    from packages.contracts.models import UploadCreateRequest

    session = upload_service.create_session(
        "default",
        UploadCreateRequest(
            name=name,
            content_type="text/markdown",
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        ),
    )
    upload_service.put_content(session.upload_id, data)
    completed = upload_service.complete(session.upload_id)
    return completed.job_id


def test_markdown_upload_import_and_fixed_rag_search():
    (
        repository,
        _storage,
        vector_store,
        _inference,
        queue,
        uploads,
        pipeline,
        search,
    ) = setup_services()
    markdown = ("# RS-12 使用手册\n\n## 直流电压测量\n\n将旋转开关置于 DCV 档位。\n").encode()
    job_id = upload_text(uploads, "manual.md", markdown)
    assert queue.enqueued == [job_id]

    pipeline.run(job_id, attempt=1)
    job = repository.get_job(job_id)
    assert job and job.status == "SUCCEEDED"
    assert len(job.steps) == 8
    assert all(step.status == "SUCCEEDED" for step in job.steps)
    assert len(vector_store.records) >= 1
    assert all(record["is_active"] for record in vector_store.records.values())

    response = search.search(
        "default",
        SearchRequest(query="直流电压测量", limit=5),
        trace_id="trace-test",
    )
    assert response.matches
    match = response.matches[0]
    assert match.document_name == "manual.md"
    assert match.title_path
    assert match.rrf_score > 0
    assert match.rerank_score is not None
    assert "dense" in response.diagnostics.routes
    assert "rerank" in response.diagnostics.routes
    assert response.diagnostics.index_generation == "v1"

    hyde_response = search.search(
        "default",
        SearchRequest(
            query="直流电压测量",
            retrieval={"mode": "multi_route", "enableHyde": True},
        ),
        trace_id="trace-hyde",
    )
    assert "hyde" in hyde_response.diagnostics.routes


def test_markdown_retry_after_inference_outage_then_recover():
    (
        repository,
        _storage,
        _vector_store,
        inference,
        _queue,
        uploads,
        pipeline,
        _search,
    ) = setup_services()
    job_id = upload_text(uploads, "retry.md", "差旅报销标准为每天三百元。".encode())
    inference.fail_embed = True
    with pytest.raises(RetryableImportError):
        pipeline.run(job_id, attempt=1)
    failed = repository.get_job(job_id)
    assert failed and failed.status == "RETRY_WAIT"
    assert failed.retry_count == 1
    assert any(step.status == "FAILED" for step in failed.steps)

    inference.fail_embed = False
    pipeline.run(job_id, attempt=2)
    recovered = repository.get_job(job_id)
    assert recovered and recovered.status == "SUCCEEDED"


def test_cancelled_job_is_not_imported():
    repository, _storage, vector_store, _inference, queue, uploads, pipeline, _search = (
        setup_services()
    )
    job_id = upload_text(uploads, "cancel.md", "不会执行导入的内容。".encode())
    JobService(repository, queue).cancel_job("default", job_id)
    pipeline.run(job_id, attempt=1)
    assert not vector_store.records
    job = repository.get_job(job_id)
    assert job and job.status == "CANCELLED"


def test_pdf_upload_is_parsed_with_page_citations():
    (
        _repository,
        _storage,
        _vector_store,
        _inference,
        _queue,
        uploads,
        pipeline,
        search,
    ) = setup_services()
    pdf = make_pdf("Hello PDF Voltage Guide")
    from packages.contracts.models import UploadCreateRequest

    session = uploads.create_session(
        "default",
        UploadCreateRequest(
            name="guide.pdf",
            content_type="application/pdf",
            size_bytes=len(pdf),
            sha256=hashlib.sha256(pdf).hexdigest(),
        ),
    )
    uploads.put_content(session.upload_id, pdf)
    job_id = uploads.complete(session.upload_id).job_id
    pipeline.run(job_id, attempt=1)
    response = search.search(
        "default", SearchRequest(query="Hello PDF Voltage", limit=5), trace_id="pdf-trace"
    )
    assert response.matches
    assert response.matches[0].document_name == "guide.pdf"
    assert response.matches[0].page_start == 1


def make_pdf(text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 18 Tf 72 720 Td ({escaped}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        (f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"),
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    )
    output.extend(trailer.encode())
    return bytes(output)
