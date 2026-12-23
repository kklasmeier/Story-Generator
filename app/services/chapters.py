"""Chapter workspace: versions, Save chapter, import (segment workflow)."""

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


def get_version(
    db: StoryDB, chapter_id: str, version_id: str
) -> Optional[dict[str, Any]]:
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
        "prose": db._dec(row["prose_enc"], "chapter_versions", "prose_enc", vid)
        or "",
    }


def checkpoint_working_if_nonempty(
    db: StoryDB, chapter_id: str
) -> Optional[dict[str, Any]]:
    prose = db.assemble_working_prose(chapter_id)
    if not prose.strip():
        return None
    return add_version(db, chapter_id, prose, kind="draft_checkpoint")


# Alias for older call sites
checkpoint_draft_if_nonempty = checkpoint_working_if_nonempty


def restore_version(
    db: StoryDB, chapter_id: str, version_id: str
) -> dict[str, Any]:
    """Restore a version into a single working beat (or create one)."""
    ver = get_version(db, chapter_id, version_id)
    if ver is None:
        raise ValueError("version not found")
    checkpoint_working_if_nonempty(db, chapter_id)
    beats = db.list_beats(chapter_id)
    if beats:
        # Put restored prose on first beat; clear others' prose to avoid dupes
        db.update_beat(beats[0]["id"], {"prose": ver["prose"]})
        for b in beats[1:]:
            if (b.get("prose") or "").strip():
                db.update_beat(b["id"], {"prose": ""})
        target = beats[0]
    else:
        target = db.create_beat(
            chapter_id,
            {"label": "Restored", "brief": "", "prose": ver["prose"]},
        )
    ops_log(
        event="version",
        msg="chapter_saved",
        story_id=db.story_id,
        chapter_id=chapter_id,
        ok=True,
    )
    return {"beat": target, "restored_from": ver["id"]}


def write_official(db: StoryDB, chapter_id: str, prose: str) -> dict[str, Any]:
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
    run_continuity: bool = True,
) -> dict[str, Any]:
    """
    Save Chapter:
    1. Assemble segment prose → official + has_official
    2. One-shot ContinuityUpdate (notes + character evolution) for user Apply
    """
    ch = db.get_chapter(chapter_id)
    if ch is None:
        raise ValueError("chapter not found")
    prose = db.assemble_working_prose(chapter_id)
    if not prose.strip():
        raise ValueError("no segment prose to save")

    official = write_official(db, chapter_id, prose)
    ops_log(
        event="save_chapter",
        msg="chapter_saved",
        story_id=story_id,
        chapter_id=chapter_id,
        ok=True,
    )

    continuity_parsed = None
    continuity_error = None
    if run_continuity:
        async for item in run_chat_job(
            db,
            job_type="continuity_update",
            message=(
                "Update rolling notes and character evolution as of the end of this "
                "saved chapter. Return JSON ContinuityUpdate."
            ),
            story_id=story_id,
            chapter_id=chapter_id,
            persist_chat=False,
        ):
            if item.get("event") == "done":
                continuity_parsed = item.get("parsed")
            if item.get("event") == "error":
                continuity_error = item.get("error_code")

    return {
        "chapter_id": chapter_id,
        "official": official,
        "prose": prose,
        "continuity_proposal": continuity_parsed,
        "continuity_error": continuity_error,
        "offer_continuity": bool(continuity_parsed),
    }


async def regenerate_summary(
    db: StoryDB, *, story_id: str, chapter_id: str
) -> dict[str, Any]:
    """Refresh outline chapter summary from assembled (or official) prose."""
    parsed = None
    error_code = None
    async for item in run_chat_job(
        db,
        job_type="refresh_chapter_summary",
        message=(
            "Refresh this chapter's outline summary from the assembled prose. "
            "Return JSON ChapterSummaryRefresh."
        ),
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
    return {"parsed": parsed, "chapter_id": chapter_id}


def import_chapter(
    db: StoryDB,
    *,
    title: str,
    prose: str,
    after_sort: int | None = None,
    purpose: str | None = None,
    summary: str | None = None,
) -> dict[str, Any]:
    fields = {
        "title": title,
        "purpose": purpose,
        "summary": summary,
    }
    ch = db.create_chapter(fields, after_sort=after_sort)
    db.create_beat(
        ch["id"],
        {"label": "Imported", "brief": "Imported chapter prose", "prose": prose},
    )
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
    out = []
    for ch in db.list_chapters():
        official = (
            db.get_official_prose(ch["id"]) if ch.get("has_official") else None
        )
        working = db.assemble_working_prose(ch["id"])
        preview = ""
        if official:
            preview = official.strip().split("\n", 1)[0][:160]
        out.append(
            {
                "id": ch["id"],
                "sort_order": ch["sort_order"],
                "title": ch.get("title"),
                "purpose": ch.get("purpose"),
                "summary": ch.get("summary"),
                "has_official": bool(ch.get("has_official")),
                "has_working": bool(working.strip()),
                "preview": preview,
                "prose": official or "",
                "gap": not bool(ch.get("has_official")),
                "status": "Saved" if ch.get("has_official") else "Working",
            }
        )
    return out
