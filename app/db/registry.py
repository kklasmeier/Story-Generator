"""Plaintext app registry (no story content)."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app import config


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class StoryRecord:
    story_id: str
    created_at: str
    updated_at: str
    active: bool
    inactivated_at: Optional[str]
    db_path: str
    crypto_version: int
    passwordless: bool = False
    # Plaintext list title for passwordless stories only (safe: no-secret unlock).
    list_label: Optional[str] = None


class Registry:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or config.REGISTRY_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS stories (
                    story_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    inactivated_at TEXT,
                    list_label_enc BLOB,
                    db_path TEXT NOT NULL,
                    crypto_version INTEGER NOT NULL
                )
                """
            )
            cols = {r[1] for r in conn.execute("PRAGMA table_info(stories)").fetchall()}
            if "passwordless" not in cols:
                conn.execute(
                    "ALTER TABLE stories ADD COLUMN passwordless INTEGER NOT NULL DEFAULT 0"
                )
            if "list_label" not in cols:
                conn.execute("ALTER TABLE stories ADD COLUMN list_label TEXT")
            conn.commit()

    def create_story(
        self, *, crypto_version: int, passwordless: bool = False
    ) -> StoryRecord:
        story_id = str(uuid.uuid4())
        now = _utcnow()
        rel = f"stories/{story_id}.sqlite"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO stories (
                    story_id, created_at, updated_at, active,
                    inactivated_at, list_label_enc, db_path, crypto_version,
                    passwordless
                ) VALUES (?, ?, ?, 1, NULL, NULL, ?, ?, ?)
                """,
                (story_id, now, now, rel, crypto_version, 1 if passwordless else 0),
            )
            conn.commit()
        return StoryRecord(
            story_id=story_id,
            created_at=now,
            updated_at=now,
            active=True,
            inactivated_at=None,
            db_path=rel,
            crypto_version=crypto_version,
            passwordless=bool(passwordless),
            list_label=None,
        )

    def set_list_label(self, story_id: str, label: Optional[str]) -> None:
        text = (label or "").strip() or None
        with self._connect() as conn:
            conn.execute(
                "UPDATE stories SET list_label = ?, updated_at = ? WHERE story_id = ?",
                (text, _utcnow(), story_id),
            )
            conn.commit()

    def get(self, story_id: str) -> Optional[StoryRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM stories WHERE story_id = ?", (story_id,)
            ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def list_stories(self, *, include_inactive: bool = False) -> list[StoryRecord]:
        sql = "SELECT * FROM stories"
        if not include_inactive:
            sql += " WHERE active = 1"
        sql += " ORDER BY updated_at DESC"
        with self._connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [self._row(r) for r in rows]

    def soft_delete(self, story_id: str) -> bool:
        now = _utcnow()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE stories
                SET active = 0, inactivated_at = ?, updated_at = ?
                WHERE story_id = ? AND active = 1
                """,
                (now, now, story_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def reactivate(self, story_id: str) -> bool:
        now = _utcnow()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE stories
                SET active = 1, inactivated_at = NULL, updated_at = ?
                WHERE story_id = ? AND active = 0
                """,
                (now, story_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def touch(self, story_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE stories SET updated_at = ? WHERE story_id = ?",
                (_utcnow(), story_id),
            )
            conn.commit()

    def absolute_db_path(self, record: StoryRecord) -> Path:
        return (config.STORY_DATA_DIR / record.db_path).resolve()

    @staticmethod
    def _row(row: sqlite3.Row) -> StoryRecord:
        keys = row.keys()
        return StoryRecord(
            story_id=row["story_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            active=bool(row["active"]),
            inactivated_at=row["inactivated_at"],
            db_path=row["db_path"],
            crypto_version=row["crypto_version"],
            passwordless=bool(row["passwordless"]) if "passwordless" in keys else False,
            list_label=(row["list_label"] if "list_label" in keys else None) or None,
        )
