"""Phase 2 unit tests — compiler packs + JSON extract (segment workflow)."""

from __future__ import annotations

from app.ai.compiler import EXCLUDES_ASSERT, INCLUDES, compile_pack
from app.ai.json_extract import ExtractError, validate_job_json
from app.db.registry import Registry
from app.ops_log import clear_sink, configure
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
    assert "### segment_prose" not in joined
    assert "### outline_list" not in joined
    assert "### beat_list" not in joined
    assert pack.meter["num_ctx"] == 32768


def test_cast_pack_includes_canon_and_list(app_client, data_dir):
    db, _, _ = _unlocked_db(data_dir)
    db.save_canon_snapshot()
    ch = db.create_character(
        {"name": "Riven", "role": "Lead", "personality": "Scarred scout"}
    )
    pack = compile_pack(
        db,
        job_type="cast_chat",
        user_message="Sharpen personality",
        scope="cast",
        character_id=ch["id"],
    )
    joined = "\n".join(m["content"] for m in pack.messages)
    assert "### canon" in joined
    assert "### cast_list" in joined
    assert "### segment_prose" not in joined


def test_compiler_exclude_sets_cover_jobs():
    for job, includes in INCLUDES.items():
        banned = EXCLUDES_ASSERT.get(job, frozenset())
        assert includes.isdisjoint(banned), f"{job} includes banned slices"


def test_intake_json_validate_and_reject():
    ok = validate_job_json(
        "intake_extract",
        '{"logline":"x","tone":"grim","rating":"pg"}',
    )
    assert ok["logline"] == "x"
    assert ok["tone"] == "grim"
    try:
        validate_job_json("intake_extract", "not json at all")
        assert False, "expected ExtractError"
    except ExtractError:
        pass


def test_cast_patch_batch():
    batch = validate_job_json(
        "cast_extract",
        '{"characters":[{"op":"insert","name":"A","personality":"bold","relationships":"ally of B"}]}',
    )
    assert batch["characters"][0]["op"] == "insert"
    assert batch["characters"][0]["personality"] == "bold"


def test_cast_patch_defaults_missing_op_to_insert():
    batch = validate_job_json(
        "cast_extract",
        '{"characters":[{"name":"A","personality":"bold"},{"name":"B","role":"ally"}]}',
    )
    assert [c["op"] for c in batch["characters"]] == ["insert", "insert"]


def test_cast_patch_rejects_multi_person_mash():
    try:
        validate_job_json(
            "cast_extract",
            '{"characters":[{"op":"insert","name":"Jake Briggs, Lila Soren, Mia Chen","personality":"a team"}]}',
        )
        assert False, "expected ExtractError"
    except ExtractError as exc:
        assert exc.code == "multi_person_sheet"


def test_cast_patch_bare_insert_object():
    """Models often omit the characters[] wrapper for a single new person."""
    ok = validate_job_json(
        "cast_extract",
        (
            '{"op":"insert","name":"Fifi","nicknames":"The Mouth",'
            '"role":"Jenny\'s best friend","personality":"Daring","relationships":"Confidante"}'
        ),
    )
    assert len(ok["characters"]) == 1
    assert ok["characters"][0]["op"] == "insert"
    assert ok["characters"][0]["name"] == "Fifi"


def test_cast_patch_truncated_json_repaired():
    from app.ai.json_extract import repair_json_text, validate_job_json

    truncated = (
        '{ "op": "insert", "name": "Fifi", "nicknames": "Fifi La Rue, The Mouth", '
        '"role": "Jenny\'s best friend from school", '
        '"personality": "- Daring\\n- Loyal", '
        '"relationships": "- Jenny\'s confidante and best friend\\n- Unwitting catalyst in Dan and Jenny\'s relation'
    )
    repaired = repair_json_text(truncated)
    assert repaired, "expected truncated JSON repair"
    ok = validate_job_json("cast_extract", repaired)
    assert ok["characters"][0]["name"] == "Fifi"
    assert ok["characters"][0]["op"] == "insert"


def test_beat_plan_json():
    ok = validate_job_json(
        "beat_plan_extract",
        '{"beats":[{"label":"Pool","brief":"Dare at the deep end"}]}',
    )
    assert ok["beats"][0]["label"] == "Pool"
