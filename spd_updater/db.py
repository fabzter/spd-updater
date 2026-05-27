"""Database layer — SQLite persistence for installs, backups, and sync config."""

import sqlite3
import os
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone

import platformdirs


def _data_dir() -> Path:
    """Platform-appropriate data directory for spd-updater."""
    path = Path(platformdirs.user_data_dir("spd-updater", "spd-updater"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _db_path() -> Path:
    return _data_dir() / "spd_updater.db"


_SCHEMA = """
CREATE TABLE IF NOT EXISTS installs (
    id INTEGER PRIMARY KEY,
    version_tag TEXT NOT NULL,
    version_code INTEGER NOT NULL,
    install_path TEXT NOT NULL,
    installed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN DEFAULT 1
);

CREATE TABLE IF NOT EXISTS save_backups (
    id INTEGER PRIMARY KEY,
    version_tag TEXT NOT NULL,
    backup_path TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sync_config (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    credentials_json TEXT,
    refresh_token TEXT,
    remote_folder_id TEXT,
    last_sync_at TIMESTAMP
);
"""


def get_db() -> sqlite3.Connection:
    """Get a database connection, ensuring schema exists."""
    db_path = _db_path()
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(_SCHEMA)
    return conn


@contextmanager
def db_cursor():
    """Context manager yielding a cursor; commits on success, rolls back on error."""
    conn = get_db()
    cur = conn.cursor()
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ─── Install operations ────────────────────────────────────────────

def record_install(version_tag: str, version_code: int, install_path: str) -> int:
    """Deactivate any existing installs and record a new one. Returns the new id."""
    with db_cursor() as cur:
        cur.execute("UPDATE installs SET is_active = 0")
        cur.execute(
            "INSERT INTO installs (version_tag, version_code, install_path, is_active) "
            "VALUES (?, ?, ?, 1)",
            (version_tag, version_code, install_path),
        )
        return cur.lastrowid


def get_active_install():
    """Return the active install row, or None."""
    with db_cursor() as cur:
        cur.execute("SELECT * FROM installs WHERE is_active = 1 ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()
        return dict(row) if row else None


def get_all_installs() -> list[dict]:
    """Return all install records, most recent first."""
    with db_cursor() as cur:
        cur.execute("SELECT * FROM installs ORDER BY id DESC")
        return [dict(row) for row in cur.fetchall()]


def deactivate_install(install_path: str) -> None:
    """Mark an install as inactive by path."""
    with db_cursor() as cur:
        cur.execute("UPDATE installs SET is_active = 0 WHERE install_path = ?", (install_path,))


# ─── Save backup operations ────────────────────────────────────────

def record_backup(version_tag: str, backup_path: str) -> int:
    """Record a save backup. Returns the new id."""
    with db_cursor() as cur:
        cur.execute(
            "INSERT INTO save_backups (version_tag, backup_path) VALUES (?, ?)",
            (version_tag, backup_path),
        )
        return cur.lastrowid


def get_backups() -> list[dict]:
    """Return all save backups, most recent first."""
    with db_cursor() as cur:
        cur.execute("SELECT * FROM save_backups ORDER BY id DESC")
        return [dict(row) for row in cur.fetchall()]


def get_backup_by_tag(version_tag: str) -> dict | None:
    """Return the most recent backup for a given version tag."""
    with db_cursor() as cur:
        cur.execute(
            "SELECT * FROM save_backups WHERE version_tag = ? ORDER BY id DESC LIMIT 1",
            (version_tag,),
        )
        row = cur.fetchone()
        return dict(row) if row else None


# ─── Sync config operations ────────────────────────────────────────

def get_sync_config() -> dict | None:
    """Return the sync configuration row, or None."""
    with db_cursor() as cur:
        cur.execute("SELECT * FROM sync_config ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()
        return dict(row) if row else None


def set_sync_config(
    provider: str,
    credentials_json: str | None = None,
    refresh_token: str | None = None,
    remote_folder_id: str | None = None,
) -> None:
    """Upsert sync configuration. Only one row per provider."""
    existing = get_sync_config()
    with db_cursor() as cur:
        if existing and existing["provider"] == provider:
            cur.execute("DELETE FROM sync_config")
        else:
            cur.execute("DELETE FROM sync_config")

        cur.execute(
            "INSERT INTO sync_config (provider, credentials_json, refresh_token, remote_folder_id) "
            "VALUES (?, ?, ?, ?)",
            (provider, credentials_json, refresh_token, remote_folder_id),
        )


def update_sync_timestamp() -> None:
    """Update last_sync_at to now."""
    with db_cursor() as cur:
        cur.execute(
            "UPDATE sync_config SET last_sync_at = ?",
            (datetime.now(timezone.utc).isoformat(),),
        )


def clear_sync_config() -> None:
    """Remove all sync configuration."""
    with db_cursor() as cur:
        cur.execute("DELETE FROM sync_config")
