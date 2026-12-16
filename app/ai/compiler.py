"""Prompt compiler — §7 MUST INCLUDE / MUST EXCLUDE packs."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from app.ai.budgets import (
    JSON_JOBS,
    PROSE_JOBS,
    SLICE_CAPS,
    build_meter,
    estimate_tokens,
    history_cap,
    truncate_keep_end,
    truncate_to_tokens,
)
from app.ai.prompts import SCHEMA_FOR_JOB, system_prompt
from app.db.story import StoryDB

# Explicit include sets per job family
INCLUDES: dict[str, frozenset[str]] = {
    "intake_chat": frozenset({"system_role", "intake_snapshot", "thread_history"}),
    "intake_extract": frozenset(
        {"system_role", "intake_snapshot", "thread_history", "json_schema"}
    ),
    "cast_chat": frozenset(
        {"system_role", "canon", "cast_whos_who", "cast_sheet", "thread_history"}
    ),
    "cast_extract": frozenset(
        {
            "system_role",
            "canon",
            "cast_whos_who",
            "cast_sheet",
            "thread_history",
            "json_schema",
        }
    ),
    "outline_chat": frozenset(
        {"system_role", "canon", "cast_whos_who", "outline_list", "thread_history"}
    ),
    "outline_extract": frozenset(
        {
            "system_role",
            "canon",
            "cast_whos_who",
            "outline_list",
            "thread_history",
            "json_schema",
        }
    ),
    "chapter_plan_chat": frozenset(
        {
            "system_role",
            "canon",
            "cast_whos_who",
            "cast_sheet",
            "chapter_row",
            "outline_neighbors",
            "rolling_notes",
            "summaries_tail",
            "scene_beats",
            "thread_history",
        }
    ),
    "chapter_plan_extract": frozenset(
        {
            "system_role",
            "canon",
            "cast_whos_who",
            "cast_sheet",
            "chapter_row",
            "outline_neighbors",
            "rolling_notes",
            "summaries_tail",
            "scene_beats",
            "thread_history",
            "json_schema",
        }
    ),
    "chapter_draft": frozenset(
        {
            "system_role",
            "style",
            "canon",
            "cast_whos_who",
            "cast_sheet",
            "chapter_row",
            "scene_beats",
            "rolling_notes",
            "summaries_tail",
            "draft",
            "thread_history",
        }
    ),
    "chapter_continue": frozenset(
        {
            "system_role",
            "style",
            "canon",
            "cast_whos_who",
            "cast_sheet",
            "chapter_row",
            "scene_beats",
            "rolling_notes",
            "summaries_tail",
            "draft",
            "thread_history",
        }
    ),
    "chapter_revise_chat": frozenset(
        {
            "system_role",
            "style",
            "canon",
            "cast_whos_who",
            "cast_sheet",
            "chapter_row",
            "scene_beats",
            "rolling_notes",
            "summaries_tail",
            "draft",
            "thread_history",
        }
    ),
    "chapter_revise": frozenset(
        {
            "system_role",
            "style",
            "canon",
            "cast_whos_who",
            "cast_sheet",
            "chapter_row",
            "scene_beats",
            "rolling_notes",
            "summaries_tail",
            "draft",
            "thread_history",
        }
    ),
    "continuity_chat": frozenset(
        {
            "system_role",
            "canon",
            "rolling_notes",
            "summaries_tail",
            "thread_history",
        }
    ),
    "continuity_notes_extract": frozenset(
        {
            "system_role",
            "canon",
            "rolling_notes",
            "summaries_tail",
            "thread_history",
            "json_schema",
        }
    ),
    "chapter_summary": frozenset(
        {
            "system_role",
            "official_prose_K",
            "summary_K",
            "chapter_row",
            "json_schema",
        }
    ),
}

EXCLUDES_ASSERT: dict[str, frozenset[str]] = {
    "intake_chat": frozenset(
        {"draft", "outline_list", "scene_beats", "cast_sheet", "rolling_notes", "summaries_tail"}
    ),
    "intake_extract": frozenset(
        {"draft", "outline_list", "scene_beats", "cast_sheet", "rolling_notes", "summaries_tail"}
    ),
    "cast_chat": frozenset(
        {"draft", "outline_list", "scene_beats", "rolling_notes", "summaries_tail"}
    ),
    "cast_extract": frozenset(
        {"draft", "outline_list", "scene_beats", "rolling_notes", "summaries_tail"}
    ),
    "outline_chat": frozenset(
        {"draft", "scene_beats", "cast_sheet", "rolling_notes", "summaries_tail"}
    ),
    "outline_extract": frozenset(
        {"draft", "scene_beats", "cast_sheet", "rolling_notes", "summaries_tail"}
    ),
    "chapter_plan_chat": frozenset({"draft", "official_prose_K", "outline_list"}),
    "chapter_plan_extract": frozenset({"draft", "official_prose_K", "outline_list"}),
    "chapter_draft": frozenset({"official_prose_K", "outline_list"}),
    "chapter_continue": frozenset({"official_prose_K", "outline_list"}),
    "chapter_revise": frozenset({"official_prose_K", "outline_list"}),
    "chapter_revise_chat": frozenset({"official_prose_K", "outline_list"}),
    "continuity_chat": frozenset({"draft", "official_prose_K", "outline_list", "cast_sheet", "scene_beats"}),
    "continuity_notes_extract": frozenset(
        {"draft", "official_prose_K", "outline_list", "cast_sheet", "scene_beats"}
    ),
    "chapter_summary": frozenset(
        {"thread_history", "draft", "scene_beats", "cast_sheet", "outline_list", "cast_whos_who"}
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
        snap = db.get_canon_snapshot()
        if snap:
            source = snap
        else:
            source = canon
    else:
        source = canon
    keys = [
        "working_title",
        "logline",
        "genre",
        "tone",
        "pov",
        "tense",
        "rating",
        "setting",
        "must_haves",
        "hard_nos",
        "themes",
        "ending_intention",
        "comps",
    ]
    lines = []
    for k in keys:
        v = source.get(k)
        if v:
            lines.append(f"- {k}: {v}")
    return "\n".join(lines) or "(no canon yet)"


def _intake_snapshot(db: StoryDB) -> str:
    # Current fields even if Save canon not pressed
    return _canon_text(db, prefer_snapshot=False)


def _whos_who(db: StoryDB) -> str:
    lines = []
    for ch in db.list_characters():
        name = ch.get("name") or "Untitled"
        role = ch.get("role") or ""
        who = ch.get("whos_who") or ""
        lines.append(f"- {name} ({role}): {who}".rstrip(": "))
    return "\n".join(lines) or "(no cast)"


def _sheet(db: StoryDB, character_id: str | None) -> str:
    if not character_id:
        return "(no character selected)"
    ch = db.get_character(character_id)
    if not ch:
        return "(character missing)"
    keys = [
        "name",
        "role",
        "goal",
        "pressure",
        "voice",
        "whos_who",
        "appearance",
        "secret",
        "arc",
        "relationships",
    ]
    lines = [f"- {k}: {ch.get(k) or ''}" for k in keys]
    lines.append(f"- pov_eligible: {bool(ch.get('pov_eligible'))}")
    return "\n".join(lines)


def _outline_list(db: StoryDB) -> str:
    lines = []
    for ch in db.list_chapters():
        lines.append(
            f"- Ch {ch['sort_order']} [{ch['id'][:8]}…] "
            f"title={ch.get('title') or ''} | pov={ch.get('pov_name') or ''} | "
            f"purpose={ch.get('purpose') or ''} | turn={ch.get('turn') or ''}"
        )
    return "\n".join(lines) or "(no chapters)"


def _chapter_row(db: StoryDB, chapter_id: str) -> str:
    ch = db.get_chapter(chapter_id)
    if not ch:
        return "(chapter missing)"
    return (
        f"Ch {ch['sort_order']} id={ch['id']}\n"
        f"title: {ch.get('title') or ''}\n"
        f"pov: {ch.get('pov_name') or ''}\n"
        f"purpose: {ch.get('purpose') or ''}\n"
        f"turn: {ch.get('turn') or ''}\n"
        f"hook: {ch.get('hook') or ''}\n"
        f"subplot_tags: {ch.get('subplot_tags') or ''}"
    )


def _neighbors(db: StoryDB, chapter_id: str) -> str:
    chapters = db.list_chapters()
    idx = next((i for i, c in enumerate(chapters) if c["id"] == chapter_id), None)
    if idx is None:
        return "(none)"
    parts = []
    if idx > 0:
        p = chapters[idx - 1]
        parts.append(
            f"N-1 Ch {p['sort_order']}: {p.get('title') or ''} | "
            f"{p.get('purpose') or ''} | {p.get('turn') or ''}"
        )
    if idx + 1 < len(chapters):
        n = chapters[idx + 1]
        parts.append(
            f"N+1 Ch {n['sort_order']}: {n.get('title') or ''} | "
            f"{n.get('purpose') or ''} | {n.get('turn') or ''}"
        )
    return "\n".join(parts) or "(no neighbors)"


def _summaries_tail(db: StoryDB, chapter_id: str | None) -> str:
    chapters = db.list_chapters()
    if not chapter_id:
        # last 1–2 saved in outline order
        saved = [c for c in chapters if c.get("has_official")]
        tail = saved[-2:]
    else:
        idx = next((i for i, c in enumerate(chapters) if c["id"] == chapter_id), None)
        if idx is None or idx == 0:
            return "(none — chapter 1 or missing)"
        before = chapters[:idx]
        saved = [c for c in before if c.get("has_official")]
        tail = saved[-2:]
    lines = []
    for c in tail:
        s = db.get_chapter_summary(c["id"])
        lines.append(f"Ch {c['sort_order']} ({c.get('title') or ''}):\n{s or '(empty)'}")
    return "\n\n".join(lines) or "(none)"


def compile_pack(
    db: StoryDB,
    *,
    job_type: str,
    user_message: str,
    scope: str,
    chapter_id: str | None = None,
    character_id: str | None = None,
    summary_chapter_id: str | None = None,
) -> CompiledPack:
    if job_type not in INCLUDES:
        raise ValueError(f"unknown job_type: {job_type}")

    includes = INCLUDES[job_type]
    slices: dict[str, str] = {}
    used: list[str] = []

    include_style = "style" in includes or job_type in PROSE_JOBS
    style_notes = None
    canon = db.get_canon()
    if include_style:
        style_notes = canon.get("style_notes") or canon.get("style_rules")

    sys = system_prompt(job_type, include_style=include_style, style_notes=style_notes)
    slices["system_role"] = truncate_to_tokens(sys, SLICE_CAPS["system_role"])

    if "intake_snapshot" in includes:
        slices["intake_snapshot"] = truncate_to_tokens(
            _intake_snapshot(db), SLICE_CAPS["intake_snapshot"]
        )
    if "canon" in includes:
        slices["canon"] = truncate_to_tokens(_canon_text(db), SLICE_CAPS["canon"])
    if "style" in includes and "style" not in slices:
        slices["style"] = truncate_to_tokens(
            (canon.get("style_notes") or "")[:2000], SLICE_CAPS["style"]
        )
    if "cast_whos_who" in includes:
        slices["cast_whos_who"] = truncate_to_tokens(
            _whos_who(db), SLICE_CAPS["cast_whos_who"]
        )
    if "cast_sheet" in includes:
        # POV character for chapter jobs if no selection
        cid = character_id
        if not cid and chapter_id:
            ch = db.get_chapter(chapter_id)
            if ch and ch.get("pov_name"):
                cid = db.find_character_id_by_name(ch["pov_name"])
        slices["cast_sheet"] = truncate_to_tokens(
            _sheet(db, cid), SLICE_CAPS["cast_sheet"]
        )
    if "outline_list" in includes:
        slices["outline_list"] = truncate_to_tokens(
            _outline_list(db), SLICE_CAPS["outline_list"]
        )
    if "chapter_row" in includes and chapter_id:
        slices["chapter_row"] = truncate_to_tokens(
            _chapter_row(db, chapter_id), SLICE_CAPS["chapter_row"]
        )
    if "outline_neighbors" in includes and chapter_id:
        slices["outline_neighbors"] = truncate_to_tokens(
            _neighbors(db, chapter_id), SLICE_CAPS["outline_neighbors"]
        )
    if "scene_beats" in includes and chapter_id:
        scene = db.get_scene(chapter_id)
        beats = ""
        if scene:
            beats = (
                f"place: {scene.get('place') or ''}\n"
                f"goal: {scene.get('goal') or ''}\n"
                f"obstacle: {scene.get('obstacle') or ''}\n"
                f"pov: {scene.get('pov') or ''}\n"
                f"time: {scene.get('time') or ''}\n"
                f"beats:\n{scene.get('beats') or ''}"
            )
        slices["scene_beats"] = truncate_to_tokens(
            beats or "(empty scene)", SLICE_CAPS["scene_beats"]
        )
    if "rolling_notes" in includes:
        notes = db.get_rolling_notes() or ""
        slices["rolling_notes"] = truncate_keep_end(notes, SLICE_CAPS["rolling_notes"])
    if "summaries_tail" in includes:
        slices["summaries_tail"] = truncate_to_tokens(
            _summaries_tail(db, chapter_id), SLICE_CAPS["summaries_tail"]
        )
    if "draft" in includes and chapter_id:
        draft = db.get_draft(chapter_id) or ""
        # Never omit entirely for revise — fail later if too large
        slices["draft"] = draft
        if estimate_tokens(draft) > SLICE_CAPS["draft"] and job_type == "chapter_revise":
            raise ValueError("draft too large for revise pack")
        if estimate_tokens(draft) > SLICE_CAPS["draft"]:
            slices["draft"] = truncate_keep_end(draft, SLICE_CAPS["draft"])
    if "official_prose_K" in includes:
        kid = summary_chapter_id or chapter_id
        prose = db.get_official_prose(kid) if kid else None
        slices["official_prose_K"] = truncate_to_tokens(
            prose or "(missing official prose)", SLICE_CAPS["official_prose_K"]
        )
    if "summary_K" in includes:
        kid = summary_chapter_id or chapter_id
        s = db.get_chapter_summary(kid) if kid else None
        slices["summary_K"] = truncate_to_tokens(
            s or "(none)", SLICE_CAPS["summary_K"]
        )
    if "json_schema" in includes:
        name = SCHEMA_FOR_JOB.get(job_type, "")
        slices["json_schema"] = f"Return JSON schema: {name}"

    # Assert excludes not present
    banned = EXCLUDES_ASSERT.get(job_type, frozenset())
    leaked = set(slices) & banned
    if leaked:
        raise RuntimeError(f"compiler exclude violation for {job_type}: {leaked}")

    # Build context message from slices (except system + history)
    context_parts = []
    pack_tokens = estimate_tokens(slices["system_role"])
    for key, body in slices.items():
        if key in ("system_role", "thread_history"):
            continue
        used.append(key)
        block = _md_block(key, body)
        context_parts.append(block)
        pack_tokens += estimate_tokens(block)

    # History
    thread = None
    history_msgs: list[dict[str, str]] = []
    if "thread_history" in includes and job_type != "chapter_summary":
        thread = db.get_or_create_thread(scope, chapter_id)
        cap = history_cap(scope)
        history_msgs = db.list_messages(thread["id"], limit=cap)
        used.append("thread_history")

    history_tokens = sum(estimate_tokens(m["content"]) for m in history_msgs)
    draft_tokens = estimate_tokens(slices.get("draft"))
    meter = build_meter(
        pack_tokens=pack_tokens,
        history_tokens=history_tokens,
        job_type=job_type,
        draft_tokens=draft_tokens,
    )

    # Truncate oldest history if over window
    while history_msgs and (
        pack_tokens + sum(estimate_tokens(m["content"]) for m in history_msgs) + meter.reserve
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
        {"role": "assistant", "content": "Understood. I will stay in scope and use this pack."},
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
