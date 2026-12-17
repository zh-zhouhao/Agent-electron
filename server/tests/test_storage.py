"""MinIO 适配器测试，固定新版 SDK 的 CopySource 调用契约。"""

from minio.commonconfig import CopySource

from packages.platform_infra.storage import MinioObjectStorage


class FakeMinioClient:
    def __init__(self) -> None:
        self.copy_args = None

    def copy_object(self, bucket_name, object_name, source) -> None:
        self.copy_args = (bucket_name, object_name, source)


def test_copy_object_wraps_source_for_newer_minio_sdk():
    client = FakeMinioClient()
    storage = MinioObjectStorage("localhost:9000", "access", "secret", client=client)
    storage.copy_object("kb-raw", "uploads/u1", "kb-raw", "raw/default/u1/manual.md")

    bucket, key, source = client.copy_args
    assert bucket == "kb-raw"
    assert key == "raw/default/u1/manual.md"
    assert isinstance(source, CopySource)
    assert source.bucket_name == "kb-raw"
    assert source.object_name == "uploads/u1"
