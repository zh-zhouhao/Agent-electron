"""同一工作区共享文档和有限期检索结果，缓存不包含用户原问题。"""

import hashlib
import threading
import time
from collections import OrderedDict
from pathlib import Path

from knowledge_core.documents import MarkdownDocument
from knowledge_core.sqlite_store import LocalDocuments

_CAPACITY = 128
_TTL_SECONDS = 60


class Workspace:
    """单 worker 内的持久化与缓存边界，所有操作在 FastAPI 工作线程中执行。"""

    def __init__(self, data_dir: Path):
        # 1. 直接使用本地适配器，进程即使存在客户端地址变量也不会递归调用 HTTP。
        self.documents = LocalDocuments(data_dir)
        self._cache: OrderedDict[tuple[bytes, int], tuple[float, list[dict]]] = OrderedDict()
        # 2. 一个临界区覆盖查询、回填和写入后的失效，防止旧查询晚于变更回填。
        self._lock = threading.Lock()

    def list_documents(self) -> list[dict]:
        with self._lock:
            return self.documents.list_documents()

    def import_document(self, doc: MarkdownDocument) -> list[dict]:
        with self._lock:
            documents = self.documents.import_document(doc)
            self._cache.clear()
            return documents

    def delete_document(self, doc_id: str) -> list[dict]:
        with self._lock:
            documents = self.documents.delete_document(doc_id)
            self._cache.clear()
            return documents

    def search(self, query: str, limit: int) -> list[dict]:
        # 1. 同一工作区内相同关键词和返回上限可复用结果，缓存键仅保留摘要。
        key = (hashlib.sha256(query.casefold().strip().encode("utf-8")).digest(), limit)
        with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > time.monotonic():
                self._cache.move_to_end(key)
                return cached[1]

            # 2. 到期后重新查询，命中时不续期。容量不足时先淘汰最久未使用的结果。
            matches = self.documents.search(query, limit)
            self._cache[key] = (time.monotonic() + _TTL_SECONDS, matches)
            self._cache.move_to_end(key)
            if len(self._cache) > _CAPACITY:
                self._cache.popitem(last=False)
            return matches
