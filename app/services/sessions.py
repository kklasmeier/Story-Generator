"""In-memory unlock sessions; DEK wiped on lock / idle.

Multiple devices/tabs may hold concurrent sessions for the same story.
Locking one session does not kick the others.
"""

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
        self._by_story: dict[str, set[str]] = {}  # story_id -> session tokens
        self._lock = threading.RLock()

    def create(self, story_id: str, dek: bytearray, db: StoryDB) -> Session:
        """Open a new session. Does not replace other devices' unlocks."""
        with self._lock:
            token = secrets.token_urlsafe(32)
            # Own a mutable DEK for this session + its StoryDB only. Never share
            # the buffer with another device's session (wipe must stay local).
            owned = dek if isinstance(dek, bytearray) else bytearray(dek)
            if getattr(db, "_dek", None) is not owned:
                db._dek = owned
            session = Session(
                token=token,
                story_id=story_id,
                dek=owned,
                db=db,
            )
            self._sessions[token] = session
            self._by_story.setdefault(story_id, set()).add(token)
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
        """Lock every session for this story (e.g. soft-delete)."""
        with self._lock:
            tokens = list(self._by_story.get(story_id) or ())
            if not tokens:
                return False
            ok = False
            for token in tokens:
                if self._lock_token(token, reason="explicit"):
                    ok = True
            return ok

    def get_for_story(self, story_id: str, token: str | None) -> Optional[Session]:
        session = self.get(token)
        if session is None or session.story_id != story_id:
            return None
        return session

    def is_unlocked(self, story_id: str) -> bool:
        with self._lock:
            tokens = list(self._by_story.get(story_id) or ())
            for token in tokens:
                if self.get(token) is not None:
                    return True
            return False

    def session_count(self, story_id: str) -> int:
        with self._lock:
            return len(self._by_story.get(story_id) or ())

    def sweep_idle(self) -> list[str]:
        """Lock expired sessions. Returns story_ids that had at least one idle lock."""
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
        tokens = self._by_story.get(session.story_id)
        if tokens is not None:
            tokens.discard(token)
            if not tokens:
                self._by_story.pop(session.story_id, None)
                # Undo is story-scoped — only clear when no device remains unlocked.
                apply_undo_store.clear_story(session.story_id)
        try:
            session.db.close()
        except Exception:
            pass
        wipe_bytes(session.dek)
        session.dek = bytearray()
        ops_log(
            event="lock",
            msg="idle_lock" if reason == "idle" else "story_locked",
            story_id=session.story_id,
            ok=True,
        )
        return True


store = SessionStore()
