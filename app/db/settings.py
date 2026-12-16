"""App-level settings (plaintext connection prefs — no story secrets)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app import config


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class AppSettings:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or config.REGISTRY_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings_local (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    ollama_base_url TEXT,
                    ollama_model TEXT,
                    tts_base_url TEXT,
                    ollama_think INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT
                )
                """
            )
            cols = {
                r[1]
                for r in conn.execute("PRAGMA table_info(settings_local)").fetchall()
            }
            if "ollama_think" not in cols:
                conn.execute(
                    "ALTER TABLE settings_local ADD COLUMN ollama_think INTEGER NOT NULL DEFAULT 0"
                )
            row = conn.execute(
                "SELECT id FROM settings_local WHERE id = 1"
            ).fetchone()
            if row is None:
                conn.execute(
                    """
                    INSERT INTO settings_local(
                        id, ollama_base_url, ollama_model, tts_base_url,
                        ollama_think, updated_at
                    ) VALUES (1, ?, ?, ?, ?, ?)
                    """,
                    (
                        config.OLLAMA_BASE_URL,
                        config.OLLAMA_MODEL,
                        config.TTS_BASE_URL,
                        1 if config.OLLAMA_THINK else 0,
                        _utcnow(),
                    ),
                )
            conn.commit()

    def get(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM settings_local WHERE id = 1"
            ).fetchone()
        think = row["ollama_think"] if "ollama_think" in row.keys() else 0
        return {
            "ollama_base_url": row["ollama_base_url"] or config.OLLAMA_BASE_URL,
            "ollama_model": row["ollama_model"] or config.OLLAMA_MODEL,
            "tts_base_url": row["tts_base_url"] or config.TTS_BASE_URL,
            "ollama_think": bool(think),
            "idle_lock_minutes": config.IDLE_LOCK_MINUTES,
            "updated_at": row["updated_at"],
        }

    def save(
        self,
        *,
        ollama_base_url: str | None = None,
        ollama_model: str | None = None,
        tts_base_url: str | None = None,
        ollama_think: bool | None = None,
    ) -> dict[str, Any]:
        cur = self.get()
        url = ollama_base_url if ollama_base_url is not None else cur["ollama_base_url"]
        model = ollama_model if ollama_model is not None else cur["ollama_model"]
        tts = tts_base_url if tts_base_url is not None else cur["tts_base_url"]
        think = (
            bool(ollama_think) if ollama_think is not None else bool(cur["ollama_think"])
        )
        now = _utcnow()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE settings_local SET
                    ollama_base_url=?, ollama_model=?, tts_base_url=?,
                    ollama_think=?, updated_at=?
                WHERE id=1
                """,
                (url, model, tts, 1 if think else 0, now),
            )
            conn.commit()
        return self.get()


app_settings = AppSettings()
