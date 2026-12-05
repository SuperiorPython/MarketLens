"""Apply SQL migrations in filename order, each exactly once.

Run with:  python -m marketlens.db.migrate

Files in migrations/ are never edited after they have been applied; schema changes
go in a new, higher-numbered file.
"""
from __future__ import annotations

import sys
from pathlib import Path

import psycopg

from marketlens.config import get_settings

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def migrate(conn: psycopg.Connection) -> list[str]:
    """Apply pending migrations and return their names. `conn` must be autocommit."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " name TEXT PRIMARY KEY,"
        " applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
    )
    done = {row[0] for row in conn.execute("SELECT name FROM schema_migrations")}
    applied = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in done:
            continue
        with conn.transaction():  # a failing file leaves nothing half-applied
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
        applied.append(path.name)
    return applied


def main() -> int:
    try:
        with psycopg.connect(
            get_settings().database_url, autocommit=True, connect_timeout=5
        ) as conn:
            applied = migrate(conn)
    except psycopg.OperationalError as exc:
        print(f"Cannot connect to PostgreSQL: {exc}", file=sys.stderr)
        print("Is the database running?  docker compose up -d", file=sys.stderr)
        return 1
    print("Applied: " + ", ".join(applied) if applied else "Schema is already up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
