"""Phase 3 — Save chapter, versions, manuscript, import (segment workflow)."""

from __future__ import annotations

from app.services import chapters as chapter_svc


PASSWORD = "correct-horse-battery"


def _story(client):
    res = client.post(
        "/api/stories",
        json={"password": PASSWORD, "password_confirm": PASSWORD},
    )
    assert res.status_code == 201
    data = res.json()
    return data["id"], data["session_token"]


def _h(token):
    return {"X-Session-Token": token}


def test_save_chapter_promotes_official_and_version(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    ch = app_client.post(
        f"/api/stories/{sid}/chapters",
        headers=h,
        json={"title": "One", "purpose": "Begin", "summary": "Start"},
    ).json()
    prose = "The door under the flour sacks opened onto cold night air."
    beat = app_client.post(
        f"/api/stories/{sid}/chapters/{ch['id']}/beats",
        headers=h,
        json={"label": "Open", "brief": "Door", "prose": prose},
    ).json()
    assert beat["prose"] == prose

    from app.services import sessions as sess

    db = sess.store.get(tok).db
    official = chapter_svc.write_official(db, ch["id"], prose)
    assert official["has_official"] is True

    versions = chapter_svc.list_versions(db, ch["id"])
    assert any(v["kind"] == "official" for v in versions)

    ms = app_client.get(f"/api/stories/{sid}/manuscript", headers=h).json()
    row = next(c for c in ms["chapters"] if c["id"] == ch["id"])
    assert row["has_official"] is True
    assert row["gap"] is False
    assert prose in row["prose"]


def test_restore_version_into_beat(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    ch = app_client.post(
        f"/api/stories/{sid}/chapters", headers=h, json={"title": "Two"}
    ).json()
    from app.services import sessions as sess

    db = sess.store.get(tok).db
    chapter_svc.write_official(db, ch["id"], "Official text A.")
    db.create_beat(
        ch["id"],
        {"label": "Work", "brief": "", "prose": "Working draft B that should be checkpointed."},
    )
    versions = chapter_svc.list_versions(db, ch["id"])
    official = next(v for v in versions if v["kind"] == "official")

    restored = chapter_svc.restore_version(db, ch["id"], official["id"])
    assert "Official text A." in db.assemble_working_prose(ch["id"])
    versions2 = chapter_svc.list_versions(db, ch["id"])
    assert any(v["kind"] == "draft_checkpoint" for v in versions2)
    assert restored["restored_from"] == official["id"]


def test_import_creates_official_gapless(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    from app.services import sessions as sess

    db = sess.store.get(tok).db
    imported = chapter_svc.import_chapter(
        db,
        title="Imported",
        prose="Once upon a bakery counter.",
        purpose="Bring in prior writing",
        summary="Prior writing brought in",
    )
    assert imported["chapter"]["has_official"] is True
    ch = imported["chapter"]
    assert ch.get("purpose") == "Bring in prior writing"
    assert ch.get("summary") == "Prior writing brought in"
    ms = app_client.get(f"/api/stories/{sid}/manuscript", headers=h).json()
    assert any(c["title"] == "Imported" and not c["gap"] for c in ms["chapters"])


def test_working_chapter_assembles_segments(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    ch = app_client.post(
        f"/api/stories/{sid}/chapters",
        headers=h,
        json={"title": "Seg", "summary": "plan"},
    ).json()
    app_client.post(
        f"/api/stories/{sid}/chapters/{ch['id']}/beats",
        headers=h,
        json={"label": "A", "brief": "a", "prose": "First."},
    )
    app_client.post(
        f"/api/stories/{sid}/chapters/{ch['id']}/beats",
        headers=h,
        json={"label": "B", "brief": "b", "prose": "Second."},
    )
    working = app_client.get(
        f"/api/stories/{sid}/chapters/{ch['id']}/working",
        headers=h,
    ).json()
    assert "First." in working["prose"] and "Second." in working["prose"]
    assert len(working["beats"]) == 2
