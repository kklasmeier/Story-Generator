"""Job runner: compile → Ollama stream → persist chat/ai_log → extract/apply."""

from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator, Optional

from app import config
from app.ai.budgets import JSON_JOBS, sampling_options
from app.ai.compiler import compile_pack
from app.ai.json_extract import (
    RETRY_USER,
    ExtractError,
    repair_json_text,
    validate_job_json,
)
from app.ai.ollama_client import OllamaClient, OllamaError, StreamEvent, client as default_client
from app.ai.prompts import SCHEMA_FOR_JOB
from app.db.settings import app_settings
from app.db.story import StoryDB
from app.ops_log import ops_log
from app.services.apply_undo import ApplySnapshot, apply_undo_store

# Active cancel flags: job_id -> Event
_cancel: dict[str, asyncio.Event] = {}


def request_cancel(job_id: str) -> None:
    ev = _cancel.get(job_id)
    if ev:
        ev.set()


def _client() -> OllamaClient:
    s = app_settings.get()
    return OllamaClient(base_url=s["ollama_base_url"], model=s["ollama_model"])


SCOPE_FOR_JOB = {
    "intake_chat": "intake",
    "intake_extract": "intake",
    "cast_chat": "cast",
    "cast_extract": "cast",
    "outline_chat": "outline",
    "outline_extract": "outline",
    "chapter_plan_chat": "chapter",
    "chapter_plan_extract": "chapter",
    "chapter_draft": "chapter",
    "chapter_continue": "chapter",
    "chapter_revise_chat": "chapter",
    "chapter_revise": "chapter",
    "continuity_chat": "continuity",
    "continuity_notes_extract": "continuity",
    "chapter_summary": "continuity",
}


async def run_chat_job(
    db: StoryDB,
    *,
    job_type: str,
    message: str,
    story_id: str,
    chapter_id: str | None = None,
    character_id: str | None = None,
    job_id: str | None = None,
    persist_chat: bool = True,
) -> AsyncIterator[dict[str, Any]]:
    """
    Yield SSE-friendly dicts:
      {event, phase?, text?, meter?, error_code?, ...}
    """
    scope = SCOPE_FOR_JOB.get(job_type, "intake")
    cancel = asyncio.Event()
    if job_id:
        _cancel[job_id] = cancel

    try:
        pack = compile_pack(
            db,
            job_type=job_type,
            user_message=message,
            scope=scope,
            chapter_id=chapter_id,
            character_id=character_id,
            summary_chapter_id=chapter_id if job_type == "chapter_summary" else None,
        )
    except Exception as exc:
        yield {"event": "error", "error_code": "compile_failed", "detail": str(exc)[:120]}
        return

    yield {"event": "meter", "meter": pack.meter, "slices": pack.slices_used}

    thread_id = pack.thread_id
    # Persist user turns for conversational jobs only — extract prompts stay out of chat
    if persist_chat and thread_id and job_type.endswith("_chat"):
        db.add_message(thread_id, "user", message)
    elif persist_chat and thread_id and job_type in (
        "chapter_draft",
        "chapter_continue",
        "chapter_revise",
    ):
        db.add_message(thread_id, "user", message)

    ollama = _client()
    options = sampling_options(job_type)
    format_json = job_type in JSON_JOBS
    settings = app_settings.get()
    think = bool(settings.get("ollama_think"))

    full_text = ""
    meta: dict[str, Any] = {}
    ok = False
    error_code = None

    async for ev in ollama.chat_stream(
        pack.messages,
        job_type=job_type,
        story_id=story_id,
        options=options,
        format_json=format_json,
        model=settings["ollama_model"],
        think=think,
        cancel_event=cancel,
    ):
        if ev.kind == "status":
            yield {
                "event": "status",
                "phase": ev.meta.get("phase"),
                "ttft_ms": ev.meta.get("ttft_ms"),
            }
        elif ev.kind == "token":
            yield {"event": "token", "text": ev.text}
        elif ev.kind == "error":
            error_code = ev.meta.get("error_code")
            yield {"event": "error", "error_code": error_code, **{k: v for k, v in ev.meta.items() if k != "error_code"}}
            break
        elif ev.kind == "done":
            full_text = ev.text
            meta = ev.meta
            ok = True

    # JSON validate → retry → repair for extract jobs
    parsed = None
    if ok and job_type in JSON_JOBS:
        yield {"event": "status", "phase": "applying"}
        try:
            parsed = validate_job_json(job_type, full_text)
        except ExtractError:
            # retry once
            retry_messages = list(pack.messages) + [
                {"role": "assistant", "content": full_text or "(invalid)"},
                {"role": "user", "content": RETRY_USER},
            ]
            try:
                full_text, meta = await ollama.chat_once(
                    retry_messages,
                    job_type=job_type,
                    story_id=story_id,
                    options=options,
                    format_json=True,
                    model=settings["ollama_model"],
                    think=think,
                )
                parsed = validate_job_json(job_type, full_text)
            except (ExtractError, OllamaError):
                repaired = repair_json_text(full_text)
                if repaired:
                    try:
                        parsed = validate_job_json(job_type, repaired)
                        full_text = repaired
                    except ExtractError:
                        parsed = None
                        error_code = "invalid_json"
                        ok = False
                else:
                    parsed = None
                    error_code = "invalid_json"
                    ok = False

    # Persist assistant chat + ai_interaction (encrypted)
    if persist_chat and thread_id and full_text and job_type.endswith("_chat"):
        db.add_message(thread_id, "assistant", full_text)

    # For extract jobs: confirmation + pretty JSON (UI collapses the JSON block)
    extract_card = None
    if job_type in JSON_JOBS and ok and parsed is not None:
        confirm = {
            "intake_extract": "Updated the intake fields from our conversation.",
            "cast_extract": "Updated the cast from our conversation.",
            "outline_extract": "Updated chapter suggestions from our conversation.",
            "chapter_plan_extract": "Applied the plan to the scene card and beats.",
            "continuity_notes_extract": "Updated rolling notes from our conversation.",
        }.get(job_type, "Updated the fields from our conversation.")
        blob = json.dumps(parsed, ensure_ascii=False, indent=2)
        extract_card = {"confirmation": confirm, "json": blob}
        if persist_chat and thread_id:
            db.add_message(
                thread_id,
                "assistant",
                f"{confirm}\n\n<<<EXTRACT_JSON>>>\n{blob}\n<<<END_EXTRACT_JSON>>>",
            )

    request_payload = json.dumps(
        {"job_type": job_type, "messages": pack.messages, "options": options},
        ensure_ascii=False,
    )
    db.record_ai_interaction(
        job_type=job_type,
        model=settings["ollama_model"],
        request_payload=request_payload,
        response_text=full_text or "",
        ok=ok,
        thread_id=thread_id,
        chapter_id=chapter_id,
        latency_ms=meta.get("latency_ms"),
        ttft_ms=meta.get("ttft_ms"),
        prompt_tokens=meta.get("prompt_tokens"),
        completion_tokens=meta.get("completion_tokens"),
        error_code=error_code,
        options=options,
    )

    if ok:
        done_event: dict[str, Any] = {
            "event": "done",
            "text": full_text,
            "parsed": parsed,
            "schema": SCHEMA_FOR_JOB.get(job_type),
            "meter": pack.meter,
            "thread_id": thread_id,
            "eval_tps": meta.get("eval_tps"),
            "prompt_tps": meta.get("prompt_tps"),
            "prompt_tokens": meta.get("prompt_tokens"),
            "completion_tokens": meta.get("completion_tokens"),
            "load_duration_ms": meta.get("load_duration_ms"),
            "num_ctx": meta.get("num_ctx") or options.get("num_ctx"),
            "num_batch": meta.get("num_batch") or options.get("num_batch"),
            "think": meta.get("think"),
            "ctx_changed": meta.get("ctx_changed"),
        }
        if extract_card is not None:
            done_event["extract_card"] = extract_card
        yield done_event
    elif error_code and error_code not in ("unreachable", "stopped", "timeout", "invalid_json"):
        yield {"event": "error", "error_code": error_code}
    elif error_code == "invalid_json":
        yield {"event": "error", "error_code": "invalid_json", "text": full_text[:500]}

    if job_id:
        _cancel.pop(job_id, None)


def apply_parsed(
    db: StoryDB,
    *,
    story_id: str,
    job_type: str,
    parsed: dict[str, Any],
    character_id: str | None = None,
    chapter_id: str | None = None,
) -> dict[str, Any]:
    """Apply validated JSON to fields; stash undo snapshot."""
    if job_type == "intake_extract":
        before = db.get_canon()
        apply_undo_store.push(
            ApplySnapshot(
                story_id=story_id,
                target="canon",
                target_id=None,
                before={k: before.get(k) for k in parsed.keys()},
            )
        )
        result = db.update_canon(parsed)
        ops_log(event="apply", msg="canon_saved", story_id=story_id, job_type=job_type, ok=True)
        return {"target": "canon", "result": result}

    if job_type == "cast_extract":
        # CastPatch: characters[] with insert/update (legacy single sheet normalized upstream)
        ops = parsed.get("characters")
        if ops is None:
            # Extremely old clients: flat sheet + selected id
            if not character_id:
                raise ValueError("character_id required")
            ops = [{"op": "update", "character_id": character_id, **parsed}]
        if not isinstance(ops, list) or not ops:
            raise ValueError("characters list required")

        field_keys = (
            "name",
            "role",
            "goal",
            "pressure",
            "voice",
            "pov_eligible",
            "whos_who",
            "appearance",
            "secret",
            "arc",
            "relationships",
        )
        before_list = db.list_characters()
        created_ids: list[str] = []
        applied = []
        for op in ops:
            if not isinstance(op, dict):
                continue
            kind = op.get("op") or "insert"
            fields = {k: op[k] for k in field_keys if k in op}
            if kind == "insert":
                ch = db.create_character(fields)
                created_ids.append(ch["id"])
                applied.append(ch)
                continue
            # update — resolve id: explicit → selected → name match → create
            cid = op.get("character_id") or character_id
            if not cid and op.get("name"):
                cid = db.find_character_id_by_name(str(op.get("name") or ""))
            if not cid:
                ch = db.create_character(fields)
                created_ids.append(ch["id"])
                applied.append(ch)
            else:
                result = db.update_character(cid, fields)
                if result:
                    applied.append(result)
                else:
                    ch = db.create_character(fields)
                    created_ids.append(ch["id"])
                    applied.append(ch)

        apply_undo_store.push(
            ApplySnapshot(
                story_id=story_id,
                target="cast",
                target_id=None,
                before={"characters": before_list, "created_ids": created_ids},
            )
        )
        ops_log(event="apply", msg="character_saved", story_id=story_id, job_type=job_type, ok=True)
        return {
            "target": "cast",
            "result": applied,
            "created_ids": created_ids,
            "selected_id": (applied[0]["id"] if applied else None),
        }

    if job_type == "outline_extract":
        chapters_before = db.list_chapters()
        apply_undo_store.push(
            ApplySnapshot(
                story_id=story_id,
                target="outline",
                target_id=None,
                before={"chapters": chapters_before},
            )
        )
        applied = []
        for op in parsed.get("chapters") or []:
            kind = op.get("op")
            fields = {
                k: op[k]
                for k in ("title", "purpose", "turn", "hook", "subplot_tags")
                if k in op
            }
            if "pov" in op:
                fields["pov_name"] = op["pov"]
            if kind == "insert":
                after = None
                if op.get("after_chapter_id"):
                    prev = db.get_chapter(op["after_chapter_id"])
                    after = prev["sort_order"] if prev else None
                applied.append(db.create_chapter(fields, after_sort=after))
            elif kind == "update" and op.get("chapter_id"):
                applied.append(db.update_chapter(op["chapter_id"], fields))
        ops_log(event="apply", msg="chapter_saved", story_id=story_id, job_type=job_type, ok=True)
        return {"target": "outline", "result": applied}

    if job_type == "chapter_plan_extract":
        if not chapter_id:
            raise ValueError("chapter_id required")
        before = db.get_scene(chapter_id) or {}
        beats = parsed.get("beats") or []
        if isinstance(beats, list):
            beats_md = "\n".join(f"- {b}" for b in beats)
        else:
            beats_md = str(beats)
        patch = {
            "place": parsed.get("place"),
            "goal": parsed.get("goal"),
            "obstacle": parsed.get("obstacle"),
            "pov": parsed.get("pov"),
            "time": parsed.get("time"),
            "beats": beats_md,
        }
        apply_undo_store.push(
            ApplySnapshot(
                story_id=story_id,
                target="scene",
                target_id=chapter_id,
                before={k: before.get(k) for k in patch.keys()},
            )
        )
        result = db.update_scene(chapter_id, patch)
        ops_log(event="apply", msg="chapter_saved", story_id=story_id, job_type=job_type, ok=True)
        return {"target": "scene", "result": result}

    if job_type == "continuity_notes_extract":
        before_notes = db.get_rolling_notes() or ""
        apply_undo_store.push(
            ApplySnapshot(
                story_id=story_id,
                target="rolling_notes",
                target_id=None,
                before={"rolling_notes": before_notes},
            )
        )
        notes = parsed.get("rolling_notes") or ""
        mode = parsed.get("mode") or "replace"
        if mode == "append" and before_notes:
            notes = before_notes.rstrip() + "\n" + notes
        result = db.set_rolling_notes(notes)
        ops_log(event="apply", msg="canon_saved", story_id=story_id, job_type=job_type, ok=True)
        return {"target": "rolling_notes", "result": result}

    if job_type == "chapter_summary":
        if not chapter_id:
            raise ValueError("chapter_id required")
        bullets = parsed.get("summary_bullets") or []
        summary = "\n".join(f"- {b}" for b in bullets)
        before = db.get_chapter_summary(chapter_id) or ""
        apply_undo_store.push(
            ApplySnapshot(
                story_id=story_id,
                target="summary",
                target_id=chapter_id,
                before={"summary": before},
            )
        )
        result = db.set_chapter_summary(chapter_id, summary)
        delta = parsed.get("rolling_notes_delta")
        return {
            "target": "summary",
            "result": result,
            "rolling_notes_delta": delta,
        }

    raise ValueError(f"cannot apply job_type={job_type}")


def apply_prose_to_draft(
    db: StoryDB, *, story_id: str, chapter_id: str, prose: str, mode: str = "replace"
) -> dict[str, Any]:
    before = db.get_draft(chapter_id) or ""
    apply_undo_store.push(
        ApplySnapshot(
            story_id=story_id,
            target="draft",
            target_id=chapter_id,
            before={"prose": before},
        )
    )
    if mode == "append" and before:
        prose = before + prose
    return db.set_draft(chapter_id, prose)


def undo_last_apply(db: StoryDB, story_id: str) -> dict[str, Any]:
    snap = apply_undo_store.pop(story_id)
    if snap is None:
        raise ValueError("nothing to undo")
    if snap.target == "canon":
        return {"target": "canon", "result": db.update_canon(snap.before)}
    if snap.target == "character" and snap.target_id:
        return {
            "target": "character",
            "result": db.update_character(snap.target_id, snap.before),
        }
    if snap.target == "cast":
        for cid in snap.before.get("created_ids") or []:
            db.delete_character(cid)
        field_keys = (
            "name",
            "role",
            "goal",
            "pressure",
            "voice",
            "pov_eligible",
            "whos_who",
            "appearance",
            "secret",
            "arc",
            "relationships",
        )
        for ch in snap.before.get("characters") or []:
            cid = ch.get("id")
            if not cid:
                continue
            db.update_character(
                cid,
                {k: ch.get(k) for k in field_keys},
            )
        return {"target": "cast", "result": db.list_characters()}
    if snap.target == "scene" and snap.target_id:
        return {
            "target": "scene",
            "result": db.update_scene(snap.target_id, snap.before),
        }
    if snap.target == "rolling_notes":
        return {
            "target": "rolling_notes",
            "result": db.set_rolling_notes(snap.before.get("rolling_notes") or ""),
        }
    if snap.target == "summary" and snap.target_id:
        return {
            "target": "summary",
            "result": db.set_chapter_summary(
                snap.target_id, snap.before.get("summary") or ""
            ),
        }
    if snap.target == "draft" and snap.target_id:
        return {
            "target": "draft",
            "result": db.set_draft(snap.target_id, snap.before.get("prose") or ""),
        }
    if snap.target == "outline":
        # Best-effort: outline undo restores field values on existing ids only
        for ch in snap.before.get("chapters") or []:
            if ch.get("id"):
                db.update_chapter(
                    ch["id"],
                    {
                        k: ch.get(k)
                        for k in (
                            "title",
                            "pov_name",
                            "purpose",
                            "turn",
                            "hook",
                            "subplot_tags",
                        )
                    },
                )
        return {"target": "outline", "result": db.list_chapters()}
    raise ValueError(f"unknown undo target {snap.target}")
