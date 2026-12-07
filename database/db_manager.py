"""SQLite connection handling and schema creation.

A new connection is opened per unit of work, which keeps things thread-safe under
FastAPI's threadpool without sharing a connection across threads.
"""
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from backend.core.config import get_settings
from database.models import MIGRATIONS, SCHEMA_SQL


def _resolve_path(db_path: Path | str | None) -> Path:
    return Path(db_path) if db_path else get_settings().sqlite_path


@contextmanager
def get_connection(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a connection that commits on success and rolls back on error."""
    path = _resolve_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> None:
    """Create all tables and indexes if they do not exist, and add any newer columns to
    tables created by an older version. Safe to call repeatedly."""
    with get_connection(db_path) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA_SQL)
        for table, columns in MIGRATIONS.items():
            existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            for column, definition in columns.items():
                if column not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def reset_db(db_path: Path | str | None = None) -> None:
    """Drop the document, audit and feedback tables and recreate them. User accounts are
    kept. Intended for tests and re-seeding only."""
    with get_connection(db_path) as conn:
        conn.executescript(
            "DROP TABLE IF EXISTS feedback;"
            "DROP TABLE IF EXISTS audit_logs;"
            "DROP TABLE IF EXISTS documents;"
        )
    init_db(db_path)
