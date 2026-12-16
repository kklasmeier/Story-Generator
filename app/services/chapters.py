"""Chapter workspace: versions, Save chapter, import (Phase 3)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.ai.jobs import run_chat_job
from app.db.story import StoryDB
from app.ops_log import ops_log


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _next_version_num(db: StoryDB, chapter_id: str) -> int:
    row = db._conn.execute(
        "SELECT COALESCE(MAX(version_num), 0) FROM chapter_versions WHERE chapter_id = ?",
        (chapter_id,),
    ).fetchone()
    return int(row[0]) + 1


def add_version(
    db: StoryDB,
    chapter_id: str,
    prose: str,
    *,
    kind: str,
) -> dict[str, Any]:
    vid = str(uuid.uuid4())
    now = _utcnow()
    vnum = _next_version_num(db, chapter_id)
    blob = db._enc(prose or "", "chapter_versions", "prose_enc", vid)
    db._conn.execute(
        """
        INSERT INTO chapter_versions(
            id, chapter_id, version_num, kind, prose_enc, created_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (vid, chapter_id, vnum, kind, blob, now),
    )
    db._conn.commit()
    return {
        "id": vid,
        "chapter_id": chapter_id,
        "version_num": vnum,
        "kind": kind,
        "created_at": now,
        "prose": prose or "",
    }


def list_versions(db: StoryDB, chapter_id: str) -> list[dict[str, Any]]:
    rows = db._conn.execute(
        """
        SELECT id, chapter_id, version_num, kind, created_at, prose_enc
        FROM chapter_versions
        WHERE chapter_id = ?
        ORDER BY version_num DESC
        """,
        (chapter_id,),
    ).fetchall()
    out = []
    for row in rows:
        vid = row["id"]
        out.append(
            {
                "id": vid,
                "chapter_id": row["chapter_id"],
                "version_num": row["version_num"],
                "kind": row["kind"],
                "created_at": row["created_at"],
                "prose": db._dec(
                    row["prose_enc"], "chapter_versions", "prose_enc", vid
                )
                or "",
            }
        )
    return out


def get_version(db: StoryDB, chapter_id: str, version_id: str) -> Optional[dict[str, Any]]:
    row = db._conn.execute(
        """
        SELECT id, chapter_id, version_num, kind, created_at, prose_enc
        FROM chapter_versions
        WHERE id = ? AND chapter_id = ?
        """,
        (version_id, chapter_id),
    ).fetchone()
    if row is None:
        return None
    vid = row["id"]
    return {
        "id": vid,
        "chapter_id": row["chapter_id"],
        "version_num": row["version_num"],
        "kind": row["kind"],
        "created_at": row["created_at"],
        "prose": db._dec(row["prose_enc"], "chapter_versions", "prose_enc", vid) or "",
    }


def checkpoint_draft_if_nonempty(db: StoryDB, chapter_id: str) -> Optional[dict[str, Any]]:
    draft = db.get_draft(chapter_id) or ""
    if not draft.strip():
        return None
    return add_version(db, chapter_id, draft, kind="draft_checkpoint")


def restore_version(db: StoryDB, chapter_id: str, version_id: str) -> dict[str, Any]:
    ver = get_version(db, chapter_id, version_id)
    if ver is None:
        raise ValueError("version not found")
    checkpoint_draft_if_nonempty(db, chapter_id)
    result = db.set_draft(chapter_id, ver["prose"])
    ops_log(
        event="version",
        msg="chapter_saved",
        story_id=db.story_id,
        chapter_id=chapter_id,
        ok=True,
    )
    return {"draft": result, "restored_from": ver["id"]}


def write_official(db: StoryDB, chapter_id: str, prose: str) -> dict[str, Any]:
    """Promote prose to official + Official version snapshot."""
    now = _utcnow()
    version = add_version(db, chapter_id, prose, kind="official")
    blob = db._enc(prose, "chapter_official", "prose_enc", chapter_id)
    db._conn.execute(
        """
        INSERT INTO chapter_official(chapter_id, prose_enc, saved_at, version_id)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(chapter_id) DO UPDATE SET
            prose_enc=excluded.prose_enc,
            saved_at=excluded.saved_at,
            version_id=excluded.version_id
        """,
        (chapter_id, blob, now, version["id"]),
    )
    db._conn.execute(
        "UPDATE chapters SET has_official = 1, updated_at = ? WHERE id = ?",
        (now, chapter_id),
    )
    db._conn.commit()
    return {"saved_at": now, "version_id": version["id"], "has_official": True}


async def save_chapter(
    db: StoryDB,
    *,
    story_id: str,
    chapter_id: str,
    run_summary: bool = True,
) -> dict[str, Any]:
    """
    Save chapter orchestration:
    1. Official snapshot + chapter_official + has_official
    2. chapter_summary job → chapter_summaries
    3. Optional rolling_notes_delta for Apply
    """
    ch = db.get_chapter(chapter_id)
    if ch is None:
        raise ValueError("chapter not found")
    prose = db.get_draft(chapter_id) or ""
    if not prose.strip():
        raise ValueError("draft is empty")

    official = write_official(db, chapter_id, prose)
    ops_log(
        event="save_chapter",
        msg="chapter_saved",
        story_id=story_id,
        chapter_id=chapter_id,
        ok=True,
    )

    summary_result = None
    rolling_notes_delta = None
    if run_summary:
        parsed = None
        text = ""
        async for item in run_chat_job(
            db,
            job_type="chapter_summary",
            message=(
                "Summarize this chapter’s official prose as JSON ChapterSummaryResult "
                "(summary_bullets + optional rolling_notes_delta)."
            ),
            story_id=story_id,
            chapter_id=chapter_id,
            persist_chat=False,
        ):
            if item.get("event") == "done":
                parsed = item.get("parsed")
                text = item.get("text") or ""
            if item.get("event") == "error":
                # Soft-fail summary — official still saved
                summary_result = {
                    "ok": False,
                    "error_code": item.get("error_code"),
                }
        if parsed and "summary_bullets" in parsed:
            bullets = parsed.get("summary_bullets") or []
            summary = "\n".join(f"- {b}" for b in bullets)
            summary_result = db.set_chapter_summary(chapter_id, summary)
            summary_result["ok"] = True
            rolling_notes_delta = parsed.get("rolling_notes_delta")
        elif summary_result is None:
            summary_result = {"ok": False, "error_code": "invalid_json", "raw_len": len(text)}

    return {
        "chapter_id": chapter_id,
        "official": official,
        "summary": summary_result,
        "rolling_notes_delta": rolling_notes_delta,
    }


async def regenerate_summary(
    db: StoryDB, *, story_id: str, chapter_id: str
) -> dict[str, Any]:
    if not db.get_official_prose(chapter_id):
        raise ValueError("no official prose")
    parsed = None
    error_code = None
    async for item in run_chat_job(
        db,
        job_type="chapter_summary",
        message="Regenerate summary bullets for this chapter’s official prose as JSON.",
        story_id=story_id,
        chapter_id=chapter_id,
        persist_chat=False,
    ):
        if item.get("event") == "done":
            parsed = item.get("parsed")
        if item.get("event") == "error":
            error_code = item.get("error_code")
    if not parsed:
        raise RuntimeError(error_code or "summary_failed")
    bullets = parsed.get("summary_bullets") or []
    summary = "\n".join(f"- {b}" for b in bullets)
    result = db.set_chapter_summary(chapter_id, summary)
    return {
        "summary": result,
        "rolling_notes_delta": parsed.get("rolling_notes_delta"),
    }


def import_chapter(
    db: StoryDB,
    *,
    title: str,
    prose: str,
    after_sort: int | None = None,
    pov_name: str | None = None,
    purpose: str | None = None,
    turn: str | None = None,
) -> dict[str, Any]:
    """Create outline row + official prose in one step (K2). Summary via separate call."""
    fields = {
        "title": title,
        "pov_name": pov_name,
        "purpose": purpose,
        "turn": turn,
    }
    ch = db.create_chapter(fields, after_sort=after_sort)
    db.set_draft(ch["id"], prose)
    official = write_official(db, ch["id"], prose)
    ops_log(
        event="import",
        msg="chapter_saved",
        story_id=db.story_id,
        chapter_id=ch["id"],
        ok=True,
    )
    return {"chapter": db.get_chapter(ch["id"]), "official": official}


def manuscript(db: StoryDB) -> list[dict[str, Any]]:
    """Outline-ordered manuscript view model."""
    out = []
    for ch in db.list_chapters():
        official = db.get_official_prose(ch["id"]) if ch.get("has_official") else None
        preview = ""
        if official:
            preview = official.strip().split("\n", 1)[0][:160]
        out.append(
            {
                "id": ch["id"],
                "sort_order": ch["sort_order"],
                "title": ch.get("title"),
                "has_official": bool(ch.get("has_official")),
                "preview": preview,
                "prose": official or "",
                "gap": not bool(ch.get("has_official")),
            }
        )
    return out
