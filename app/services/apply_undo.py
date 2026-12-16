"""In-memory Undo last apply (until next Apply or dismiss)."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class ApplySnapshot:
    story_id: str
    target: str  # canon | character | cast | outline | scene | rolling_notes | draft
    target_id: str | None
    before: dict[str, Any]


class ApplyUndoStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last: dict[str, ApplySnapshot] = {}

    def push(self, snap: ApplySnapshot) -> None:
        with self._lock:
            self._last[snap.story_id] = snap

    def peek(self, story_id: str) -> Optional[ApplySnapshot]:
        with self._lock:
            return self._last.get(story_id)

    def pop(self, story_id: str) -> Optional[ApplySnapshot]:
        with self._lock:
            return self._last.pop(story_id, None)

    def dismiss(self, story_id: str) -> None:
        with self._lock:
            self._last.pop(story_id, None)

    def clear_story(self, story_id: str) -> None:
        self.dismiss(story_id)


apply_undo_store = ApplyUndoStore()
