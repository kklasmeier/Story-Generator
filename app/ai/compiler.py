"""Prompt compiler — segment workflow MUST INCLUDE / MUST EXCLUDE packs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from app.ai.budgets import (
    NO_HISTORY_JOBS,
    PROSE_JOBS,
    SLICE_CAPS,
    build_meter,
    estimate_tokens,
    history_cap,
    truncate_for_summary,
    truncate_keep_end,
    truncate_to_tokens,
)
from app.ai.prompts import SCHEMA_FOR_JOB, system_prompt
from app.db.story import StoryDB

# Style notes field removed in Intake cutover; prose jobs still get DEFAULT_STYLE via system.
DEFAULT_STYLE_NOTE = (
    "(Use system VOICE rules. No separate story style notes in this cutover.)"
)

INCLUDES: dict[str, frozenset[str]] = {
    "intake_chat": frozenset({"system_role", "intake_snapshot", "thread_history"}),
    "intake_extract": frozenset(
        {"system_role", "intake_snapshot", "thread_history", "json_schema"}
    ),
    "cast_chat": frozenset(
        {"system_role", "canon", "cast_list", "thread_history"}
    ),
    "cast_extract": frozenset(
        {"system_role", "canon", "cast_list", "thread_history", "json_schema"}
    ),
    "outline_chat": frozenset(
        {"system_role", "canon", "cast_list", "outline_list", "thread_history"}
    ),
    "outline_extract": frozenset(
        {
            "system_role",
            "canon",
            "cast_list",
            "outline_list",
            "thread_history",
            "json_schema",
        }
    ),
    "beat_plan_chat": frozenset(
        {
            "system_role",
            "canon",
            "cast_list",
            "character_evolution",
            "rolling_notes",
            "chapter_row",
            "chapter_setup",
            "beat_list",
            "saved_chapter_summaries",
            "thread_history",
        }
    ),
    "beat_plan_extract": frozenset(
        {
            "system_role",
            "canon",
            "cast_list",
            "character_evolution",
            "rolling_notes",
            "chapter_row",
            "chapter_setup",
            "beat_list",
            "saved_chapter_summaries",
            "thread_history",
            "json_schema",
        }
    ),
    "write_segment": frozenset(
        {
            "system_role",
            "style",
            "canon",
            "cast_list",
            "character_evolution",
            "rolling_notes",
            "chapter_row",
            "current_beat",
            "prior_segment_summaries",
            "segment_prose",
        }
    ),
    "write_segment_continue": frozenset(
        {
            "system_role",
            "style",
            "canon",
            "cast_list",
            "character_evolution",
            "rolling_notes",
            "chapter_row",
            "current_beat",
            "prior_segment_summaries",
            "segment_prose",
        }
    ),
    "write_segment_revise": frozenset(
        {
            "system_role",
            "style",
            "canon",
            "cast_list",
            "character_evolution",
            "rolling_notes",
            "chapter_row",
            "current_beat",
            "prior_segment_summaries",
            "segment_prose",
        }
    ),
    "write_segment_review": frozenset(
        {
            "system_role",
            "style",
            "canon",
            "cast_list",
            "character_evolution",
            "rolling_notes",
            "chapter_row",
            "current_beat",
            "prior_segment_summaries",
            "segment_prose",
        }
    ),
    "write_selection_rewrite": frozenset(
        {
            "system_role",
            "style",
            "canon",
            "cast_list",
            "chapter_row",
            "current_beat",
            "rolling_notes",
        }
    ),
    "segment_summary": frozenset(
        {
            "system_role",
            "chapter_row",
            "current_beat",
            "segment_prose",
            "json_schema",
        }
    ),
    "continuity_update": frozenset(
        {
            "system_role",
            "canon",
            "cast_list",
            "rolling_notes",
            "character_evolution",
            "assembled_chapter",
            "saved_chapter_summaries",
            "json_schema",
        }
    ),
    "refresh_chapter_summary": frozenset(
        {
            "system_role",
            "chapter_row",
            "assembled_chapter",
            "json_schema",
        }
    ),
}

EXCLUDES_ASSERT: dict[str, frozenset[str]] = {
    "intake_chat": frozenset(
        {
            "cast_list",
            "outline_list",
            "beat_list",
            "segment_prose",
            "rolling_notes",
            "character_evolution",
        }
    ),
    "intake_extract": frozenset(
        {
            "cast_list",
            "outline_list",
            "beat_list",
            "segment_prose",
            "rolling_notes",
            "character_evolution",
        }
    ),
    "cast_chat": frozenset(
        {"outline_list", "beat_list", "segment_prose", "rolling_notes"}
    ),
    "cast_extract": frozenset(
        {"outline_list", "beat_list", "segment_prose", "rolling_notes"}
    ),
    "outline_chat": frozenset(
        {"beat_list", "segment_prose", "rolling_notes", "character_evolution"}
    ),
    "outline_extract": frozenset(
        {"beat_list", "segment_prose", "rolling_notes", "character_evolution"}
    ),
    "beat_plan_chat": frozenset({"segment_prose", "assembled_chapter"}),
    "beat_plan_extract": frozenset({"segment_prose", "assembled_chapter"}),
    "write_segment": frozenset({"thread_history", "beat_list", "assembled_chapter"}),
    "write_segment_continue": frozenset(
        {"thread_history", "beat_list", "assembled_chapter"}
    ),
    "write_segment_revise": frozenset(
        {"thread_history", "beat_list", "assembled_chapter"}
    ),
    "write_segment_review": frozenset(
        {"thread_history", "beat_list", "assembled_chapter"}
    ),
    "write_selection_rewrite": frozenset(
        {"thread_history", "segment_prose", "prior_segment_summaries"}
    ),
    "segment_summary": frozenset(
        {"thread_history", "cast_list", "rolling_notes", "prior_segment_summaries"}
    ),
    "continuity_update": frozenset({"thread_history", "beat_list", "segment_prose"}),
    "refresh_chapter_summary": frozenset(
        {"thread_history", "cast_list", "rolling_notes", "beat_list"}
    ),
}


@dataclass
class CompiledPack:
    job_type: str
    messages: list[dict[str, str]]
    meter: dict[str, Any]
    slices_used: list[str] = field(default_factory=list)
    thread_id: Optional[str] = None


def _md_block(title: str, body: str) -> str:
    body = (body or "").strip()
    if not body:
        return f"### {title}\n(empty)\n"
    return f"### {title}\n{body}\n"


def _canon_text(db: StoryDB, *, prefer_snapshot: bool = True) -> str:
    canon = db.get_canon()
    if prefer_snapshot and canon.get("canon_saved_at"):
        source = db.get_canon_snapshot() or canon
    else:
        source = canon
    # Always emit all four Intake slots so the model sees the closed field kit.
    lines = []
    for k in ("working_title", "logline", "tone", "rating"):
        v = source.get(k)
        lines.append(f"- {k}: {v if v else '(empty)'}")
    return "\n".join(lines)


def _cast_list(db: StoryDB) -> str:
    lines = []
    for ch in db.list_characters():
        lines.append(
            f"- [{ch['id'][:8]}…] {ch.get('name') or 'Untitled'} "
            f"({ch.get('role') or ''})\n"
            f"  nicknames: {ch.get('nicknames') or ''}\n"
            f"  personality: {ch.get('personality') or ''}\n"
            f"  relationships: {ch.get('relationships') or ''}"
        )
    return "\n".join(lines) or "(no cast)"


def _evolution_text(db: StoryDB) -> str:
    evo = db.get_character_evolution()
    chars = evo.get("characters") or {}
    if not chars:
        return "(none yet — use baseline cast personality)"
    as_of = ""
    if evo.get("as_of_sort_order"):
        as_of = f" (as of end of Ch {evo['as_of_sort_order']}"
        if evo.get("as_of_title"):
            as_of += f": {evo['as_of_title']}"
        as_of += ")"
    lines = [f"Character evolution{as_of}:"]
    name_by_id = {c["id"]: c.get("name") or "" for c in db.list_characters()}
    for cid, text in chars.items():
        name = name_by_id.get(cid) or cid[:8]
        lines.append(f"- {name}: {text}")
    return "\n".join(lines)


def _outline_list(db: StoryDB) -> str:
    lines = []
    for ch in db.list_chapters():
        status = "Saved" if ch.get("has_official") else "Working"
        lines.append(
            f"- Ch {ch['sort_order']} [{ch['id'][:8]}…] [{status}] "
            f"title={ch.get('title') or ''} | purpose={ch.get('purpose') or ''} | "
            f"summary={ch.get('summary') or ''}"
        )
    return "\n".join(lines) or "(no chapters)"


def _chapter_row(db: StoryDB, chapter_id: str) -> str:
    ch = db.get_chapter(chapter_id)
    if not ch:
        return "(chapter missing)"
    return (
        f"Ch {ch['sort_order']} id={ch['id']}\n"
        f"title: {ch.get('title') or ''}\n"
        f"purpose: {ch.get('purpose') or ''}\n"
        f"summary: {ch.get('summary') or ''}\n"
        f"has_official: {bool(ch.get('has_official'))}"
    )


def _chapter_setup(db: StoryDB, chapter_id: str) -> str:
    """Writer chapter-setup brief — Plan beats only (not Write segment packs)."""
    ch = db.get_chapter(chapter_id)
    if not ch:
        return "(chapter missing)"
    setup = (ch.get("setup") or "").strip()
    if not setup:
        return "(no chapter setup yet — writer can fill Plan beats → Chapter setup)"
    return setup


def _beat_list(db: StoryDB, chapter_id: str) -> str:
    """Plan pack: label + brief + notes (notes are planner/writer reminders)."""
    lines = []
    for b in db.list_beats(chapter_id):
        line = (
            f"- Beat {b['sort_order']} [{b['id'][:8]}…] "
            f"label={b.get('label') or ''} | brief={b.get('brief') or ''}"
        )
        notes = (b.get("notes") or "").strip()
        if notes:
            line += f" | notes={notes}"
        lines.append(line)
    return "\n".join(lines) or "(no beats yet)"


def _current_beat(db: StoryDB, beat_id: str | None) -> str:
    """Write pack: label + brief only — never include beat notes."""
    if not beat_id:
        return "(no beat selected)"
    b = db.get_beat(beat_id)
    if not b:
        return "(beat missing)"
    chapters = db.list_beats(b["chapter_id"])
    total = len(chapters)
    return (
        f"Beat {b['sort_order']} of {total} id={b['id']}\n"
        f"label: {b.get('label') or ''}\n"
        f"brief: {b.get('brief') or ''}"
    )


def _prior_summaries(db: StoryDB, chapter_id: str, beat_id: str | None) -> str:
    if not beat_id:
        return "(none)"
    prior = db.prior_segment_summaries(chapter_id, beat_id)
    if not prior:
        return "(none — first beat)"
    lines = []
    for p in prior:
        lines.append(
            f"- Beat {p['sort_order']} ({p.get('label') or ''}): "
            f"{p.get('summary') or '(no summary yet)'}"
        )
    return "\n".join(lines)


def _saved_summaries_tail(db: StoryDB, chapter_id: str | None) -> str:
    chapters = db.list_chapters()
    if chapter_id:
        idx = next((i for i, c in enumerate(chapters) if c["id"] == chapter_id), None)
        before = chapters[:idx] if idx is not None else chapters
    else:
        before = chapters
    saved = [c for c in before if c.get("has_official")][-3:]
    lines = []
    for c in saved:
        lines.append(
            f"Ch {c['sort_order']} ({c.get('title') or ''}):\n"
            f"{c.get('summary') or '(empty)'}"
        )
    return "\n\n".join(lines) or "(none)"


def compile_pack(
    db: StoryDB,
    *,
    job_type: str,
    user_message: str,
    scope: str,
    chapter_id: str | None = None,
    character_id: str | None = None,
    beat_id: str | None = None,
    summary_chapter_id: str | None = None,
) -> CompiledPack:
    if job_type not in INCLUDES:
        raise ValueError(f"unknown job_type: {job_type}")

    includes = INCLUDES[job_type]
    slices: dict[str, str] = {}
    used: list[str] = []

    include_style = "style" in includes or job_type in PROSE_JOBS
    sys = system_prompt(job_type, include_style=include_style, style_notes=None)
    slices["system_role"] = truncate_to_tokens(sys, SLICE_CAPS["system_role"])

    if "intake_snapshot" in includes:
        slices["intake_snapshot"] = truncate_to_tokens(
            _canon_text(db, prefer_snapshot=False), SLICE_CAPS["intake_snapshot"]
        )
    if "canon" in includes:
        slices["canon"] = truncate_to_tokens(_canon_text(db), SLICE_CAPS["canon"])
    if "style" in includes:
        slices["style"] = truncate_to_tokens(DEFAULT_STYLE_NOTE, SLICE_CAPS["style"])
    if "cast_list" in includes:
        slices["cast_list"] = truncate_to_tokens(_cast_list(db), SLICE_CAPS["cast_list"])
    if "character_evolution" in includes:
        slices["character_evolution"] = truncate_to_tokens(
            _evolution_text(db), SLICE_CAPS["character_evolution"]
        )
    if "outline_list" in includes:
        slices["outline_list"] = truncate_to_tokens(
            _outline_list(db), SLICE_CAPS["outline_list"]
        )
    if "chapter_row" in includes and chapter_id:
        slices["chapter_row"] = truncate_to_tokens(
            _chapter_row(db, chapter_id), SLICE_CAPS["chapter_row"]
        )
    if "chapter_setup" in includes and chapter_id:
        slices["chapter_setup"] = truncate_to_tokens(
            _chapter_setup(db, chapter_id), SLICE_CAPS["chapter_setup"]
        )
    if "beat_list" in includes and chapter_id:
        slices["beat_list"] = truncate_to_tokens(
            _beat_list(db, chapter_id), SLICE_CAPS["beat_list"]
        )
    if "current_beat" in includes:
        slices["current_beat"] = truncate_to_tokens(
            _current_beat(db, beat_id), SLICE_CAPS["current_beat"]
        )
    if "prior_segment_summaries" in includes and chapter_id:
        slices["prior_segment_summaries"] = truncate_to_tokens(
            _prior_summaries(db, chapter_id, beat_id),
            SLICE_CAPS["prior_segment_summaries"],
        )
    if "rolling_notes" in includes:
        notes = db.get_rolling_notes() or ""
        slices["rolling_notes"] = truncate_keep_end(notes, SLICE_CAPS["rolling_notes"])
    if "saved_chapter_summaries" in includes:
        slices["saved_chapter_summaries"] = truncate_to_tokens(
            _saved_summaries_tail(db, chapter_id),
            SLICE_CAPS["saved_chapter_summaries"],
        )
    if "segment_prose" in includes:
        prose = ""
        if beat_id:
            beat = db.get_beat(beat_id)
            prose = (beat or {}).get("prose") or ""
        if estimate_tokens(prose) > SLICE_CAPS["segment_prose"]:
            prose = truncate_keep_end(prose, SLICE_CAPS["segment_prose"])
        slices["segment_prose"] = prose or "(empty — write fresh for this beat)"
    if "assembled_chapter" in includes:
        kid = summary_chapter_id or chapter_id
        raw = ""
        if kid:
            # Prefer official if saved; else working assembly
            ch = db.get_chapter(kid)
            if ch and ch.get("has_official"):
                raw = db.get_official_prose(kid) or ""
            if not raw.strip():
                raw = db.assemble_working_prose(kid)
        slices["assembled_chapter"] = truncate_for_summary(
            raw or "(empty chapter)", SLICE_CAPS["assembled_chapter"]
        )
    if "json_schema" in includes:
        name = SCHEMA_FOR_JOB.get(job_type, "")
        slices["json_schema"] = f"Return JSON schema: {name}"

    banned = EXCLUDES_ASSERT.get(job_type, frozenset())
    leaked = set(slices) & banned
    if leaked:
        raise RuntimeError(f"compiler exclude violation for {job_type}: {leaked}")

    context_parts = []
    pack_tokens = estimate_tokens(slices["system_role"])
    for key, body in slices.items():
        if key in ("system_role", "thread_history"):
            continue
        used.append(key)
        block = _md_block(key, body)
        context_parts.append(block)
        pack_tokens += estimate_tokens(block)

    thread = None
    history_msgs: list[dict[str, str]] = []
    if (
        "thread_history" in includes
        and job_type not in NO_HISTORY_JOBS
    ):
        thread = db.get_or_create_thread(scope, chapter_id)
        cap = history_cap(scope, job_type)
        history_msgs = db.list_messages(thread["id"], limit=cap)
        used.append("thread_history")

    history_tokens = sum(estimate_tokens(m["content"]) for m in history_msgs)
    draft_tokens = estimate_tokens(slices.get("segment_prose"))
    meter = build_meter(
        pack_tokens=pack_tokens,
        history_tokens=history_tokens,
        job_type=job_type,
        draft_tokens=draft_tokens,
    )

    while history_msgs and (
        pack_tokens
        + sum(estimate_tokens(m["content"]) for m in history_msgs)
        + meter.reserve
        > meter.num_ctx
    ):
        history_msgs = history_msgs[1:]
    history_tokens = sum(estimate_tokens(m["content"]) for m in history_msgs)
    meter = build_meter(
        pack_tokens=pack_tokens,
        history_tokens=history_tokens,
        job_type=job_type,
        draft_tokens=draft_tokens,
    )

    messages: list[dict[str, str]] = [
        {"role": "system", "content": slices["system_role"]},
        {
            "role": "user",
            "content": "## Context pack\n\n" + "\n".join(context_parts),
        },
        {
            "role": "assistant",
            "content": "Understood. I will stay in scope and use this pack.",
        },
    ]
    for m in history_msgs:
        messages.append({"role": m["role"], "content": m["content"]})
    messages.append({"role": "user", "content": user_message})

    return CompiledPack(
        job_type=job_type,
        messages=messages,
        meter=meter.as_dict(),
        slices_used=used,
        thread_id=thread["id"] if thread else None,
    )
