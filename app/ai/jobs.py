"""Job runner: compile → Ollama stream → persist chat/ai_log → extract/apply."""

from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator

from app.ai.budgets import JSON_JOBS, sampling_options
from app.ai.compiler import compile_pack
from app.ai.continuity_names import enrich_continuity_new_characters
from app.ai.json_extract import (
    RETRY_USER,
    ExtractError,
    repair_json_text,
    validate_job_json,
)
from app.ai.ollama_client import OllamaClient, OllamaError
from app.ai.prompts import SCHEMA_FOR_JOB
from app.db.settings import app_settings
from app.db.story import StoryDB
from app.ops_log import ops_log
from app.services.apply_undo import ApplySnapshot, apply_undo_store

_cancel: dict[str, asyncio.Event] = {}

CAST_FIELD_KEYS = (
    "name",
    "nicknames",
    "role",
    "personality",
    "relationships",
)

BEAT_BRIEF_RICH_RETRY = (
    "Your BeatPlan JSON was valid but the briefs are too thin (mostly one short sentence). "
    "Return the SAME beats again as BeatPlan JSON, but expand EVERY brief so it includes "
    "all concrete details from our conversation (who/where/doing, props, emotional turns, "
    "constraints, must-include moments). Prefer multi-line or bulleted brief text. "
    "Do not collapse detail into a vague one-liner. notes stay optional Keep-going only."
)


def _beat_plan_briefs_too_thin(parsed: dict[str, Any] | None) -> bool:
    """True when most briefs look like one-liners (Apply would lose chat detail)."""
    if not parsed or not isinstance(parsed, dict):
        return False
    beats = parsed.get("beats") or []
    if not beats:
        return False
    thin = 0
    for b in beats:
        if not isinstance(b, dict):
            thin += 1
            continue
        brief = (b.get("brief") or "").strip()
        # Rich briefs usually have length and/or structure.
        if len(brief) < 120 and "\n" not in brief and brief.count(".") <= 1:
            thin += 1
    return thin >= max(1, (len(beats) + 1) // 2)


SCOPE_FOR_JOB = {
    "intake_chat": "intake",
    "intake_extract": "intake",
    "cast_chat": "cast",
    "cast_extract": "cast",
    "outline_chat": "outline",
    "outline_extract": "outline",
    "beat_plan_chat": "chapter",
    "beat_plan_extract": "chapter",
    "write_segment_chat": "chapter",
    "write_segment": "chapter",
    "write_segment_continue": "chapter",
    "write_segment_revise": "chapter",
    "write_segment_review": "chapter",
    "write_selection_rewrite": "chapter",
    "segment_summary": "chapter",
    "continuity_update": "continuity",
    "refresh_chapter_summary": "outline",
}

PROSE_PERSIST_USER = frozenset(
    {
        "write_segment",
        "write_segment_continue",
        "write_segment_revise",
        "write_segment_review",
    }
)


def request_cancel(job_id: str) -> None:
    ev = _cancel.get(job_id)
    if ev:
        ev.set()


def _client() -> OllamaClient:
    s = app_settings.get()
    return OllamaClient(base_url=s["ollama_base_url"], model=s["ollama_model"])


async def run_chat_job(
    db: StoryDB,
    *,
    job_type: str,
    message: str,
    story_id: str,
    chapter_id: str | None = None,
    character_id: str | None = None,
    beat_id: str | None = None,
    job_id: str | None = None,
    persist_chat: bool = True,
) -> AsyncIterator[dict[str, Any]]:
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
            beat_id=beat_id,
            summary_chapter_id=chapter_id
            if job_type in ("continuity_update", "refresh_chapter_summary")
            else None,
        )
    except Exception as exc:
        yield {
            "event": "error",
            "error_code": "compile_failed",
            "detail": str(exc)[:120],
        }
        return

    yield {"event": "meter", "meter": pack.meter, "slices": pack.slices_used}

    thread_id = pack.thread_id
    if persist_chat and thread_id and job_type.endswith("_chat"):
        db.add_message(thread_id, "user", message)
    elif persist_chat and thread_id and job_type in PROSE_PERSIST_USER:
        # Write jobs intentionally do not load plan history; still optional log of instruction
        # Spec: Write segment has no chat history in pack. Do not persist to chapter thread
        # so plan chat stays clean. Selection rewrite also no persist.
        pass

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
            st = {
                "event": "status",
                "phase": ev.meta.get("phase"),
                "ttft_ms": ev.meta.get("ttft_ms"),
            }
            if ev.meta.get("detail"):
                st["detail"] = ev.meta.get("detail")
            yield st
        elif ev.kind == "token":
            yield {"event": "token", "text": ev.text}
        elif ev.kind == "error":
            error_code = ev.meta.get("error_code")
            yield {
                "event": "error",
                "error_code": error_code,
                **{k: v for k, v in ev.meta.items() if k != "error_code"},
            }
            break
        elif ev.kind == "done":
            full_text = ev.text
            meta = ev.meta
            ok = True

    parsed = None
    if ok and job_type in JSON_JOBS:
        yield {"event": "status", "phase": "applying"}
        try:
            parsed = validate_job_json(job_type, full_text)
        except ExtractError:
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

        # Beat-plan: valid JSON with one-liner briefs still loses writer detail — one enrich pass.
        if (
            ok
            and parsed is not None
            and job_type == "beat_plan_extract"
            and _beat_plan_briefs_too_thin(parsed)
        ):
            yield {"event": "status", "phase": "applying", "detail": "Enriching beat briefs…"}
            enrich_messages = list(pack.messages) + [
                {"role": "assistant", "content": full_text or json.dumps(parsed)},
                {"role": "user", "content": BEAT_BRIEF_RICH_RETRY},
            ]
            try:
                richer, meta2 = await ollama.chat_once(
                    enrich_messages,
                    job_type=job_type,
                    story_id=story_id,
                    options=options,
                    format_json=True,
                    model=settings["ollama_model"],
                    think=think,
                )
                richer_parsed = validate_job_json(job_type, richer)
                if not _beat_plan_briefs_too_thin(richer_parsed):
                    full_text, parsed, meta = richer, richer_parsed, meta2
                else:
                    # Keep richer attempt even if still borderline (usually longer).
                    full_text, parsed, meta = richer, richer_parsed, meta2
            except (ExtractError, OllamaError):
                pass

    if persist_chat and thread_id and full_text and job_type.endswith("_chat"):
        db.add_message(thread_id, "assistant", full_text)

    extract_card = None
    if job_type in JSON_JOBS and ok and parsed is not None:
        confirm = {
            "intake_extract": "Updated the intake fields from our conversation.",
            "cast_extract": "Updated the cast from our conversation.",
            "outline_extract": "Updated chapter suggestions from our conversation.",
            "beat_plan_extract": "Applied the beat list for this chapter.",
            "segment_summary": "Saved the segment summary for this beat.",
            "continuity_update": "Proposed Continuity updates after Save Chapter.",
            "refresh_chapter_summary": "Refreshed the outline chapter summary from prose.",
        }.get(job_type, "Updated the fields from our conversation.")
        blob = json.dumps(parsed, ensure_ascii=False, indent=2)
        extract_card = {"confirmation": confirm, "json": blob}
        if persist_chat and thread_id and job_type.endswith("_extract"):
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
            "beat_id": beat_id,
        }
        if extract_card is not None:
            done_event["extract_card"] = extract_card
        yield done_event
    elif error_code and error_code not in (
        "unreachable",
        "stopped",
        "timeout",
        "invalid_json",
    ):
        yield {"event": "error", "error_code": error_code}
    elif error_code == "invalid_json":
        yield {
            "event": "error",
            "error_code": "invalid_json",
            "text": full_text[:500],
        }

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
    beat_id: str | None = None,
) -> dict[str, Any]:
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
        ops_log(
            event="apply", msg="canon_saved", story_id=story_id, job_type=job_type, ok=True
        )
        return {"target": "canon", "result": result}

    if job_type == "cast_extract":
        ops = parsed.get("characters")
        if ops is None:
            if not character_id:
                raise ValueError("character_id required")
            ops = [{"op": "update", "character_id": character_id, **parsed}]
        if not isinstance(ops, list) or not ops:
            raise ValueError("characters list required")

        before_list = db.list_characters()
        created_ids: list[str] = []
        applied = []
        for op in ops:
            if not isinstance(op, dict):
                continue
            kind = op.get("op") or "insert"
            fields = {k: op[k] for k in CAST_FIELD_KEYS if k in op}
            if kind == "insert":
                ch = db.create_character(fields)
                created_ids.append(ch["id"])
                applied.append(ch)
                continue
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
        ops_log(
            event="apply",
            msg="character_saved",
            story_id=story_id,
            job_type=job_type,
            ok=True,
        )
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
            if not isinstance(op, dict):
                continue
            kind = (op.get("op") or "insert").strip().lower()
            if kind in ("add", "create", "new", "append", ""):
                kind = "insert"
            if kind in ("edit", "patch", "replace"):
                kind = "update"
            fields = {
                k: op[k] for k in ("title", "purpose", "summary") if k in op
            }
            # Alias leftovers if extract normalize missed them
            if "summary" not in fields:
                for alt in ("chapter_summary", "turn", "hook"):
                    if op.get(alt):
                        fields["summary"] = op[alt]
                        break
            cid = op.get("chapter_id")
            if kind == "update" and cid:
                result = db.update_chapter(cid, fields)
                if result:
                    applied.append(result)
                else:
                    # Stale id → insert instead of silently no-op
                    applied.append(db.create_chapter(fields))
            else:
                # Default / insert (also when "update" lacked chapter_id)
                after = None
                if op.get("after_chapter_id"):
                    prev = db.get_chapter(op["after_chapter_id"])
                    after = prev["sort_order"] if prev else None
                applied.append(db.create_chapter(fields, after_sort=after))
        if not applied:
            raise ValueError(
                "outline apply produced no chapters — need insert ops with title/purpose/summary"
            )
        ops_log(
            event="apply",
            msg="chapter_saved",
            story_id=story_id,
            job_type=job_type,
            ok=True,
        )
        return {"target": "outline", "result": applied}

    if job_type == "beat_plan_extract":
        if not chapter_id:
            raise ValueError("chapter_id required")
        before = db.list_beats(chapter_id)
        apply_undo_store.push(
            ApplySnapshot(
                story_id=story_id,
                target="beats",
                target_id=chapter_id,
                before={"beats": before},
            )
        )
        beats_in = parsed.get("beats") or []
        result = db.replace_beats(chapter_id, beats_in)
        ops_log(
            event="apply",
            msg="beats_saved",
            story_id=story_id,
            job_type=job_type,
            ok=True,
        )
        return {"target": "beats", "result": result}

    if job_type == "segment_summary":
        if not beat_id:
            raise ValueError("beat_id required")
        before = db.get_beat(beat_id) or {}
        apply_undo_store.push(
            ApplySnapshot(
                story_id=story_id,
                target="beat",
                target_id=beat_id,
                before={"summary": before.get("summary") or ""},
            )
        )
        summary = parsed.get("summary") or ""
        result = db.update_beat(beat_id, {"summary": summary})
        return {"target": "beat_summary", "result": result}

    if job_type == "continuity_update":
        parsed = enrich_continuity_new_characters(db, chapter_id, parsed)
        before_notes = db.get_rolling_notes() or ""
        before_evo = db.get_character_evolution()
        created_ids: list[str] = []

        notes = (parsed.get("rolling_notes") or "").strip()
        mode = (parsed.get("mode") or "replace").strip().lower()
        if mode == "append" and before_notes:
            notes = before_notes.rstrip() + "\n\n" + notes if notes else before_notes
        elif not notes and before_notes:
            # Never wipe accumulated notes with an empty model reply.
            notes = before_notes
        elif (
            before_notes
            and notes
            and len(notes) < max(80, int(len(before_notes) * 0.5))
        ):
            # Model returned a thin rewrite — keep prior facts and append the delta.
            notes = before_notes.rstrip() + "\n\n" + notes
        db.set_rolling_notes(notes)

        # Introduce people named in this chapter who are not on Cast yet.
        for item in parsed.get("new_characters") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            if db.find_character_id_by_name(name):
                continue
            fields = {k: item[k] for k in CAST_FIELD_KEYS if k in item and item[k]}
            fields["name"] = name
            first_met = str(item.get("first_met") or "").strip()
            if first_met:
                rel = str(fields.get("relationships") or "").strip()
                intro = f"First met: {first_met}"
                fields["relationships"] = f"{rel}\n{intro}".strip() if rel else intro
            ch_new = db.create_character(fields)
            created_ids.append(ch_new["id"])

        cast = db.list_characters()
        cast_ids = {c["id"] for c in cast}
        before_chars = before_evo.get("characters") or {}
        if not isinstance(before_chars, dict):
            before_chars = {}
        # Carry forward prior evolution for every current cast member.
        evo_map: dict[str, str] = {
            c["id"]: str(before_chars.get(c["id"]) or "") for c in cast
        }
        for item in parsed.get("character_evolution") or []:
            if not isinstance(item, dict):
                continue
            cid = item.get("character_id")
            if cid and cid not in cast_ids:
                cid = None  # hallucinated / stale id — try name
            if not cid and item.get("name"):
                cid = db.find_character_id_by_name(str(item.get("name") or ""))
            if not cid or cid not in cast_ids:
                continue
            text = item.get("evolution")
            if text is None:
                continue
            text = str(text)
            # Empty string from the model should not erase a prior snapshot.
            if text.strip() or not evo_map.get(cid):
                evo_map[cid] = text
        # Seed evolution for newly created cast from first_met when model omitted them.
        name_to_first = {}
        for item in parsed.get("new_characters") or []:
            if isinstance(item, dict) and item.get("name"):
                name_to_first[str(item["name"]).strip().lower()] = str(
                    item.get("first_met") or ""
                ).strip()
        for c in cast:
            if c["id"] in created_ids and not (evo_map.get(c["id"]) or "").strip():
                seed = name_to_first.get((c.get("name") or "").strip().lower(), "")
                if seed:
                    evo_map[c["id"]] = f"Newly introduced. {seed}"
        ch = db.get_chapter(chapter_id) if chapter_id else None
        evo_payload = {
            "as_of_chapter_id": chapter_id,
            "as_of_sort_order": (ch or {}).get("sort_order"),
            "as_of_title": (ch or {}).get("title"),
            "characters": evo_map,
        }
        evo = db.set_character_evolution(evo_payload)
        apply_undo_store.push(
            ApplySnapshot(
                story_id=story_id,
                target="continuity",
                target_id=None,
                before={
                    "rolling_notes": before_notes,
                    "character_evolution": before_evo,
                    "created_ids": created_ids,
                },
            )
        )
        ops_log(
            event="apply",
            msg="continuity_saved",
            story_id=story_id,
            job_type=job_type,
            ok=True,
        )
        return {
            "target": "continuity",
            "result": {
                "rolling_notes": notes,
                "character_evolution": evo,
                "created_ids": created_ids,
            },
            "created_ids": created_ids,
        }

    if job_type == "refresh_chapter_summary":
        if not chapter_id:
            raise ValueError("chapter_id required")
        before = db.get_chapter(chapter_id) or {}
        apply_undo_store.push(
            ApplySnapshot(
                story_id=story_id,
                target="chapter_summary",
                target_id=chapter_id,
                before={"summary": before.get("summary") or ""},
            )
        )
        summary = parsed.get("summary") or ""
        result = db.update_chapter(chapter_id, {"summary": summary})
        return {"target": "chapter_summary", "result": result}

    raise ValueError(f"cannot apply job_type={job_type}")


def apply_prose_to_beat(
    db: StoryDB,
    *,
    story_id: str,
    beat_id: str,
    prose: str,
    mode: str = "replace",
) -> dict[str, Any]:
    beat = db.get_beat(beat_id)
    if beat is None:
        raise ValueError("beat not found")
    before = beat.get("prose") or ""
    apply_undo_store.push(
        ApplySnapshot(
            story_id=story_id,
            target="beat_prose",
            target_id=beat_id,
            before={"prose": before},
        )
    )
    if mode == "append" and before:
        # Blank line between existing prose and continuation (fresh paragraph).
        prose = before.rstrip("\n") + "\n\n" + (prose or "").lstrip("\n")
    result = db.update_beat(beat_id, {"prose": prose})
    return {"beat": result, "prose": prose}


# Back-compat name used by routes during cutover
def apply_prose_to_draft(
    db: StoryDB,
    *,
    story_id: str,
    chapter_id: str,
    prose: str,
    mode: str = "replace",
    beat_id: str | None = None,
) -> dict[str, Any]:
    if not beat_id:
        raise ValueError("beat_id required for segment prose apply")
    return apply_prose_to_beat(
        db, story_id=story_id, beat_id=beat_id, prose=prose, mode=mode
    )


def undo_last_apply(db: StoryDB, story_id: str) -> dict[str, Any]:
    snap = apply_undo_store.pop(story_id)
    if snap is None:
        raise ValueError("nothing to undo")
    if snap.target == "canon":
        return {"target": "canon", "result": db.update_canon(snap.before)}
    if snap.target == "cast":
        for cid in snap.before.get("created_ids") or []:
            db.delete_character(cid)
        for ch in snap.before.get("characters") or []:
            cid = ch.get("id")
            if not cid:
                continue
            db.update_character(
                cid,
                {k: ch.get(k) for k in CAST_FIELD_KEYS},
            )
        return {"target": "cast", "result": db.list_characters()}
    if snap.target == "beats" and snap.target_id:
        db.replace_beats(snap.target_id, snap.before.get("beats") or [])
        return {"target": "beats", "result": db.list_beats(snap.target_id)}
    if snap.target == "beat" and snap.target_id:
        return {
            "target": "beat",
            "result": db.update_beat(snap.target_id, snap.before),
        }
    if snap.target == "beat_prose" and snap.target_id:
        return {
            "target": "beat_prose",
            "result": db.update_beat(
                snap.target_id, {"prose": snap.before.get("prose") or ""}
            ),
        }
    if snap.target == "continuity":
        for cid in snap.before.get("created_ids") or []:
            try:
                db.delete_character(cid)
            except Exception:
                pass
        db.set_rolling_notes(snap.before.get("rolling_notes") or "")
        evo = snap.before.get("character_evolution") or {}
        db.set_character_evolution(evo)
        return {"target": "continuity", "result": db.get_continuity()}
    if snap.target == "chapter_summary" and snap.target_id:
        return {
            "target": "chapter_summary",
            "result": db.update_chapter(
                snap.target_id, {"summary": snap.before.get("summary") or ""}
            ),
        }
    if snap.target == "outline":
        for ch in snap.before.get("chapters") or []:
            if ch.get("id"):
                db.update_chapter(
                    ch["id"],
                    {
                        k: ch.get(k)
                        for k in ("title", "purpose", "summary")
                    },
                )
        return {"target": "outline", "result": db.list_chapters()}
    raise ValueError(f"unknown undo target {snap.target}")
