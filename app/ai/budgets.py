"""Token budget constants and cheap estimator (char/4)."""

from __future__ import annotations

from dataclasses import dataclass

from app import config

SLICE_CAPS = {
    "system_role": 1400,
    "style": 400,
    "canon": 600,
    "intake_snapshot": 600,
    "cast_list": 1200,
    "character_evolution": 800,
    "rolling_notes": 500,
    "outline_list": 800,
    "saved_chapter_summaries": 600,
    "chapter_row": 400,
    "chapter_setup": 8000,  # long writer briefs on Plan beats
    "beat_list": 2000,
    "current_beat": 1600,
    "prior_segment_summaries": 800,
    "segment_prose": 6000,
    "assembled_chapter": 24000,
    "json_schema": 400,
}

JOB_PROFILE = {
    "intake_chat": "structure",
    "intake_extract": "structure",
    "cast_chat": "structure",
    "cast_extract": "structure",
    "outline_chat": "structure",
    "outline_extract": "structure",
    "beat_plan_chat": "structure",
    "beat_plan_extract": "structure",
    "write_segment": "draft",
    "write_segment_continue": "draft",
    "write_segment_revise": "draft",
    "write_segment_review": "draft",
    "write_selection_rewrite": "draft",
    "segment_summary": "structure",
    "continuity_update": "structure",
    "refresh_chapter_summary": "structure",
}

JSON_JOBS = frozenset(
    {
        "intake_extract",
        "cast_extract",
        "outline_extract",
        "beat_plan_extract",
        "segment_summary",
        "continuity_update",
        "refresh_chapter_summary",
    }
)

PROSE_JOBS = frozenset(
    {
        "write_segment",
        "write_segment_continue",
        "write_segment_revise",
        "write_segment_review",
        "write_selection_rewrite",
    }
)

# Jobs that must NOT receive chat thread history
NO_HISTORY_JOBS = frozenset(
    {
        "write_segment",
        "write_segment_continue",
        "write_segment_revise",
        "write_segment_review",
        "write_selection_rewrite",
        "segment_summary",
        "continuity_update",
        "refresh_chapter_summary",
    }
)


def estimate_tokens(text: str | None) -> int:
    if not text:
        return 0
    return max(1, len(text) // 4)


def num_ctx_for(job_type: str) -> int:
    profile = JOB_PROFILE.get(job_type, "structure")
    if config.PIN_NUM_CTX:
        return config.PIN_NUM_CTX
    return config.NUM_CTX_DRAFT if profile == "draft" else config.NUM_CTX_STRUCTURE


def reserve_for(job_type: str) -> int:
    profile = JOB_PROFILE.get(job_type, "structure")
    return config.RESERVE_DRAFT if profile == "draft" else config.RESERVE_STRUCTURE


def history_cap(scope: str, job_type: str | None = None) -> int:
    if job_type in ("outline_chat", "outline_extract") or scope == "outline":
        return config.HISTORY_T_OUTLINE
    # Beat-plan Apply needs a long thread so extract can fold chat detail into briefs.
    if job_type in ("beat_plan_chat", "beat_plan_extract"):
        return getattr(config, "HISTORY_T_BEAT_PLAN", 40)
    if scope == "chapter":
        return config.HISTORY_T_CHAPTER
    return config.HISTORY_T_DEFAULT


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    if estimate_tokens(text) <= max_tokens:
        return text
    max_chars = max_tokens * 4
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 20] + "\n…[truncated]"


def truncate_keep_end(text: str, max_tokens: int) -> str:
    if estimate_tokens(text) <= max_tokens:
        return text
    max_chars = max_tokens * 4
    if len(text) <= max_chars:
        return text
    return "…[truncated]\n" + text[-(max_chars - 20) :]


def truncate_for_summary(text: str, max_tokens: int) -> str:
    if estimate_tokens(text) <= max_tokens:
        return text
    max_chars = max_tokens * 4
    if len(text) <= max_chars:
        return text
    marker = "\n\n…[middle omitted for length — chapter ending continues below]…\n\n"
    budget = max_chars - len(marker)
    head = int(budget * 0.55)
    tail = budget - head
    if head < 500 or tail < 500:
        return text[: max_chars - 20] + "\n…[truncated]"
    return text[:head] + marker + text[-tail:]


@dataclass
class Meter:
    used_tokens: int
    num_ctx: int
    reserve: int
    ratio: float
    level: str
    headroom_warning: bool

    def as_dict(self) -> dict:
        return {
            "used_tokens": self.used_tokens,
            "num_ctx": self.num_ctx,
            "reserve": self.reserve,
            "ratio": round(self.ratio, 3),
            "level": self.level,
            "headroom_warning": self.headroom_warning,
        }


def build_meter(
    *,
    pack_tokens: int,
    history_tokens: int,
    job_type: str,
    draft_tokens: int = 0,
) -> Meter:
    num_ctx = num_ctx_for(job_type)
    reserve = reserve_for(job_type)
    used = pack_tokens + history_tokens
    ratio = used / max(1, num_ctx)
    if ratio >= config.METER_CRITICAL:
        level = "critical"
    elif ratio >= config.METER_WARN:
        level = "warn"
    else:
        level = "ok"
    headroom = False
    if job_type in PROSE_JOBS:
        if pack_tokens + draft_tokens + reserve > num_ctx:
            headroom = True
    return Meter(
        used_tokens=used,
        num_ctx=num_ctx,
        reserve=reserve,
        ratio=ratio,
        level=level,
        headroom_warning=headroom,
    )


def sampling_options(job_type: str) -> dict:
    num_ctx = num_ctx_for(job_type)
    base = {
        "num_ctx": num_ctx,
        "num_batch": config.OLLAMA_NUM_BATCH,
        "repeat_penalty": 1.0,
    }
    if job_type in PROSE_JOBS:
        return {
            **base,
            "temperature": 0.78,
            "top_p": 0.88,
            "top_k": 60,
            "presence_penalty": 0.35,
            "num_predict": 8192,
        }
    if job_type in JSON_JOBS:
        # Outline / beat-plan extracts can be long (many rows with rich briefs).
        predict = 4096
        if job_type in ("outline_extract", "beat_plan_extract"):
            predict = 8192
        return {
            **base,
            "temperature": 0.4,
            "top_p": 0.88,
            "top_k": 60,
            "num_predict": predict,
        }
    return {
        **base,
        "temperature": 0.78,
        "top_p": 0.88,
        "top_k": 60,
        "presence_penalty": 0.35,
        "num_predict": 8192,
    }
