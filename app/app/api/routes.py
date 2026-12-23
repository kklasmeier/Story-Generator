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


class UnlockBody(BaseModel):
    password: Optional[str] = None


class CanonPatch(BaseModel):
    working_title: Optional[str] = None
    list_label: Optional[str] = None
    logline: Optional[str] = None
    genre: Optional[str] = None
    tone: Optional[str] = None
    pov: Optional[str] = None
    tense: Optional[str] = None
    rating: Optional[str] = None
    setting: Optional[str] = None
    must_haves: Optional[str] = None
    hard_nos: Optional[str] = None
    themes: Optional[str] = None
    ending_intention: Optional[str] = None
    comps: Optional[str] = None
    style_notes: Optional[str] = None
    style_rules: Optional[str] = None


class CharacterPatch(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    goal: Optional[str] = None
    pressure: Optional[str] = None
    voice: Optional[str] = None
    pov_eligible: Optional[bool] = None
    whos_who: Optional[str] = None
    appearance: Optional[str] = None
    secret: Optional[str] = None
    arc: Optional[str] = None
    relationships: Optional[str] = None


class ChapterPatch(BaseModel):
    title: Optional[str] = None
    pov_name: Optional[str] = None
    purpose: Optional[str] = None
    turn: Optional[str] = None
    hook: Optional[str] = None
    subplot_tags: Optional[str] = None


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


class ApplyBody(BaseModel):
    job_type: str
    parsed: dict[str, Any]
    chapter_id: Optional[str] = None
    character_id: Optional[str] = None


class ProseApplyBody(BaseModel):
    chapter_id: str
    prose: str
    mode: str = "replace"  # replace | append


class ScenePatch(BaseModel):
    place: Optional[str] = None
    goal: Optional[str] = None
    obstacle: Optional[str] = None
    pov: Optional[str] = None
    time: Optional[str] = None
    beats: Optional[str] = None


class DraftBody(BaseModel):
    prose: str


class NotesBody(BaseModel):
    rolling_notes: str


class SummaryBody(BaseModel):
    summary: str


class SettingsBody(BaseModel):
    ollama_base_url: Optional[str] = None
    ollama_model: Optional[str] = None
    tts_base_url: Optional[str] = None
    ollama_think: Optional[bool] = None
    idle_lock_enabled: Optional[bool] = None
    idle_lock_minutes: Optional[int] = None


class ImportChapterBody(BaseModel):
    title: str
    prose: str
    after_sort: Optional[int] = None
    pov_name: Optional[str] = None
    purpose: Optional[str] = None
    turn: Optional[str] = None


class TtsSpeechBody(BaseModel):
    source: Literal["draft", "official"] = "official"
    chapter_id: str
    voice: Optional[str] = None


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
        )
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
        # Checkpoint non-empty draft before AI overwrite (replace mode)
        if body.mode == "replace":
            chapter_svc.checkpoint_draft_if_nonempty(session.db, body.chapter_id)
        result = apply_prose_to_draft(
            session.db,
            story_id=story_id,
            chapter_id=body.chapter_id,
            prose=body.prose,
            mode=body.mode,
        )
        return {"ok": True, "undo_available": True, "result": result}
    except AuthError as exc:
        raise _http(exc) from exc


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


# --- Scene / draft / continuity ---


@router.get("/stories/{story_id}/chapters/{chapter_id}/scene")
def get_scene(
    story_id: str,
    chapter_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        scene = session.db.get_scene(chapter_id)
        if scene is None:
            raise HTTPException(status_code=404, detail="scene not found")
        return scene
    except AuthError as exc:
        raise _http(exc) from exc


@router.put("/stories/{story_id}/chapters/{chapter_id}/scene")
def put_scene(
    story_id: str,
    chapter_id: str,
    body: ScenePatch,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        result = session.db.update_scene(
            chapter_id, body.model_dump(exclude_unset=True)
        )
        if result is None:
            raise HTTPException(status_code=404, detail="scene not found")
        return result
    except AuthError as exc:
        raise _http(exc) from exc


@router.get("/stories/{story_id}/chapters/{chapter_id}/draft")
def get_draft(
    story_id: str,
    chapter_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return {"prose": session.db.get_draft(chapter_id) or ""}
    except AuthError as exc:
        raise _http(exc) from exc


@router.put("/stories/{story_id}/chapters/{chapter_id}/draft")
def put_draft(
    story_id: str,
    chapter_id: str,
    body: DraftBody,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        return session.db.set_draft(chapter_id, body.prose)
    except AuthError as exc:
        raise _http(exc) from exc


@router.get("/stories/{story_id}/continuity")
def get_continuity(
    story_id: str,
    x_session_token: Optional[str] = Header(None, alias=SESSION_HEADER),
) -> dict[str, Any]:
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
        summaries = []
        for ch in session.db.list_chapters():
            if ch.get("has_official"):
                summaries.append(
                    {
                        "chapter_id": ch["id"],
                        "sort_order": ch["sort_order"],
                        "title": ch.get("title"),
                        "summary": session.db.get_chapter_summary(ch["id"]),
                    }
                )
        return {
            "rolling_notes": session.db.get_rolling_notes() or "",
            "summaries": summaries,
        }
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
            pov_name=body.pov_name,
            purpose=body.purpose,
            turn=body.turn,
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

    if body.source == "draft":
        prose = session.db.get_draft(body.chapter_id) or ""
    else:
        prose = session.db.get_official_prose(body.chapter_id) or ""
    text = prose.strip()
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
    try:
        session = story_service.require_session(story_id, _token(x_session_token))
    except AuthError as exc:
        raise _http(exc) from exc

    canon = session.db.get_canon()
    title = (canon.get("working_title") or "story").strip() or "story"
    chapters = chapter_svc.manuscript(session.db)
    parts = [f"# {title}", ""]
    for ch in chapters:
        heading = f"## Chapter {ch['sort_order']}: {ch.get('title') or 'Untitled'}"
        parts.append(heading)
        parts.append("")
        if ch.get("gap") or not ch.get("prose"):
            parts.append("*(Not drafted)*")
        else:
            parts.append(ch["prose"].rstrip())
        parts.append("")
    body = "\n".join(parts).rstrip() + "\n"
    safe = "".join(c if c.isalnum() or c in "-_ " else "" for c in title).strip() or "story"
    filename = f"{safe.replace(' ', '_')}.md"
    ops_log(event="export", msg="export_md", story_id=story_id, ok=True)
    return Response(
        content=body.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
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


@router.get("/health/tts")
async def health_tts() -> dict[str, Any]:
    from app.ai.tts_client import client_from_settings

    s = app_settings.get()
    c = client_from_settings(s)
    ok = await c.ping()
    return {"ok": ok, "tts_base_url": s["tts_base_url"]}

