"""App-level settings (plaintext connection prefs — no story secrets)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app import config


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clamp_idle_minutes(value: Any, default: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = default
    return max(1, min(n, 24 * 60))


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
                    idle_lock_enabled INTEGER NOT NULL DEFAULT 1,
                    idle_lock_minutes INTEGER NOT NULL DEFAULT 30,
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
            if "idle_lock_enabled" not in cols:
                conn.execute(
                    "ALTER TABLE settings_local ADD COLUMN idle_lock_enabled INTEGER NOT NULL DEFAULT 1"
                )
            if "idle_lock_minutes" not in cols:
                conn.execute(
                    "ALTER TABLE settings_local ADD COLUMN idle_lock_minutes INTEGER NOT NULL DEFAULT 30"
                )
            if "draft_self_review" not in cols:
                conn.execute(
                    "ALTER TABLE settings_local ADD COLUMN draft_self_review INTEGER NOT NULL DEFAULT 0"
                )
            row = conn.execute(
                "SELECT id FROM settings_local WHERE id = 1"
            ).fetchone()
            if row is None:
                conn.execute(
                    """
                    INSERT INTO settings_local(
                        id, ollama_base_url, ollama_model, tts_base_url,
                        ollama_think, idle_lock_enabled, idle_lock_minutes,
                        draft_self_review, updated_at
                    ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        config.OLLAMA_BASE_URL,
                        config.OLLAMA_MODEL,
                        config.TTS_BASE_URL,
                        1 if config.OLLAMA_THINK else 0,
                        1,
                        _clamp_idle_minutes(config.IDLE_LOCK_MINUTES, 30),
                        0,
                        _utcnow(),
                    ),
                )
            else:
                # Backfill minutes from env default if column was just added as 30
                # and env differs — only when still at SQL default and never updated
                # beyond seed; keep simple: leave existing rows as-is.
                pass
            conn.commit()

    def get(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM settings_local WHERE id = 1"
            ).fetchone()
        keys = row.keys()
        think = row["ollama_think"] if "ollama_think" in keys else 0
        enabled = row["idle_lock_enabled"] if "idle_lock_enabled" in keys else 1
        minutes = (
            row["idle_lock_minutes"]
            if "idle_lock_minutes" in keys
            else config.IDLE_LOCK_MINUTES
        )
        minutes = _clamp_idle_minutes(minutes, config.IDLE_LOCK_MINUTES)
        self_review = row["draft_self_review"] if "draft_self_review" in keys else 0
        return {
            "ollama_base_url": row["ollama_base_url"] or config.OLLAMA_BASE_URL,
            "ollama_model": row["ollama_model"] or config.OLLAMA_MODEL,
            "tts_base_url": row["tts_base_url"] or config.TTS_BASE_URL,
            "ollama_think": bool(think),
            "idle_lock_enabled": bool(enabled),
            "idle_lock_minutes": minutes,
            "draft_self_review": bool(self_review),
            "updated_at": row["updated_at"],
        }

    def idle_policy(self) -> dict[str, Any]:
        """Resolved idle-lock policy for session timers."""
        s = self.get()
        enabled = bool(s["idle_lock_enabled"])
        minutes = int(s["idle_lock_minutes"])
        # Warn ~2 minutes before lock (or halfway if lock window is short)
        if minutes <= 2:
            warn_minutes = max(0.5, minutes * 0.5)
        else:
            warn_minutes = float(minutes - 2)
        return {
            "enabled": enabled,
            "lock_minutes": minutes,
            "warn_minutes": warn_minutes,
        }

    def save(
        self,
        *,
        ollama_base_url: str | None = None,
        ollama_model: str | None = None,
        tts_base_url: str | None = None,
        ollama_think: bool | None = None,
        idle_lock_enabled: bool | None = None,
        idle_lock_minutes: int | None = None,
        draft_self_review: bool | None = None,
    ) -> dict[str, Any]:
        cur = self.get()
        url = ollama_base_url if ollama_base_url is not None else cur["ollama_base_url"]
        model = ollama_model if ollama_model is not None else cur["ollama_model"]
        tts = tts_base_url if tts_base_url is not None else cur["tts_base_url"]
        think = (
            bool(ollama_think) if ollama_think is not None else bool(cur["ollama_think"])
        )
        enabled = (
            bool(idle_lock_enabled)
            if idle_lock_enabled is not None
            else bool(cur["idle_lock_enabled"])
        )
        minutes = (
            _clamp_idle_minutes(idle_lock_minutes, cur["idle_lock_minutes"])
            if idle_lock_minutes is not None
            else int(cur["idle_lock_minutes"])
        )
        self_review = (
            bool(draft_self_review)
            if draft_self_review is not None
            else bool(cur["draft_self_review"])
        )
        now = _utcnow()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE settings_local SET
                    ollama_base_url=?, ollama_model=?, tts_base_url=?,
                    ollama_think=?, idle_lock_enabled=?, idle_lock_minutes=?,
                    draft_self_review=?, updated_at=?
                WHERE id=1
                """,
                (
                    url,
                    model,
                    tts,
                    1 if think else 0,
                    1 if enabled else 0,
                    minutes,
                    1 if self_review else 0,
                    now,
                ),
            )
            conn.commit()
        return self.get()


app_settings = AppSettings()
