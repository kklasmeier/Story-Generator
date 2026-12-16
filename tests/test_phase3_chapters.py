"""Phase 3 — Save chapter, versions, manuscript, import (no live Ollama)."""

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
        json={"title": "One", "purpose": "Begin"},
    ).json()
    prose = "The door under the flour sacks opened onto cold night air."
    app_client.put(
        f"/api/stories/{sid}/chapters/{ch['id']}/draft",
        headers=h,
        json={"prose": prose},
    )

    # Direct service path without summary LLM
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


def test_restore_version_checkpoints_draft(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    ch = app_client.post(
        f"/api/stories/{sid}/chapters", headers=h, json={"title": "Two"}
    ).json()
    from app.services import sessions as sess

    db = sess.store.get(tok).db
    chapter_svc.write_official(db, ch["id"], "Official text A.")
    db.set_draft(ch["id"], "Working draft B that should be checkpointed.")
    versions = chapter_svc.list_versions(db, ch["id"])
    official = next(v for v in versions if v["kind"] == "official")

    restored = chapter_svc.restore_version(db, ch["id"], official["id"])
    assert db.get_draft(ch["id"]) == "Official text A."
    versions2 = chapter_svc.list_versions(db, ch["id"])
    assert any(v["kind"] == "draft_checkpoint" for v in versions2)
    assert restored["restored_from"] == official["id"]


def test_import_creates_official_gapless(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    # Import without waiting on summary failure paths — call service
    from app.services import sessions as sess

    db = sess.store.get(tok).db
    imported = chapter_svc.import_chapter(
        db,
        title="Imported",
        prose="Once upon a bakery counter.",
        pov_name="Mara",
        purpose="Bring in prior writing",
        turn="She is inside the story",
    )
    assert imported["chapter"]["has_official"] is True
    ch = imported["chapter"]
    assert ch.get("pov_name") == "Mara"
    assert ch.get("purpose") == "Bring in prior writing"
    assert ch.get("turn") == "She is inside the story"
    ms = app_client.get(f"/api/stories/{sid}/manuscript", headers=h).json()
    assert any(c["title"] == "Imported" and not c["gap"] for c in ms["chapters"])


def test_hand_edit_chapter_summary(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    ch = app_client.post(
        f"/api/stories/{sid}/chapters", headers=h, json={"title": "Sum"}
    ).json()
    from app.services import sessions as sess

    db = sess.store.get(tok).db
    chapter_svc.write_official(db, ch["id"], "Official prose for summary edit.")
    db.set_chapter_summary(ch["id"], "- old bullet")

    res = app_client.put(
        f"/api/stories/{sid}/chapters/{ch['id']}/summary",
        headers=h,
        json={"summary": "- hand edited\n- second line"},
    )
    assert res.status_code == 200
    assert res.json()["summary"] == "- hand edited\n- second line"
    cont = app_client.get(f"/api/stories/{sid}/continuity", headers=h).json()
    row = next(s for s in cont["summaries"] if s["chapter_id"] == ch["id"])
    assert row["summary"] == "- hand edited\n- second line"


def test_empty_draft_save_rejected(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    ch = app_client.post(
        f"/api/stories/{sid}/chapters", headers=h, json={"title": "Empty"}
    ).json()
    res = app_client.post(
        f"/api/stories/{sid}/chapters/{ch['id']}/save", headers=h
    )
    assert res.status_code == 400


def test_insert_between_and_reorder_updates_manuscript_order(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    a = app_client.post(
        f"/api/stories/{sid}/chapters", headers=h, json={"title": "A"}
    ).json()
    c = app_client.post(
        f"/api/stories/{sid}/chapters", headers=h, json={"title": "C"}
    ).json()
    # Insert B between A and C
    b = app_client.post(
        f"/api/stories/{sid}/chapters",
        headers=h,
        params={"after_sort": a["sort_order"]},
        json={"title": "B"},
    ).json()
    listed = app_client.get(f"/api/stories/{sid}/chapters", headers=h).json()["chapters"]
    assert [ch["title"] for ch in listed] == ["A", "B", "C"]
    assert [ch["sort_order"] for ch in listed] == [1, 2, 3]

    # Move B down → A, C, B
    reordered = app_client.post(
        f"/api/stories/{sid}/chapters/reorder",
        headers=h,
        json={"ordered_ids": [a["id"], c["id"], b["id"]]},
    ).json()["chapters"]
    assert [ch["title"] for ch in reordered] == ["A", "C", "B"]
    assert [ch["sort_order"] for ch in reordered] == [1, 2, 3]

    ms = app_client.get(f"/api/stories/{sid}/manuscript", headers=h).json()["chapters"]
    assert [ch["title"] for ch in ms] == ["A", "C", "B"]
    assert [ch["sort_order"] for ch in ms] == [1, 2, 3]
