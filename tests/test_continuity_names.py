"""Prose name backstop for Continuity new_characters."""

from __future__ import annotations

from app.ai.continuity_names import enrich_continuity_new_characters, extract_new_people_from_prose


CH4 = """
"Hey, Fifi!" Jenny turned to greet her best friend sitting next to her. "Guess what? Dan and I are going on a special date night tonight, just the two of us!"

Fifi's eyes widened with envy and admiration. "Wow, that sounds so romantic! What are you gonna do?"

Finally, the bus arrived at Jenny's stop. "See you later, Fifi!"

"Bye Jenny. Have fun tonight. Tell me all about it when we get back to school Monday."
"""

CH5 = """
Dan smiled at her over the console before pulling out of their driveway. "We're going to visit my old high school girlfriend, Susan. She owns a special antique store called Susan's Secrets across town. I thought you two might have fun shopping together.

As they drove, Dan's mind wandered to memories of his and Susan's heated teenage makeouts sessions in the back of his beat-up Chevy. He wondered if Susan still had that wild spark in her eyes.
"""


def test_extracts_fifi_from_chapter_4_dialogue():
    found = extract_new_people_from_prose(
        CH4, known_names={"jenny", "dan"}
    )
    names = {f["name"].lower() for f in found}
    assert "fifi" in names
    assert "jenny" not in names
    assert "dan" not in names


def test_extracts_susan_from_chapter_5_intro():
    found = extract_new_people_from_prose(
        CH5, known_names={"jenny", "dan"}
    )
    names = {f["name"].lower() for f in found}
    assert "susan" in names


def test_enrich_merges_into_parsed(app_client, data_dir):
    from app.services import sessions as sess

    created = app_client.post(
        "/api/stories",
        json={"password": "test-pass-12", "password_confirm": "test-pass-12"},
    ).json()
    token = created["session_token"]
    story_id = created["id"]
    session = sess.store.get(token)
    assert session is not None
    db = session.db
    db.create_character({"name": "Jenny"})
    db.create_character({"name": "Dan"})
    chap = db.create_chapter({"title": "Ch4", "purpose": "p", "summary": "s"})
    db.create_beat(
        chap["id"],
        {"label": "Bus", "brief": "Fifi", "prose": CH4, "summary": "Met Fifi"},
    )
    # Mark official so enrich reads official prose path
    from app.services import chapters as chapter_svc

    chapter_svc.write_official(db, chap["id"], CH4)

    parsed = {
        "rolling_notes": "Jenny and Dan have a date tonight.",
        "character_evolution": [],
        "new_characters": [],
    }
    out = enrich_continuity_new_characters(db, chap["id"], parsed)
    names = {
        str(x.get("name") or "").lower()
        for x in (out.get("new_characters") or [])
        if isinstance(x, dict)
    }
    assert "fifi" in names
    assert "fifi" in (out.get("rolling_notes") or "").lower()
