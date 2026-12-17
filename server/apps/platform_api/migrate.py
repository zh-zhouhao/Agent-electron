"""执行 server/migrations 下的声明式迁移并记录版本。"""

from __future__ import annotations

from pathlib import Path

import psycopg

from .config import PlatformSettings


def run_migrations(database_url: str) -> list[str]:
    migrations_dir = Path(__file__).resolve().parents[2] / "migrations"
    applied: list[str] = []
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        known = {row[0] for row in conn.execute("SELECT version FROM schema_migrations").fetchall()}
        for path in sorted(migrations_dir.glob("*.sql")):
            if path.name in known:
                continue
            sql = path.read_text(encoding="utf-8")
            conn.execute(sql)
            conn.execute(
                "INSERT INTO schema_migrations (version) VALUES (%s)",
                (path.name,),
            )
            applied.append(path.name)
    return applied


def main() -> None:
    settings = PlatformSettings()
    applied = run_migrations(settings.database_url)
    print(f"migrations applied: {', '.join(applied) if applied else 'none'}")


if __name__ == "__main__":
    main()
