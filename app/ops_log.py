"""Content-safe ops logging — allowlisted fields only (phase-0/crypto-and-logging.md)."""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
from typing import Any

# Keys permitted in structured ops log records
ALLOWED_KEYS = frozenset(
    {
        "ts",
        "level",
        "event",
        "request_id",
        "story_id",
        "chapter_id",
        "job_type",
        "ok",
        "error_code",
        "latency_ms",
        "ttft_ms",
        "prompt_tokens",
        "completion_tokens",
        "http_status",
        "path",
        "method",
        "status",
        "msg",
        # Ollama speed diagnostics (no content)
        "num_ctx",
        "num_batch",
        "think",
        "stream",
        "eval_tps",
        "prompt_tps",
        "eval_duration_ms",
        "prompt_eval_duration_ms",
        "load_duration_ms",
        "ctx_changed",
    }
)

# msg values must be short codes — never free-form content
ALLOWED_MSG = frozenset(
    {
        "story_created",
        "story_unlocked",
        "story_locked",
        "story_soft_deleted",
        "story_copied",
        "idle_lock",
        "wrong_password",
        "auth_required",
        "canon_saved",
        "character_saved",
        "chapter_saved",
        "beats_saved",
        "continuity_saved",
        "pre_segment_stories_wiped",
        "stub_job",
        "request",
        "startup",
        "shutdown",
        "error",
    }
)

_lock = threading.Lock()
_sink: list[dict[str, Any]] = []  # in-memory sink for tests
_use_sink_only = False


def configure(*, sink_only: bool = False) -> None:
    """Configure ops logging. sink_only=True keeps events in memory (tests)."""
    global _use_sink_only
    _use_sink_only = sink_only
    root = logging.getLogger("story_builder.ops")
    root.handlers.clear()
    root.setLevel(logging.INFO)
    root.propagate = False
    if not sink_only:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        root.addHandler(handler)


def clear_sink() -> None:
    with _lock:
        _sink.clear()


def get_sink() -> list[dict[str, Any]]:
    with _lock:
        return list(_sink)


def _sanitize(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"ts": time.time()}
    for key, value in payload.items():
        if key not in ALLOWED_KEYS:
            continue
        if key == "msg" and value not in ALLOWED_MSG:
            out["msg"] = "error"
            out["error_code"] = "disallowed_msg"
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            # Refuse long strings that look like content dumps
            if isinstance(value, str) and len(value) > 200:
                continue
            out[key] = value
    return out


def ops_log(**fields: Any) -> None:
    """Emit one allowlisted ops event. Never pass prompts/prose/passwords here."""
    record = _sanitize(fields)
    with _lock:
        _sink.append(record)
    if _use_sink_only:
        return
    logger = logging.getLogger("story_builder.ops")
    logger.info(json.dumps(record, separators=(",", ":")))


class OpsLogFilter(logging.Filter):
    """Drop accidental content-bearing messages from other loggers in tests."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        # Ops logger itself is already sanitized when using ops_log()
        if record.name == "story_builder.ops":
            return True
        # Block other loggers from emitting long free text in test mode
        if _use_sink_only and len(msg) > 120:
            return False
        return True
