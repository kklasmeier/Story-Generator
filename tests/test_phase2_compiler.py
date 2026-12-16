"""Phase 2 unit tests — compiler packs + JSON extract (no live Ollama)."""

from __future__ import annotations

from app.ai.compiler import EXCLUDES_ASSERT, INCLUDES, compile_pack
from app.ai.json_extract import ExtractError, validate_job_json
from app.db.registry import Registry
from app.ops_log import clear_sink, configure, get_sink
from app.services.stories import StoryService


def _unlocked_db(data_dir):
    configure(sink_only=True)
    clear_sink()
    service = StoryService(registry=Registry())
    created = service.create_story("test-password-ok", "test-password-ok")
    from app.services import sessions as sess

    session = sess.store.get(created["session_token"])
    assert session is not None
    return session.db, created["id"], created["session_token"]


def test_intake_pack_excludes_chapter_prose(app_client, data_dir):
    db, story_id, token = _unlocked_db(data_dir)
    db.update_canon({"logline": "A quiet farm hides a storm."})
    pack = compile_pack(
        db,
        job_type="intake_chat",
        user_message="Help with the logline",
        scope="intake",
    )
    assert "intake_snapshot" in pack.slices_used
    joined = "\n".join(m["content"] for m in pack.messages)
    assert "### draft" not in joined
    assert "### outline_list" not in joined
    assert "### scene_beats" not in joined
    assert pack.meter["num_ctx"] == 32768  # PIN_NUM_CTX / OWUI fiction default


def test_cast_pack_includes_canon_and_sheet(app_client, data_dir):
    db, _, _ = _unlocked_db(data_dir)
    db.save_canon_snapshot()
    ch = db.create_character({"name": "Riven", "role": "Lead", "whos_who": "Scarred scout"})
    pack = compile_pack(
        db,
        job_type="cast_chat",
        user_message="Sharpen the goal",
        scope="cast",
        character_id=ch["id"],
    )
    joined = "\n".join(m["content"] for m in pack.messages)
    assert "### canon" in joined
    assert "### cast_sheet" in joined
    assert "### draft" not in joined


def test_compiler_exclude_sets_cover_jobs():
    for job, includes in INCLUDES.items():
        banned = EXCLUDES_ASSERT.get(job, frozenset())
        assert includes.isdisjoint(banned), f"{job} includes banned slices"


def test_intake_json_validate_and_reject():
    ok = validate_job_json(
        "intake_extract",
        '{"logline":"x","genre":"fantasy","tense":"past"}',
    )
    assert ok["logline"] == "x"
    assert ok["tense"] == "past"
    try:
        validate_job_json("intake_extract", "not json at all")
        assert False, "expected ExtractError"
    except ExtractError:
        pass


def test_cast_patch_batch_and_legacy_sheet():
    batch = validate_job_json(
        "cast_extract",
        '{"characters":[{"op":"insert","name":"Jimmy","role":"Boy"},'
        '{"op":"insert","name":"The Scout","role":"Alien"}]}',
    )
    assert len(batch["characters"]) == 2
    assert batch["characters"][0]["op"] == "insert"
    legacy = validate_job_json(
        "cast_extract",
        '{"name":"The Scout","role":"Alien scout","goal":"Survey Earth"}',
    )
    assert legacy["characters"][0]["op"] == "update"
    assert legacy["characters"][0]["name"] == "The Scout"


def test_cast_apply_creates_without_selected(app_client, data_dir):
    from app.ai.jobs import apply_parsed, undo_last_apply

    db, story_id, _ = _unlocked_db(data_dir)
    assert db.list_characters() == []
    result = apply_parsed(
        db,
        story_id=story_id,
        job_type="cast_extract",
        parsed={
            "characters": [
                {"op": "insert", "name": "Jimmy", "role": "Boy"},
                {"op": "insert", "name": "The Scout", "role": "Alien"},
            ]
        },
        character_id=None,
    )
    chars = db.list_characters()
    assert len(chars) == 2
    names = {c["name"] for c in chars}
    assert names == {"Jimmy", "The Scout"}
    assert result["target"] == "cast"
    assert len(result["created_ids"]) == 2
    undo_last_apply(db, story_id)
    assert db.list_characters() == []


def test_ops_log_no_content_on_compile_path(app_client, data_dir):
    """Creating + compiling must not put story prose into ops sink."""
    db, story_id, _ = _unlocked_db(data_dir)
    secret = "OPS_LOG_SHOULD_NEVER_SEE_THIS_LOGLINE"
    db.update_canon({"logline": secret})
    compile_pack(
        db,
        job_type="intake_chat",
        user_message="hi",
        scope="intake",
    )
    blob = repr(get_sink())
    assert secret not in blob


def test_reactivate_soft_deleted(app_client):
    res = app_client.post(
        "/api/stories",
        json={"password": "correct-horse-battery", "password_confirm": "correct-horse-battery"},
    )
    story_id = res.json()["id"]
    app_client.delete(f"/api/stories/{story_id}")
    listed = app_client.get("/api/stories").json()["stories"]
    assert all(s["id"] != story_id for s in listed)
    r = app_client.post(f"/api/stories/{story_id}/reactivate")
    assert r.status_code == 200
    listed = app_client.get("/api/stories").json()["stories"]
    assert any(s["id"] == story_id for s in listed)
