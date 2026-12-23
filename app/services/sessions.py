"""In-memory unlock sessions; DEK wiped on lock / idle."""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from app.crypto.envelopes import wipe_bytes
from app.db.settings import app_settings
from app.db.story import StoryDB
from app.ops_log import ops_log
from app.services.apply_undo import apply_undo_store


@dataclass
class Session:
    token: str
    story_id: str
    dek: bytearray
    db: StoryDB
    last_activity: float = field(default_factory=time.time)
    warn_shown: bool = False

    @property
    def idle_seconds(self) -> float:
        return time.time() - self.last_activity

    @property
    def seconds_until_lock(self) -> float:
        policy = app_settings.idle_policy()
        if not policy["enabled"]:
            return float("inf")
        return max(0.0, policy["lock_minutes"] * 60 - self.idle_seconds)

    @property
    def needs_warning(self) -> bool:
        policy = app_settings.idle_policy()
        if not policy["enabled"]:
            return False
        warn_after = policy["warn_minutes"] * 60
        return self.idle_seconds >= warn_after and self.seconds_until_lock > 0


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._by_story: dict[str, str] = {}  # story_id -> token
        self._lock = threading.RLock()

    def create(self, story_id: str, dek: bytearray, db: StoryDB) -> Session:
        with self._lock:
            # Replace any existing session for this story
            old = self._by_story.get(story_id)
            if old:
                self._lock_token(old, reason="replaced")
            token = secrets.token_urlsafe(32)
            session = Session(
                token=token, story_id=story_id, dek=dek, db=db
            )
            self._sessions[token] = session
            self._by_story[story_id] = token
            return session

    def get(self, token: str | None) -> Optional[Session]:
        if not token:
            return None
        with self._lock:
            session = self._sessions.get(token)
            if session is None:
                return None
            policy = app_settings.idle_policy()
            if policy["enabled"] and session.seconds_until_lock <= 0:
                self._lock_token(token, reason="idle")
                return None
            return session

    def touch(self, token: str) -> Optional[Session]:
        with self._lock:
            session = self.get(token)
            if session is None:
                return None
            session.last_activity = time.time()
            session.warn_shown = False
            return session

    def stay_unlocked(self, token: str) -> Optional[Session]:
        return self.touch(token)

    def lock(self, token: str) -> bool:
        with self._lock:
            return self._lock_token(token, reason="explicit")

    def lock_story(self, story_id: str) -> bool:
        with self._lock:
            token = self._by_story.get(story_id)
            if not token:
                return False
            return self._lock_token(token, reason="explicit")

    def get_for_story(self, story_id: str, token: str | None) -> Optional[Session]:
        session = self.get(token)
        if session is None or session.story_id != story_id:
            return None
        return session

    def is_unlocked(self, story_id: str) -> bool:
        with self._lock:
            token = self._by_story.get(story_id)
            if not token:
                return False
            return self.get(token) is not None

    def sweep_idle(self) -> list[str]:
        """Lock expired sessions. Returns locked story_ids."""
        policy = app_settings.idle_policy()
        if not policy["enabled"]:
            return []
        locked: list[str] = []
        with self._lock:
            expired = [
                t
                for t, s in self._sessions.items()
                if s.seconds_until_lock <= 0
            ]
            for token in expired:
                sid = self._sessions[token].story_id
                self._lock_token(token, reason="idle")
                locked.append(sid)
        return locked

    def _lock_token(self, token: str, *, reason: str) -> bool:
        session = self._sessions.pop(token, None)
        if session is None:
            return False
        if self._by_story.get(session.story_id) == token:
            self._by_story.pop(session.story_id, None)
        try:
            session.db.close()
        except Exception:
            pass
        wipe_bytes(session.dek)
        session.dek = bytearray()
        apply_undo_store.clear_story(session.story_id)
        ops_log(
            event="lock",
            msg="idle_lock" if reason == "idle" else "story_locked",
            story_id=session.story_id,
            ok=True,
        )
        return True


# Process-wide store (single-user Phase 1)
store = SessionStore()
