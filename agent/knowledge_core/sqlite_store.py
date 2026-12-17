"""SQLite 本地文档库。每次操作独占连接，在线程池运行，避免阻塞模型流。"""

import hashlib
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

import sqlite_vec

from .documents import DIMENSIONS, MarkdownDocument, split_markdown, tokenize, vectorize

# vec0 的 chunk_size 表示每组向量的行数，和 Markdown 切片长度无关。
# 128 行 float[1024] 约 512 KiB，适合 SQLite 默认页缓存下的批量插入和替换。
_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, digest TEXT NOT NULL,
    chunks INTEGER NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    content TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS by_document ON chunks(document_id);
CREATE VIRTUAL TABLE IF NOT EXISTS vectors USING vec0(
    embedding float[{DIMENSIONS}] distance_metric=cosine, chunk_size=128
);
"""

# 常用问句本身缺少区分度，不允许仅因“什么”或“the”命中无关资料。
_QUESTION_WORDS = frozenset(
    tokenize(
        "请问 什么是 是什么 如何 怎么 哪些 多少 这个 一下 可以 是否 里的 中的 的是 "
        "what where when how which why the are is of in to and for do does can you please"
    )
)


class LocalDocuments:
    def __init__(self, data_dir: Path):
        self.path = data_dir / "knowledge.sqlite3"

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """只在加载随应用发布的 vec0 库时允许本机扩展，然后立即关闭权限。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            try:
                db.enable_load_extension(True)
                sqlite_vec.load(db)
                db.enable_load_extension(False)
            except (AttributeError, sqlite3.Error):
                raise ValueError(
                    "本地向量扩展无法加载，请检查 Python 和 sqlite-vec 安装。"
                ) from None

            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(_SCHEMA)
            # 正常返回提交整个操作，任何一步失败都回滚，保留上传前的文档和索引。
            with db:
                yield db

    @staticmethod
    def _list(db: sqlite3.Connection) -> list[dict]:
        rows = db.execute(
            "SELECT id, name, chunks, updated_at AS updatedAt "
            "FROM documents ORDER BY updated_at DESC, name"
        )
        return [dict(row) for row in rows]

    def list_documents(self) -> list[dict]:
        with self._connect() as db:
            return self._list(db)

    @staticmethod
    def _remove(db: sqlite3.Connection, doc_id: str) -> None:
        """向量表通过 rowid 关联片段，需显式清理。普通片段由外键级联删除。"""
        db.execute(
            "DELETE FROM vectors WHERE rowid IN (SELECT id FROM chunks WHERE document_id=?)",
            (doc_id,),
        )
        db.execute("DELETE FROM documents WHERE id=?", (doc_id,))

    def delete_document(self, doc_id: str) -> list[dict]:
        with self._connect() as db:
            self._remove(db, doc_id)
            return self._list(db)

    def import_document(self, doc: MarkdownDocument) -> list[dict]:
        digest = hashlib.sha256(doc.text.encode("utf-8")).hexdigest()
        with self._connect() as db:
            # 1. 在同一写事务内查重和替换，两个并发上传不会产生重复片段。
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT digest FROM documents WHERE id=?", (doc.id,)).fetchone()
            if current and current["digest"] == digest:
                return self._list(db)
            if current:
                self._remove(db, doc.id)

            # 2. 保存原文片段，文档名参与检索，向量 rowid 对应片段主键。
            chunks = list(split_markdown(doc.text))
            db.execute(
                "INSERT INTO documents(id,name,digest,chunks,updated_at) VALUES (?,?,?,?,?)",
                (doc.id, doc.name, digest, len(chunks), datetime.now(UTC).isoformat()),
            )
            for content in chunks:
                cursor = db.execute(
                    "INSERT INTO chunks(document_id,content) VALUES (?,?)", (doc.id, content)
                )
                embedding = vectorize(tokenize(_index_text(doc.name, content)))
                db.execute(
                    "INSERT INTO vectors(rowid,embedding) VALUES (?,?)",
                    (cursor.lastrowid, embedding),
                )
            return self._list(db)

    def search(self, query: str, limit: int) -> list[dict[str, str]]:
        # 1. 问题和文档使用同样的词元与向量维度，保留重复词以计算词频。
        terms = [term for term in tokenize(query) if term not in _QUESTION_WORDS]
        if not terms:
            return []
        wanted = set(terms)
        with self._connect() as db:
            # 2. 取多于所需数量的近邻，给哈希碰撞过滤留出空间。
            rows = db.execute(
                """
                SELECT d.name, c.content
                FROM vectors v JOIN chunks c ON c.id = v.rowid
                JOIN documents d ON d.id = c.document_id
                WHERE v.embedding MATCH ? AND k = ?
                ORDER BY v.distance
                """,
                (vectorize(iter(terms)), limit * 8),
            )
            # 3. 候选片段至少要有一个真实命中的词，禁止只靠哈希碰撞引用其他文档。
            matches = []
            seen = set()
            for name, content in rows:
                if (name, content) in seen or wanted.isdisjoint(
                    tokenize(_index_text(name, content))
                ):
                    continue
                seen.add((name, content))
                matches.append({"source": name, "text": content})
                if len(matches) == limit:
                    break
            return matches


def _index_text(name: str, content: str) -> str:
    """去掉文件扩展名，避免用户询问某一份 .md 时召回所有同扩展名文档。"""
    return f"{name.rsplit('.', 1)[0]}\n{content}"
