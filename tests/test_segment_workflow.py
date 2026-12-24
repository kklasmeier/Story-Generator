"""Segment / beat-first cutover — schema, packs, beats API."""

from __future__ import annotations

from app.ai.compiler import EXCLUDES_ASSERT, INCLUDES, compile_pack
from app.ai.json_extract import ExtractError, validate_job_json
from app.ai.jobs import apply_parsed, apply_prose_to_beat
from app.db.registry import Registry
from app.ops_log import clear_sink, configure
from app.services import chapters as chapter_svc
from app.services.stories import StoryService


def _unlocked_db():
    configure(sink_only=True)
    clear_sink()
    service = StoryService(registry=Registry())
    created = service.create_story("test-password-ok", "test-password-ok")
    from app.services import sessions as sess

    session = sess.store.get(created["session_token"])
    assert session is not None
    return session.db, created["id"], created["session_token"]


def test_schema_v2_and_slim_fields(app_client, data_dir):
    db, _, _ = _unlocked_db()
    assert db.get_schema_version() == 2
    c = db.update_canon(
        {
            "working_title": "Mag",
            "logline": "spine",
            "tone": "warm",
            "rating": "r",
        }
    )
    assert "genre" not in c
    assert c["working_title"] == "Mag"
    ch = db.create_character(
        {
            "name": "A",
            "nicknames": "Al",
            "role": "lead",
            "personality": "bold",
            "relationships": "friends with B",
        }
    )
    assert "goal" not in ch
    assert ch["personality"] == "bold"


def test_write_segment_pack_excludes_history_and_prior_prose(app_client, data_dir):
    db, _, _ = _unlocked_db()
    db.update_canon({"working_title": "T", "logline": "L", "tone": "t", "rating": "pg"})
    chap = db.create_chapter(
        {"title": "One", "purpose": "meet", "summary": "They meet."}
    )
    b1 = db.create_beat(
        chap["id"],
        {
            "label": "Arrive",
            "brief": "Arrive",
            "prose": "SECRET_PRIOR_PROSE_SHOULD_NOT_LEAK",
            "summary": "A arrived at the pool.",
        },
    )
    b2 = db.create_beat(
        chap["id"],
        {
            "label": "Talk",
            "brief": "They talk about the dare",
            "notes": "MUST_NOT_APPEAR_IN_DRAFT_PACK: red towel",
        },
    )
    pack = compile_pack(
        db,
        job_type="write_segment",
        user_message="Write this beat",
        scope="chapter",
        chapter_id=chap["id"],
        beat_id=b2["id"],
    )
    assert "thread_history" not in pack.slices_used
    assert "prior_segment_summaries" in pack.slices_used
    assert pack.thread_id is None
    joined = "\n".join(m["content"] for m in pack.messages)
    assert "SECRET_PRIOR_PROSE_SHOULD_NOT_LEAK" not in joined
    assert "A arrived at the pool" in joined
    assert "They talk about the dare" in joined
    assert "MUST_NOT_APPEAR_IN_DRAFT_PACK" not in joined
    assert b1["id"]  # used


def test_beat_plan_has_history_write_does_not():
    assert "thread_history" in INCLUDES["beat_plan_chat"]
    assert "thread_history" in INCLUDES["write_segment_chat"]
    assert "thread_history" not in INCLUDES["write_segment"]
    assert "segment_prose" in INCLUDES["write_segment_chat"]
    for job, includes in INCLUDES.items():
        banned = EXCLUDES_ASSERT.get(job, frozenset())
        assert includes.isdisjoint(banned), f"{job} includes banned slices"


def test_intake_json_slim():
    ok = validate_job_json(
        "intake_extract",
        '{"working_title":"X","logline":"Y","tone":"Z","rating":"pg13"}',
    )
    assert ok["working_title"] == "X"
    assert "genre" not in ok
    try:
        validate_job_json("intake_extract", "not json")
        assert False
    except ExtractError:
        pass


def test_intake_rating_aliases():
    """Models often emit display ratings like R / PG-13 — coerce to schema enums."""
    for raw, want in (
        ("R", "r"),
        ("PG-13", "pg13"),
        ("PG13", "pg13"),
        ("pg", "pg"),
        ("Explicit", "explicit"),
        ("NC-17", "explicit"),
    ):
        ok = validate_job_json(
            "intake_extract",
            (
                '{"working_title":"Alien Invasion","logline":"Survivors fight back.",'
                f'"tone":"gritty","rating":"{raw}"}}'
            ),
        )
        assert ok["rating"] == want, (raw, ok)


def test_beats_api_and_save_chapter(app_client, data_dir):
    db, story_id, token = _unlocked_db()
    headers = {"X-Session-Token": token}
    chap = db.create_chapter({"title": "Ch1", "purpose": "p", "summary": "s"})
    r = app_client.post(
        f"/api/stories/{story_id}/chapters/{chap['id']}/beats",
        headers=headers,
        json={"label": "Beat 1", "brief": "Start", "prose": "Once upon a time."},
    )
    assert r.status_code == 201
    beat = r.json()
    r2 = app_client.get(
        f"/api/stories/{story_id}/chapters/{chap['id']}/working",
        headers=headers,
    )
    assert "Once upon a time" in r2.json()["prose"]

    apply_prose_to_beat(
        db,
        story_id=story_id,
        beat_id=beat["id"],
        prose="Once upon a time. The end.",
        mode="replace",
    )
    official = chapter_svc.write_official(
        db, chap["id"], db.assemble_working_prose(chap["id"])
    )
    assert official["has_official"]
    ms = chapter_svc.manuscript(db)
    assert ms[0]["has_official"] and not ms[0]["gap"]


def test_apply_beat_plan_and_continuity(app_client, data_dir):
    db, story_id, _ = _unlocked_db()
    chap = db.create_chapter({"title": "Ch1", "purpose": "p", "summary": "s"})
    ch = db.create_character({"name": "Riven", "personality": "scarred"})
    result = apply_parsed(
        db,
        story_id=story_id,
        job_type="beat_plan_extract",
        parsed={
            "beats": [
                {"label": "Open", "brief": "Door opens"},
                {"label": "Close", "brief": "Door closes"},
            ]
        },
        chapter_id=chap["id"],
    )
    assert len(result["result"]) == 2
    cont = apply_parsed(
        db,
        story_id=story_id,
        job_type="continuity_update",
        parsed={
            "rolling_notes": "Door is open.",
            "character_evolution": [
                {
                    "character_id": ch["id"],
                    "evolution": "More wary after the door.",
                }
            ],
        },
        chapter_id=chap["id"],
    )
    assert "Door is open" in cont["result"]["rolling_notes"]
    evo = db.get_character_evolution()
    assert evo["characters"][ch["id"]].startswith("More wary")


def test_continuity_apply_merges_cast_and_preserves_notes(app_client, data_dir):
    """Partial AI Continuity replies must not wipe prior notes or drop cast members."""
    db, story_id, _ = _unlocked_db()
    chap = db.create_chapter({"title": "Ch2", "purpose": "p", "summary": "s"})
    a = db.create_character({"name": "Dan"})
    b = db.create_character({"name": "Sam"})
    c = db.create_character({"name": "Lee"})
    d = db.create_character({"name": "Pat"})
    apply_parsed(
        db,
        story_id=story_id,
        job_type="continuity_update",
        parsed={
            "rolling_notes": "The bakery door sticks.\nSam knows about the flour room.",
            "character_evolution": [
                {"character_id": a["id"], "evolution": "Dan is hopeful."},
                {"character_id": b["id"], "evolution": "Sam is guarded."},
                {"character_id": c["id"], "evolution": "Lee is curious."},
                {"character_id": d["id"], "evolution": "Pat is tired."},
            ],
        },
        chapter_id=chap["id"],
    )
    # Thin/partial second Apply: only two people, short notes, one by name only
    apply_parsed(
        db,
        story_id=story_id,
        job_type="continuity_update",
        parsed={
            "rolling_notes": "New: rain started.",
            "character_evolution": [
                {"character_id": a["id"], "evolution": "Dan is worried about the rain."},
                {"name": "Sam", "evolution": "Sam checked the roof."},
            ],
            "new_characters": [
                {
                    "name": "Mara",
                    "role": "clerk",
                    "first_met": "Jenny met Mara at the supply store; bought rope, lamp, salt.",
                }
            ],
        },
        chapter_id=chap["id"],
    )
    notes = db.get_rolling_notes() or ""
    assert "bakery door" in notes.lower()
    assert "rain" in notes.lower()
    evo = db.get_character_evolution()["characters"]
    mara_id = db.find_character_id_by_name("Mara")
    assert mara_id
    assert set(evo.keys()) == {a["id"], b["id"], c["id"], d["id"], mara_id}
    assert "worried" in evo[a["id"]]
    assert "roof" in evo[b["id"]]
    assert "curious" in evo[c["id"]]  # carried forward
    assert "tired" in evo[d["id"]]
    assert "supply store" in (evo[mara_id] or "").lower()


def test_replace_beats_never_deletes_written_segments(app_client, data_dir):
    """Plan Apply must not wipe beats that already have segment prose."""
    db, story_id, _ = _unlocked_db()
    chap = db.create_chapter({"title": "Ch1", "purpose": "p", "summary": "s"})
    b1 = db.create_beat(
        chap["id"],
        {
            "label": "Arrive",
            "brief": "She arrives",
            "prose": "KEEP_THIS_SEGMENT_PROSE",
            "summary": "She arrived.",
        },
    )
    b2 = db.create_beat(chap["id"], {"label": "Talk", "brief": "They talk"})
    # AI "add beats" extract often re-lists without beat_ids — previously wiped prose.
    result = apply_parsed(
        db,
        story_id=story_id,
        job_type="beat_plan_extract",
        parsed={
            "beats": [
                {"label": "Arrive", "brief": "She arrives at the gate with more detail"},
                {"label": "Talk", "brief": "They talk about the dare"},
                {"label": "Leave", "brief": "She leaves with the key"},
            ]
        },
        chapter_id=chap["id"],
    )
    beats = result["result"]
    assert len(beats) == 3
    kept = next(b for b in beats if b["id"] == b1["id"])
    assert "KEEP_THIS_SEGMENT_PROSE" in (kept.get("prose") or "")
    assert "She arrived" in (kept.get("summary") or "")
    assert any(b["label"] == "Leave" for b in beats)
    # Empty unmatched beat (Talk) may be updated in place by label/position.
    assert any(b["id"] == b2["id"] for b in beats) or any(
        b["label"] == "Talk" for b in beats
    )


def test_chapter_setup_saved_and_in_beat_plan_pack(app_client, data_dir):
    db, _, _ = _unlocked_db()
    chap = db.create_chapter(
        {
            "title": "Pool",
            "purpose": "meet",
            "summary": "Short outline summary",
            "setup": "CHAPTER_SETUP_DETAIL: red towel, Fifi dare, Dan already swimming",
        }
    )
    got = db.get_chapter(chap["id"])
    assert "CHAPTER_SETUP_DETAIL" in (got.get("setup") or "")
    pack = compile_pack(
        db,
        job_type="beat_plan_chat",
        user_message="Draft beats from the chapter setup.",
        scope="chapter",
        chapter_id=chap["id"],
    )
    joined = "\n".join(m["content"] for m in pack.messages)
    assert "CHAPTER_SETUP_DETAIL" in joined
    assert "chapter_setup" in joined.lower() or "CHAPTER_SETUP_DETAIL" in joined


def test_replace_beats_keeps_orphan_written_when_ai_omits_it(app_client, data_dir):
    db, story_id, _ = _unlocked_db()
    chap = db.create_chapter({"title": "Ch1", "purpose": "p", "summary": "s"})
    written = db.create_beat(
        chap["id"],
        {"label": "Drafted", "brief": "old", "prose": "ORPHAN_PROSE_MUST_STAY"},
    )
    db.create_beat(chap["id"], {"label": "Empty", "brief": "gone"})
    result = apply_parsed(
        db,
        story_id=story_id,
        job_type="beat_plan_extract",
        parsed={
            "beats": [
                {"label": "Brand new only", "brief": "fresh beat"},
            ]
        },
        chapter_id=chap["id"],
    )
    beats = result["result"]
    ids = {b["id"] for b in beats}
    assert written["id"] in ids
    kept = next(b for b in beats if b["id"] == written["id"])
    assert "ORPHAN_PROSE_MUST_STAY" in (kept.get("prose") or "")
    assert any(b["label"] == "Brand new only" for b in beats)
