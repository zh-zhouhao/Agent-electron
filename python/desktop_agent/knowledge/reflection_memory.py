"""兼容 Electron 旧版的 knowledge.json，只保存反思事实，与文档向量库分开。"""

import json
import logging
import threading
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from knowledge_core.documents import tokenize

_LOCK = threading.Lock()
_MAX_ENTRIES = 200
_LOG = logging.getLogger(__name__)


class ReflectionMemory:
    def __init__(self, data_dir: Path):
        self.path = data_dir / "knowledge.json"

    def _read(self) -> list[dict] | None:
        """文件不存在时视为空。文件损坏时保留现场，避免下一次反思覆盖原数据。"""
        try:
            entries = json.loads(self.path.read_text(encoding="utf-8-sig"))["entries"]
            if isinstance(entries, list) and all(
                isinstance(row, dict)
                and isinstance(row.get("learning"), str)
                and isinstance(row.get("updatedAt"), (int, float))
                for row in entries
            ):
                return entries
        except FileNotFoundError:
            return []
        except (KeyError, TypeError, ValueError):
            pass
        _LOG.warning("本地反思记忆格式异常，已跳过读写，请检查 knowledge.json。")
        return None

    def recall(self, query: str, limit: int) -> list[str]:
        # 1. 延续旧版召回策略，按命中词的数量排序，同分优先新事实。
        with _LOCK:
            entries = self._read() or []
        terms = set(tokenize(query))
        hits = []
        for entry in entries:
            text = entry["learning"].casefold()
            score = sum(term in text for term in terms)
            if score or not terms:
                hits.append((score, entry["updatedAt"], entry["learning"]))

        # 2. 查询没有可用词元时，按更新时间返回最近的事实。
        hits.sort(key=lambda item: item[:2], reverse=True)
        return [item[2] for item in hits[:limit]]

    def remember(self, facts: list[str]) -> None:
        # 1. 先清理空白，再在锁内执行整次读改写，防止多个会话覆盖彼此。
        clean = [text.strip() for text in facts if text.strip()]
        if not clean:
            return
        with _LOCK:
            entries = self._read()
            if entries is None:
                return
            by_text = {entry["learning"]: entry for entry in entries}
            now = time.time_ns() // 1_000_000
            for text in clean:
                if text not in by_text:
                    by_text[text] = {"id": str(uuid4()), "learning": text, "createdAt": now}
                by_text[text]["updatedAt"] = now

            # 2. 保留最近的 200 条，同一毫秒新增的条目按插入顺序淘汰旧项。
            recent = sorted(by_text.values(), key=lambda row: row["updatedAt"])[-_MAX_ENTRIES:]
            self._save(recent)

    def _save(self, entries: list[dict]) -> None:
        """临时文件写完并关闭后再替换，兼容 Windows 文件占用规则。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=self.path.parent, delete_on_close=False
        ) as temp:
            json.dump({"entries": entries}, temp, ensure_ascii=False, indent=2)
            temp.close()
            Path(temp.name).replace(self.path)
