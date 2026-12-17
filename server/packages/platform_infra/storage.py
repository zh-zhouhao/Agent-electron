"""MinIO 对象存储适配器。"""

from __future__ import annotations

import io
from typing import Protocol

from minio import Minio
from minio.commonconfig import CopySource
from minio.error import MinioException

RAW_BUCKET = "kb-raw"
NORMALIZED_BUCKET = "kb-normalized"
ASSETS_BUCKET = "kb-assets"
EXPORT_BUCKET = "doc-exports"
MILVUS_INTERNAL_BUCKET = "milvus-internal"


class StorageError(RuntimeError):
    """对象存储不可用或读写失败。"""


class ObjectStorage(Protocol):
    def ensure_buckets(self) -> None: ...

    def put_bytes(self, bucket: str, object_key: str, data: bytes, content_type: str) -> None: ...

    def get_bytes(self, bucket: str, object_key: str) -> bytes: ...

    def copy_object(
        self, source_bucket: str, source_key: str, target_bucket: str, target_key: str
    ) -> None: ...

    def remove_object(self, bucket: str, object_key: str) -> None: ...


class MinioObjectStorage:
    """按业务桶隔离原始文件、解析结果、资源和导出物。"""

    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        *,
        secure: bool = False,
        client: Minio | None = None,
    ) -> None:
        self._client = client or Minio(
            endpoint=endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        )

    def ensure_buckets(self) -> None:
        for bucket in (
            RAW_BUCKET,
            NORMALIZED_BUCKET,
            ASSETS_BUCKET,
            EXPORT_BUCKET,
        ):
            try:
                if not self._client.bucket_exists(bucket):
                    self._client.make_bucket(bucket)
            except MinioException as error:
                raise StorageError(f"无法初始化对象存储桶 {bucket}") from error

    def put_bytes(self, bucket: str, object_key: str, data: bytes, content_type: str) -> None:
        try:
            self._client.put_object(
                bucket,
                object_key,
                io.BytesIO(data),
                length=len(data),
                content_type=content_type,
            )
        except MinioException as error:
            raise StorageError(f"写入对象存储失败：{bucket}") from error

    def get_bytes(self, bucket: str, object_key: str) -> bytes:
        try:
            response = self._client.get_object(bucket, object_key)
            try:
                return response.read()
            finally:
                response.close()
                response.release_conn()
        except MinioException as error:
            raise StorageError(f"读取对象存储失败：{bucket}") from error

    def copy_object(
        self, source_bucket: str, source_key: str, target_bucket: str, target_key: str
    ) -> None:
        try:
            self._client.copy_object(
                target_bucket,
                target_key,
                CopySource(source_bucket, source_key),
            )
        except MinioException as error:
            raise StorageError("复制对象存储文件失败") from error

    def remove_object(self, bucket: str, object_key: str) -> None:
        try:
            self._client.remove_object(bucket, object_key)
        except MinioException as error:
            raise StorageError(f"删除对象存储文件失败：{bucket}") from error
