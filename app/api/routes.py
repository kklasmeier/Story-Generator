"""Phase 1–2 HTTP routes."""

from __future__ import annotations

import json
import secrets
from typing import Any, Literal, Optional

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from app.ai.compiler import INCLUDES, compile_pack
from app.ai.jobs import (
    SCOPE_FOR_JOB,
    apply_parsed,
    apply_prose_to_draft,
    request_cancel,
    run_chat_job,
    undo_last_apply,
)
from app.db.settings import app_settings
from app.ops_log import ops_log
from app.services.apply_undo import apply_undo_store
from app.services import chapters as chapter_svc
from app.services.sessions import store
from app.services.stories import (
    AuthError,
    NotFoundError,
    ValidationError,
    story_service,
)

router = APIRouter(prefix="/api")

SESSION_HEADER = "X-Session-Token"


def _token(x_session_token: Optional[str]) -> Optional[str]:
    return x_session_token


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, AuthError):
        return HTTPException(status_code=401, detail=str(exc))
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValidationError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="internal error")


class CreateStoryBody(BaseModel):
    password: Optional[str] = None
    password_confirm: Optional[str] = None
    passwordless: bool = False
    list_label: Optional[str] = None


class UnlockBody(BaseModel):
    password: Optional[str] = None


class CopyStoryBody(BaseModel):
    """Duplicate foundation into a new vault; optional prose extras via flags."""

    password: Optional[str] = None
    password_confirm: Optional[str] = None
    passwordless: bool = False
    source_password: Optional[str] = None
    include_continuity_notes: bool = True
    include_drafts: bool = False
    include_official: bool = False
    include_versions: bool = False


class CanonPatch(BaseModel):
    working_title: Optional[str] = None
    list_label: Optional[str] = None
    logline: Optional[str] = None
    tone: Optional[str] = None
    rating: Optional[str] = None


class CharacterPatch(BaseModel):
    name: Optional[str] = None
    nicknames: Optional[str] = None
    role: Optional[str] = None
    personality: Optional[str] = None
    relationships: Optional[str] = None


class ChapterPatch(BaseModel):
    title: Optional[str] = None
    purpose: Optional[str] = None
    summary: Optional[str] = None
    setup: Optional[str] = None


class ReorderBody(BaseModel):
    ordered_ids: list[str] = Field(default_factory=list)


class StubChatBody(BaseModel):
    """Kept for Phase 1 tests — encrypted AI log only, no Ollama."""

    message: str
    job_type: str = "intake_chat"


class ChatJobBody(BaseModel):
    message: str
    job_type: str = "intake_chat"
    chapter_id: Optional[str] = None
    character_id: Optional[str] = None
    beat_id: Optional[str] = None


class ApplyBody(BaseModel):
    job_type: str
    parsed: dict[str, Any]
    chapter_id: Optional[str] = None
    character_id: Optional[str] = None
    beat_id: Optional[str] = None


class ProseApplyBody(BaseModel):
    chapter_id: str
    beat_id: str
    prose: str
    mode: str = "replace"  # replace | append


class BeatPatch(BaseModel):
    label: Optional[str] = None
    brief: Optional[str] = None
    notes: Optional[str] = None
    prose: Optional[str] = None
    summary: Optional[str] = None


class BeatCreateBody(BaseModel):
    label: Optional[str] = None
    brief: Optional[str] = None
    notes: Optional[str] = None
    prose: Optional[str] = None
    summary: Optional[str] = None
    after_beat_id: Optional[str] = None


class NotesBody(BaseModel):
    rolling_notes: str


class EvolutionBody(BaseModel):
    as_of_chapter_id: Optional[str] = None
    as_of_sort_order: Optional[int] = None
    as_of_title: Optional[str] = None
    characters: dict[str, str] = Field(default_factory=dict)


class SummaryBody(BaseModel):
    summary: str


class SettingsBody(BaseModel):
    ollama_base_url: Optional[str] = None
    ollama_model: Optional[str] = None
    tts_base_url: Optional[str] = None
    ollama_think: Optional[bool] = None
    idle_lock_enabled: Optional[bool] = None
    idle_lock_minutes: Optional[int] = None
    draft_self_review: Optional[bool] = None


class ImportChapterBody(BaseModel):
    title: str
    prose: str
    after_sort: Optional[int] = None
    purpose: Optional[str] = None
    summary: Optional[str] = None


# Soft cap for client-chunked TTS snippets (browser SourceBuffer stays healthy).
TTS_TEXT_MAX_CHARS = 12_000


class TtsSpeechBody(BaseModel):
    source: Literal["draft", "official"] = "official"
    chapter_id: str
    beat_id: Optional[str] = None
    voice: Optional[str] = None
    # Full Story: read this chapter and all later Saved chapters (official only).
    from_here: bool = False
    # Optional explicit snippet (client chunks long chapters / "from selection").
    text: Optional[str] = None


# --- Stories ---


@router.get("/stories")
def list_stories(
    include_inactive: bool = Query(False),
) -> dict[str, Any]:
    return {"stories": story_service.list_stories(include_inactive=include_inactive)}


@router.post("/stories", status_code=201)
def create_story(body: CreateStoryBody) -> dict[str, Any]:
    try:
        return story_service.create_story(
            body.password,
            body.password_confirm,
            passwordless=bool(body.passwordless),
            list_label=body.list_label,
        )
    except (ValidationError, AuthError, NotFoundError) as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/unlock")
def unlock_story(story_id: str, body: UnlockBody) -> dict[str, Any]:
    try:
        session = story_service.unlock(story_id, body.password)
        until = session.seconds_until_lock
        return {
            "id": story_id,
            "session_token": session.token,
            "unlocked": True,
            "seconds_until_lock": None if until == float("inf") else int(until),
        }
    except (ValidationError, AuthError, NotFoundError) as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/copy", status_code=201)
def copy_story(
    story_id: str,
    body: CopyStoryBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    """Copy Intake/Cast/Outline (+ scenes) into a new encrypted story vault."""
    try:
        return story_service.copy_foundation(
            story_id,
            password=body.password,
            password_confirm=body.password_confirm,
            passwordless=bool(body.passwordless),
            source_password=body.source_password,
            session_token=_token(x_session_token),
            include_continuity_notes=bool(body.include_continuity_notes),
            include_drafts=bool(body.include_drafts),
            include_official=bool(body.include_official),
            include_versions=bool(body.include_versions),
        )
    except (ValidationError, AuthError, NotFoundError) as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/lock")
def lock_story(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    story_service.lock(story_id, _token(x_session_token))
    return {"id": story_id, "unlocked": False}


@router.delete("/stories/{story_id}")
def soft_delete_story(story_id: str) -> dict[str, Any]:
    try:
        story_service.soft_delete(story_id)
        return {"id": story_id, "active": False}
    except (NotFoundError, AuthError) as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/reactivate")
def reactivate_story(story_id: str) -> dict[str, Any]:
    try:
        story_service.reactivate(story_id)
        return {"id": story_id, "active": True}
    except NotFoundError as exc:
        raise _http(exc) from exc


@router.get("/stories/{story_id}/backup-hint")
def backup_hint(story_id: str) -> dict[str, Any]:
    try:
        return story_service.backup_hint(story_id)
    except NotFoundError as exc:
        raise _http(exc) from exc


@router.get("/stories/{story_id}/session")
def session_status(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    return story_service.session_status(story_id, _token(x_session_token))


@router.post("/stories/{story_id}/touch")
def touch_session(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        until = session.seconds_until_lock
        return {
            "unlocked": True,
            "seconds_until_lock": None if until == float("inf") else int(until),
            "needs_warning": session.needs_warning,
        }
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/stay-unlocked")
def stay_unlocked(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    return touch_session(story_id, x_session_token)


# --- Canon ---


@router.get("/stories/{story_id}/canon")
def get_canon(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return session.db.get_canon()
    except AuthError as exc:
        raise _http(exc) from exc


@router.put("/stories/{story_id}/canon")
def put_canon(
    story_id: str,
    body: CanonPatch,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        patch = body.model_dump(exclude_unset=True)
        result = session.db.update_canon(patch)
        story_service.sync_passwordless_list_label(story_id, result)
        ops_log(event="canon", msg="canon_saved", story_id=story_id, ok=True)
        return result
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/canon/save")
def save_canon(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return session.db.save_canon_snapshot()
    except AuthError as exc:
        raise _http(exc) from exc


# --- Cast ---


@router.get("/stories/{story_id}/characters")
def list_characters(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return {"characters": session.db.list_characters()}
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/characters", status_code=201)
def create_character(
    story_id: str,
    body: CharacterPatch | None = None,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        data = body.model_dump(exclude_unset=True) if body else {}
        result = session.db.create_character(data)
        ops_log(event="cast", msg="character_saved", story_id=story_id, ok=True)
        return result
    except AuthError as exc:
        raise _http(exc) from exc


@router.put("/stories/{story_id}/characters/{character_id}")
def update_character(
    story_id: str,
    character_id: str,
    body: CharacterPatch,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        result = session.db.update_character(
            character_id, body.model_dump(exclude_unset=True)
        )
        if result is None:
            raise HTTPException(status_code=404, detail="character not found")
        ops_log(event="cast", msg="character_saved", story_id=story_id, ok=True)
        return result
    except AuthError as exc:
        raise _http(exc) from exc


@router.delete("/stories/{story_id}/characters/{character_id}")
def delete_character(
    story_id: str,
    character_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        ok = session.db.delete_character(character_id)
        if not ok:
            raise HTTPException(status_code=404, detail="character not found")
        return {"id": character_id, "deleted": True}
    except AuthError as exc:
        raise _http(exc) from exc


# --- Outline ---


@router.get("/stories/{story_id}/chapters")
def list_chapters(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return {"chapters": session.db.list_chapters()}
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/chapters", status_code=201)
def create_chapter(
    story_id: str,
    body: ChapterPatch | None = None,
    after_sort: Optional[int] = Query(None),
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        data = body.model_dump(exclude_unset=True) if body else {}
        result = session.db.create_chapter(data, after_sort=after_sort)
        ops_log(event="outline", msg="chapter_saved", story_id=story_id, ok=True)
        return result
    except AuthError as exc:
        raise _http(exc) from exc


@router.put("/stories/{story_id}/chapters/{chapter_id}")
def update_chapter(
    story_id: str,
    chapter_id: str,
    body: ChapterPatch,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        result = session.db.update_chapter(
            chapter_id, body.model_dump(exclude_unset=True)
        )
        if result is None:
            raise HTTPException(status_code=404, detail="chapter not found")
        ops_log(event="outline", msg="chapter_saved", story_id=story_id, ok=True)
        return result
    except AuthError as exc:
        raise _http(exc) from exc


@router.delete("/stories/{story_id}/chapters/{chapter_id}")
def delete_chapter(
    story_id: str,
    chapter_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        ok = session.db.delete_chapter(chapter_id)
        if not ok:
            raise HTTPException(status_code=404, detail="chapter not found")
        return {"id": chapter_id, "deleted": True}
    except ValueError as exc:
        if str(exc) == "chapter_has_writing":
            raise HTTPException(
                status_code=409,
                detail="Cannot delete a chapter that has writing begun (segment prose or Saved manuscript).",
            ) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/chapters/reorder")
def reorder_chapters(
    story_id: str,
    body: ReorderBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        chapters = session.db.reorder_chapters(body.ordered_ids)
        return {"chapters": chapters}
    except AuthError as exc:
        raise _http(exc) from exc


# --- Chat / AI (Phase 2) ---


@router.post("/stories/{story_id}/stub-chat")
def stub_chat(
    story_id: str,
    body: StubChatBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    """Phase 1 test helper — encrypted AI log only; no Ollama."""
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        reply = "(stub) AI is not wired in Phase 1."
        iid = session.db.record_stub_ai_interaction(
            job_type=body.job_type,
            request_text=body.message,
            response_text=reply,
        )
        ops_log(
            event="stub_job",
            msg="stub_job",
            story_id=story_id,
            job_type=body.job_type,
            ok=True,
            latency_ms=1,
        )
        return {"id": iid, "reply": reply, "stub": True}
    except AuthError as exc:
        raise _http(exc) from exc


@router.get("/stories/{story_id}/chat/{scope}")
def get_chat(
    story_id: str,
    scope: str,
    chapter_id: Optional[str] = Query(None),
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        thread = session.db.get_or_create_thread(scope, chapter_id)
        messages = session.db.list_messages(thread["id"], limit=50)
        return {"thread": thread, "messages": messages}
    except AuthError as exc:
        raise _http(exc) from exc


@router.delete("/stories/{story_id}/chat/{scope}")
def clear_chat(
    story_id: str,
    scope: str,
    chapter_id: Optional[str] = Query(None),
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        thread = session.db.get_or_create_thread(scope, chapter_id)
        n = session.db.clear_messages(thread["id"])
        return {"cleared": n, "thread_id": thread["id"]}
    except AuthError as exc:
        raise _http(exc) from exc


class HandoffBody(BaseModel):
    from_scope: str
    to_scope: str
    from_chapter_id: Optional[str] = None
    to_chapter_id: Optional[str] = None


@router.post("/stories/{story_id}/chat/handoff")
def handoff_chat(
    story_id: str,
    body: HandoffBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return session.db.handoff_chat(
            from_scope=body.from_scope,
            to_scope=body.to_scope,
            from_chapter_id=body.from_chapter_id,
            to_chapter_id=body.to_chapter_id,
        )
    except AuthError as exc:
        raise _http(exc) from exc


@router.get("/stories/{story_id}/ai/meter")
def ai_meter_preview(
    story_id: str,
    job_type: str = Query("intake_chat"),
    chapter_id: Optional[str] = None,
    character_id: Optional[str] = None,
    beat_id: Optional[str] = None,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    """Compile the current pack for this scope and return the context meter (no Ollama call)."""
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
    except AuthError as exc:
        raise _http(exc) from exc
    if job_type not in INCLUDES:
        raise HTTPException(status_code=400, detail=f"unknown job_type: {job_type}")
    scope = SCOPE_FOR_JOB.get(job_type, "intake")
    try:
        pack = compile_pack(
            session.db,
            job_type=job_type,
            user_message="",
            scope=scope,
            chapter_id=chapter_id,
            character_id=character_id,
            beat_id=beat_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"compile_failed: {exc}") from exc
    return {
        "meter": pack.meter,
        "slices": pack.slices_used,
        "job_type": job_type,
        "scope": scope,
    }


@router.post("/stories/{story_id}/ai/chat")
async def ai_chat_stream(
    story_id: str,
    body: ChatJobBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
):
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
    except AuthError as exc:
        raise _http(exc) from exc

    job_id = secrets.token_urlsafe(12)

    async def gen():
        yield f"data: {json.dumps({'event': 'job', 'job_id': job_id})}\n\n"
        async for item in run_chat_job(
            session.db,
            job_type=body.job_type,
            message=body.message,
            story_id=story_id,
            chapter_id=body.chapter_id,
            character_id=body.character_id,
            beat_id=body.beat_id,
            job_id=job_id,
        ):
            # Forward each Ollama token/status immediately (no full-buffer)
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/stories/{story_id}/ai/stop")
def ai_stop(
    story_id: str,
    job_id: str = Query(...),
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        story_service.require_session(story_id, _token(x_session_token))
    except AuthError as exc:
        raise _http(exc) from exc
    request_cancel(job_id)
    return {"stopped": True, "job_id": job_id}


@router.post("/stories/{story_id}/ai/apply")
def ai_apply(
    story_id: str,
    body: ApplyBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        result = apply_parsed(
            session.db,
            story_id=story_id,
            job_type=body.job_type,
            parsed=body.parsed,
            character_id=body.character_id,
            chapter_id=body.chapter_id,
            beat_id=body.beat_id,
        )
        if body.job_type == "intake_extract":
            try:
                story_service.sync_passwordless_list_label(
                    story_id, session.db.get_canon()
                )
            except Exception:
                pass
        return {"ok": True, "undo_available": True, **result}
    except AuthError as exc:
        raise _http(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/stories/{story_id}/ai/apply-prose")
def ai_apply_prose(
    story_id: str,
    body: ProseApplyBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        if body.mode == "replace":
            chapter_svc.checkpoint_working_if_nonempty(session.db, body.chapter_id)
        result = apply_prose_to_draft(
            session.db,
            story_id=story_id,
            chapter_id=body.chapter_id,
            beat_id=body.beat_id,
            prose=body.prose,
            mode=body.mode,
        )
        return {"ok": True, "undo_available": True, "result": result}
    except AuthError as exc:
        raise _http(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/stories/{story_id}/ai/undo")
def ai_undo(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        result = undo_last_apply(session.db, story_id)
        return {"ok": True, **result}
    except AuthError as exc:
        raise _http(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/stories/{story_id}/ai/dismiss-undo")
def dismiss_undo(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        story_service.require_session(story_id, _token(x_session_token))
    except AuthError as exc:
        raise _http(exc) from exc
    apply_undo_store.dismiss(story_id)
    return {"ok": True}


@router.get("/stories/{story_id}/ai-log")
def ai_log(
    story_id: str,
    thread_id: Optional[str] = Query(None),
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return {"interactions": session.db.list_ai_interactions(thread_id=thread_id)}
    except AuthError as exc:
        raise _http(exc) from exc


# --- Beats / working chapter / continuity ---


@router.get("/stories/{story_id}/chapters/{chapter_id}/beats")
def list_beats(
    story_id: str,
    chapter_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        if session.db.get_chapter(chapter_id) is None:
            raise HTTPException(status_code=404, detail="chapter not found")
        return {"beats": session.db.list_beats(chapter_id)}
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/chapters/{chapter_id}/beats", status_code=201)
def create_beat(
    story_id: str,
    chapter_id: str,
    body: BeatCreateBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        after_sort = None
        if body.after_beat_id:
            prev = session.db.get_beat(body.after_beat_id)
            if prev and prev.get("chapter_id") == chapter_id:
                after_sort = prev["sort_order"]
        return session.db.create_beat(
            chapter_id,
            body.model_dump(exclude_unset=True, exclude={"after_beat_id"}),
            after_sort=after_sort,
        )
    except AuthError as exc:
        raise _http(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/stories/{story_id}/chapters/{chapter_id}/beats/{beat_id}")
def put_beat(
    story_id: str,
    chapter_id: str,
    beat_id: str,
    body: BeatPatch,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        beat = session.db.get_beat(beat_id)
        if beat is None or beat.get("chapter_id") != chapter_id:
            raise HTTPException(status_code=404, detail="beat not found")
        result = session.db.update_beat(beat_id, body.model_dump(exclude_unset=True))
        return result  # type: ignore[return-value]
    except AuthError as exc:
        raise _http(exc) from exc


@router.delete("/stories/{story_id}/chapters/{chapter_id}/beats/{beat_id}")
def delete_beat(
    story_id: str,
    chapter_id: str,
    beat_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        beat = session.db.get_beat(beat_id)
        if beat is None or beat.get("chapter_id") != chapter_id:
            raise HTTPException(status_code=404, detail="beat not found")
        session.db.delete_beat(beat_id)
        return {"ok": True}
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/chapters/{chapter_id}/beats/reorder")
def reorder_beats(
    story_id: str,
    chapter_id: str,
    body: ReorderBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return {"beats": session.db.reorder_beats(chapter_id, body.ordered_ids)}
    except AuthError as exc:
        raise _http(exc) from exc


@router.get("/stories/{story_id}/chapters/{chapter_id}/working")
def get_working_chapter(
    story_id: str,
    chapter_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        if session.db.get_chapter(chapter_id) is None:
            raise HTTPException(status_code=404, detail="chapter not found")
        prose = session.db.assemble_working_prose(chapter_id)
        return {
            "chapter_id": chapter_id,
            "prose": prose,
            "word_count": len(prose.split()) if prose.strip() else 0,
            "beats": session.db.list_beats(chapter_id),
        }
    except AuthError as exc:
        raise _http(exc) from exc


@router.get("/stories/{story_id}/continuity")
def get_continuity(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return session.db.get_continuity()
    except AuthError as exc:
        raise _http(exc) from exc


@router.put("/stories/{story_id}/continuity/notes")
def put_notes(
    story_id: str,
    body: NotesBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return session.db.set_rolling_notes(body.rolling_notes)
    except AuthError as exc:
        raise _http(exc) from exc


@router.put("/stories/{story_id}/continuity/evolution")
def put_evolution(
    story_id: str,
    body: EvolutionBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return session.db.set_character_evolution(body.model_dump())
    except AuthError as exc:
        raise _http(exc) from exc


# --- Manuscript / Save chapter / Versions (Phase 3) ---


@router.get("/stories/{story_id}/manuscript")
def get_manuscript(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return {"chapters": chapter_svc.manuscript(session.db)}
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/chapters/{chapter_id}/save")
async def save_chapter(
    story_id: str,
    chapter_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return await chapter_svc.save_chapter(
            session.db, story_id=story_id, chapter_id=chapter_id
        )
    except AuthError as exc:
        raise _http(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/stories/{story_id}/chapters/{chapter_id}/summary")
def put_chapter_summary(
    story_id: str,
    chapter_id: str,
    body: SummaryBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    """Hand-edit a Continuity per-chapter summary (autosave from UI)."""
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        ch = session.db.get_chapter(chapter_id)
        if ch is None:
            raise HTTPException(status_code=404, detail="chapter not found")
        return session.db.set_chapter_summary(chapter_id, body.summary)
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/chapters/{chapter_id}/summary/regenerate")
async def regenerate_summary(
    story_id: str,
    chapter_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return await chapter_svc.regenerate_summary(
            session.db, story_id=story_id, chapter_id=chapter_id
        )
    except AuthError as exc:
        raise _http(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/stories/{story_id}/chapters/{chapter_id}/versions")
def list_versions(
    story_id: str,
    chapter_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return {"versions": chapter_svc.list_versions(session.db, chapter_id)}
    except AuthError as exc:
        raise _http(exc) from exc


@router.get("/stories/{story_id}/chapters/{chapter_id}/versions/{version_id}")
def get_version(
    story_id: str,
    chapter_id: str,
    version_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        ver = chapter_svc.get_version(session.db, chapter_id, version_id)
        if ver is None:
            raise HTTPException(status_code=404, detail="version not found")
        return ver
    except AuthError as exc:
        raise _http(exc) from exc


@router.post("/stories/{story_id}/chapters/{chapter_id}/versions/{version_id}/restore")
def restore_version(
    story_id: str,
    chapter_id: str,
    version_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return chapter_svc.restore_version(session.db, chapter_id, version_id)
    except AuthError as exc:
        raise _http(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/stories/{story_id}/manuscript/import", status_code=201)
async def import_manuscript_chapter(
    story_id: str,
    body: ImportChapterBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        imported = chapter_svc.import_chapter(
            session.db,
            title=body.title,
            prose=body.prose,
            after_sort=body.after_sort,
            purpose=body.purpose,
            summary=body.summary,
        )
        # Queue summary (same as Save chapter)
        chapter_id = imported["chapter"]["id"]
        try:
            summary = await chapter_svc.regenerate_summary(
                session.db, story_id=story_id, chapter_id=chapter_id
            )
            imported["summary"] = summary
        except Exception:
            imported["summary"] = {"ok": False, "error_code": "summary_failed"}
        return imported
    except AuthError as exc:
        raise _http(exc) from exc


# --- Settings ---


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    return app_settings.get()


@router.put("/settings")
def put_settings(body: SettingsBody) -> dict[str, Any]:
    return app_settings.save(
        ollama_base_url=body.ollama_base_url,
        ollama_model=body.ollama_model,
        tts_base_url=body.tts_base_url,
        ollama_think=body.ollama_think,
        idle_lock_enabled=body.idle_lock_enabled,
        idle_lock_minutes=body.idle_lock_minutes,
        draft_self_review=body.draft_self_review,
    )


@router.post("/stories/{story_id}/tts/speech")
async def tts_speech(
    story_id: str,
    body: TtsSpeechBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> StreamingResponse:
    """Proxy decrypted text to Kokoro as a streaming MP3 (start playback ASAP). Never logs text."""
    import time

    from app.ai.tts_client import TtsError, client_from_settings

    try:
        session = story_service.require_session(story_id, _token(x_session_token))
    except AuthError as exc:
        raise _http(exc) from exc

    ch = session.db.get_chapter(body.chapter_id)
    if ch is None:
        raise HTTPException(status_code=404, detail="chapter not found")

    if body.text is not None:
        text = body.text.strip()
        if len(text) > TTS_TEXT_MAX_CHARS:
            raise HTTPException(
                status_code=400,
                detail=f"TTS snippet too long (max {TTS_TEXT_MAX_CHARS} characters)",
            )
    elif body.from_here and body.source == "official":
        parts: list[str] = []
        start_order = int(ch.get("sort_order") or 0)
        for row in session.db.list_chapters():
            if int(row.get("sort_order") or 0) < start_order:
                continue
            if not row.get("has_official"):
                continue
            prose = (session.db.get_official_prose(row["id"]) or "").strip()
            if not prose:
                continue
            title = (row.get("title") or "").strip() or f"Chapter {row['sort_order']}"
            parts.append(f"Chapter {row['sort_order']}: {title}\n\n{prose}")
        text = "\n\n\n".join(parts).strip()
    elif body.source == "draft" and body.beat_id:
        # Write segments: read this beat only (not the whole working chapter).
        beat = session.db.get_beat(body.beat_id)
        if beat is None or beat.get("chapter_id") != body.chapter_id:
            raise HTTPException(status_code=404, detail="beat not found")
        text = (beat.get("prose") or "").strip()
    elif body.source == "draft":
        text = (session.db.assemble_working_prose(body.chapter_id) or "").strip()
    else:
        text = (session.db.get_official_prose(body.chapter_id) or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="nothing to read aloud")

    settings = app_settings.get()
    client = client_from_settings(settings)
    t0 = time.monotonic()

    # Pull first chunk before headers so the browser gets a real 502 on connect failure
    try:
        stream = client.speech_stream(text, voice=body.voice)
        first_chunk = await stream.__anext__()
    except StopAsyncIteration:
        raise HTTPException(status_code=502, detail="Kokoro returned empty audio") from None
    except TtsError as exc:
        ops_log(
            event="tts",
            msg="tts_failed",
            story_id=story_id,
            chapter_id=body.chapter_id,
            ok=False,
            error_code=exc.code,
            http_status=exc.http_status,
            latency_ms=int((time.monotonic() - t0) * 1000),
        )
        raise HTTPException(
            status_code=502,
            detail=(
                f"Can't reach Kokoro at {settings.get('tts_base_url')}. "
                "Is the PC TTS container running?"
                if exc.code in ("unreachable", "timeout")
                else str(exc.detail or exc.code)
            ),
        ) from exc

    async def gen_from_first():
        ops_log(
            event="tts",
            msg="tts_stream_start",
            story_id=story_id,
            chapter_id=body.chapter_id,
            ok=True,
            latency_ms=int((time.monotonic() - t0) * 1000),
        )
        yield first_chunk
        try:
            async for chunk in stream:
                yield chunk
            ops_log(
                event="tts",
                msg="tts_stream_done",
                story_id=story_id,
                chapter_id=body.chapter_id,
                ok=True,
                latency_ms=int((time.monotonic() - t0) * 1000),
            )
        except TtsError as exc:
            ops_log(
                event="tts",
                msg="tts_failed",
                story_id=story_id,
                chapter_id=body.chapter_id,
                ok=False,
                error_code=exc.code,
                http_status=exc.http_status,
                latency_ms=int((time.monotonic() - t0) * 1000),
            )

    return StreamingResponse(
        gen_from_first(),
        media_type="audio/mpeg",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Content-Disposition": "inline; filename=speech.mp3",
        },
    )


@router.get("/stories/{story_id}/export.md")
def export_markdown(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> Response:
    """Download official manuscript as Markdown. Explicit user action; plaintext."""
    from app.services import export as export_svc

    try:
        session = story_service.require_session(story_id, _token(x_session_token))
    except AuthError as exc:
        raise _http(exc) from exc

    body, filename = export_svc.build_markdown(session.db)
    ops_log(event="export", msg="export_md", story_id=story_id, ok=True)
    return Response(
        content=body.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/stories/{story_id}/export.txt")
def export_plaintext(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> Response:
    """Download official manuscript as plain text. Explicit user action; plaintext."""
    from app.services import export as export_svc

    try:
        session = story_service.require_session(story_id, _token(x_session_token))
    except AuthError as exc:
        raise _http(exc) from exc

    body, filename = export_svc.build_plaintext(session.db)
    ops_log(event="export", msg="export_txt", story_id=story_id, ok=True)
    return Response(
        content=body.encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/stories/{story_id}/export.pdf")
def export_pdf(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> Response:
    """Download official manuscript as PDF. Explicit user action; plaintext leaves the vault."""
    from app.services import export as export_svc

    try:
        session = story_service.require_session(story_id, _token(x_session_token))
    except AuthError as exc:
        raise _http(exc) from exc

    try:
        data, filename = export_svc.build_pdf(session.db)
    except Exception as exc:
        ops_log(
            event="export",
            msg="export_pdf_failed",
            story_id=story_id,
            ok=False,
            error_code=type(exc).__name__,
        )
        raise HTTPException(status_code=500, detail=f"PDF export failed: {exc}") from exc
    ops_log(event="export", msg="export_pdf", story_id=story_id, ok=True)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ollama")
async def health_ollama() -> dict[str, Any]:
    from app.ai.ollama_client import OllamaClient

    s = app_settings.get()
    c = OllamaClient(base_url=s["ollama_base_url"], model=s["ollama_model"])
    ok = await c.ping()
    return {
        "ok": ok,
        "ollama_base_url": s["ollama_base_url"],
        "ollama_model": s["ollama_model"],
    }


@router.get("/ollama/models")
async def ollama_models(
    base_url: Optional[str] = Query(None, description="Override Ollama base URL"),
) -> dict[str, Any]:
    """List models installed on the Ollama host (for Settings dropdown)."""
    from app.ai.ollama_client import OllamaClient, OllamaError

    s = app_settings.get()
    url = (base_url or "").strip() or s["ollama_base_url"]
    c = OllamaClient(base_url=url, model=s["ollama_model"])
    try:
        models = await c.list_models()
        return {
            "ok": True,
            "ollama_base_url": url,
            "models": models,
            "ollama_model": s["ollama_model"],
        }
    except OllamaError as exc:
        return {
            "ok": False,
            "ollama_base_url": url,
            "models": [],
            "ollama_model": s["ollama_model"],
            "error": exc.code,
        }


@router.get("/health/tts")
async def health_tts() -> dict[str, Any]:
    from app.ai.tts_client import client_from_settings

    s = app_settings.get()
    c = client_from_settings(s)
    ok = await c.ping()
    return {"ok": ok, "tts_base_url": s["tts_base_url"]}

