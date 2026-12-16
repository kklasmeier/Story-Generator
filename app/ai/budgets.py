"""Token budget constants and cheap estimator (char/4)."""

from __future__ import annotations

from dataclasses import dataclass

from app import config

SLICE_CAPS = {
    "system_role": 800,
    "style": 800,
    "canon": 800,
    "intake_snapshot": 800,
    "cast_whos_who": 600,
    "cast_sheet": 1000,
    "rolling_notes": 500,
    "outline_list": 800,
    "outline_neighbors": 400,
    "chapter_row": 400,
    "scene_beats": 800,
    "summaries_tail": 600,
    "summary_K": 400,
    "official_prose_K": 6000,
    "draft": 8000,
    "json_schema": 400,
}

JOB_PROFILE = {
    "intake_chat": "structure",
    "intake_extract": "structure",
    "cast_chat": "structure",
    "cast_extract": "structure",
    "outline_chat": "structure",
    "outline_extract": "structure",
    "chapter_plan_chat": "structure",
    "chapter_plan_extract": "structure",
    "chapter_draft": "draft",
    "chapter_continue": "draft",
    "chapter_revise_chat": "structure",
    "chapter_revise": "draft",
    "continuity_chat": "structure",
    "continuity_notes_extract": "structure",
    "chapter_summary": "structure",
}

JSON_JOBS = frozenset(
    {
        "intake_extract",
        "cast_extract",
        "outline_extract",
        "chapter_plan_extract",
        "continuity_notes_extract",
        "chapter_summary",
    }
)

PROSE_JOBS = frozenset(
    {"chapter_draft", "chapter_continue", "chapter_revise"}
)


def estimate_tokens(text: str | None) -> int:
    if not text:
        return 0
    return max(1, len(text) // 4)


def num_ctx_for(job_type: str) -> int:
    """
    Pin a single stable num_ctx while debugging speed on this hybrid MoE rig.
    Flipping 8192↔32768 forces runner reload (~tens of seconds).
    """
    profile = JOB_PROFILE.get(job_type, "structure")
    if config.PIN_NUM_CTX:
        return config.PIN_NUM_CTX
    return config.NUM_CTX_DRAFT if profile == "draft" else config.NUM_CTX_STRUCTURE


def reserve_for(job_type: str) -> int:
    profile = JOB_PROFILE.get(job_type, "structure")
    return config.RESERVE_DRAFT if profile == "draft" else config.RESERVE_STRUCTURE


def history_cap(scope: str) -> int:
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


@dataclass
class Meter:
    used_tokens: int
    num_ctx: int
    reserve: int
    ratio: float
    level: str  # ok | warn | critical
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
    """
    OpenWebUI fiction model defaults (qwen4-35b-rebel-think) — speed path:
    num_ctx 32768, num_batch 512, temp 0.78, top_p 0.88, top_k 60,
    repeat_penalty 1.0, presence_penalty 0.35, num_predict 8192.
    JSON extract keeps lower temperature but same ctx/batch to avoid reload thrash.
    """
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
        return {
            **base,
            "temperature": 0.4,
            "top_p": 0.88,
            "top_k": 60,
            "num_predict": 4096,
        }
    # chat / revise_chat — same runner shape as OWUI for speed parity
    return {
        **base,
        "temperature": 0.78,
        "top_p": 0.88,
        "top_k": 60,
        "presence_penalty": 0.35,
        "num_predict": 8192,
    }
