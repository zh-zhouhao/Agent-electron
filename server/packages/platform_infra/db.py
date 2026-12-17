"""PostgreSQL 连接池工厂。"""

from __future__ import annotations

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


def create_pool(dsn: str, *, min_size: int = 1, max_size: int = 10) -> ConnectionPool:
    """创建延迟打开的连接池，第一次查询时才建立实际连接。"""
    return ConnectionPool(
        conninfo=dsn,
        min_size=min_size,
        max_size=max_size,
        open=False,
        kwargs={"autocommit": False, "row_factory": dict_row},
    )
