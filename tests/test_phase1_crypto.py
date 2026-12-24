"""Phase 1 tests from phase-0/crypto-and-logging.md."""

from __future__ import annotations

from pathlib import Path

from app.ops_log import get_sink
from app.services import sessions as sessions_mod


PASSWORD = "correct-horse-battery"
SECRET_LOGLINE = "UNIQUE_PLAINTEXT_MARKER_xyzzy_never_in_db_file"


def _create_unlocked(client):
    res = client.post(
        "/api/stories",
        json={"password": PASSWORD, "password_confirm": PASSWORD},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return data["id"], data["session_token"]


def _headers(token: str) -> dict[str, str]:
    return {"X-Session-Token": token}


def test_no_plaintext_in_db_file(app_client, data_dir):
    """1. After create + unlock + write canon: story file has no plaintext logline."""
    story_id, token = _create_unlocked(app_client)
    res = app_client.put(
        f"/api/stories/{story_id}/canon",
        headers=_headers(token),
        json={"logline": SECRET_LOGLINE, "working_title": "Hidden Title"},
    )
    assert res.status_code == 200
    assert res.json()["logline"] == SECRET_LOGLINE

    db_path = data_dir / "stories" / f"{story_id}.sqlite"
    assert db_path.exists()
    raw = db_path.read_bytes()
    assert SECRET_LOGLINE.encode() not in raw
    assert b"Hidden Title" not in raw

    sidecar = db_path.with_suffix(".vault.json")
    assert sidecar.exists()
    side = sidecar.read_text(encoding="utf-8")
    assert SECRET_LOGLINE not in side
    assert PASSWORD not in side


def test_ops_log_never_gets_content(app_client):
    """2. Stub chat job: ops sink never contains prompt/prose strings."""
    story_id, token = _create_unlocked(app_client)
    secret = "PROMPT_SECRET_SHOULD_NOT_LOG_abc123"
    res = app_client.post(
        f"/api/stories/{story_id}/stub-chat",
        headers=_headers(token),
        json={"message": secret, "job_type": "intake_chat"},
    )
    assert res.status_code == 200
    assert res.json()["stub"] is True

    sink = get_sink()
    blob = repr(sink)
    assert secret not in blob
    assert "(stub) AI is not wired" not in blob
    # Allowlisted stub event present
    assert any(e.get("msg") == "stub_job" and e.get("job_type") == "intake_chat" for e in sink)


def test_lock_then_api_read_fails_and_dek_cleared(app_client):
    """3. Lock → API read 401; DEK wiped (best-effort)."""
    story_id, token = _create_unlocked(app_client)
    session = sessions_mod.store.get(token)
    assert session is not None
    dek_ref = session.dek
    assert len(dek_ref) == 32

    res = app_client.post(
        f"/api/stories/{story_id}/lock",
        headers=_headers(token),
    )
    assert res.status_code == 200

    res = app_client.get(
        f"/api/stories/{story_id}/canon",
        headers=_headers(token),
    )
    assert res.status_code == 401

    # Best-effort: DEK zeroized
    assert all(b == 0 for b in dek_ref) or len(dek_ref) == 0
    assert sessions_mod.store.get(token) is None


def test_concurrent_unlocks_keep_both_sessions(app_client):
    """Second device unlock must not kick the first device's session."""
    story_id, token_a = _create_unlocked(app_client)
    app_client.post(f"/api/stories/{story_id}/lock", headers=_headers(token_a))

    res_a = app_client.post(
        f"/api/stories/{story_id}/unlock",
        json={"password": PASSWORD},
    )
    assert res_a.status_code == 200
    token_a = res_a.json()["session_token"]

    res_b = app_client.post(
        f"/api/stories/{story_id}/unlock",
        json={"password": PASSWORD},
    )
    assert res_b.status_code == 200
    token_b = res_b.json()["session_token"]
    assert token_a != token_b
    assert sessions_mod.store.session_count(story_id) == 2

    # Both devices can still read
    assert (
        app_client.get(
            f"/api/stories/{story_id}/canon", headers=_headers(token_a)
        ).status_code
        == 200
    )
    assert (
        app_client.get(
            f"/api/stories/{story_id}/canon", headers=_headers(token_b)
        ).status_code
        == 200
    )

    # Locking device A leaves device B unlocked
    assert (
        app_client.post(
            f"/api/stories/{story_id}/lock", headers=_headers(token_a)
        ).status_code
        == 200
    )
    assert sessions_mod.store.get(token_a) is None
    assert sessions_mod.store.get(token_b) is not None
    assert (
        app_client.get(
            f"/api/stories/{story_id}/canon", headers=_headers(token_b)
        ).status_code
        == 200
    )
    assert (
        app_client.get(
            f"/api/stories/{story_id}/canon", headers=_headers(token_a)
        ).status_code
        == 401
    )


def test_wrong_password_fails_closed(app_client):
    """4. Wrong password → fail closed."""
    story_id, token = _create_unlocked(app_client)
    app_client.post(f"/api/stories/{story_id}/lock", headers=_headers(token))

    res = app_client.post(
        f"/api/stories/{story_id}/unlock",
        json={"password": "definitely-wrong-password"},
    )
    assert res.status_code == 401

    # Still locked — no content
    res = app_client.get(
        f"/api/stories/{story_id}/canon",
        headers=_headers(token),
    )
    assert res.status_code == 401


def test_soft_delete_hides_from_default_list(app_client):
    """5. Soft-delete sets inactive; default list hides story."""
    story_id, token = _create_unlocked(app_client)
    app_client.post(f"/api/stories/{story_id}/lock", headers=_headers(token))

    res = app_client.delete(f"/api/stories/{story_id}")
    assert res.status_code == 200
    assert res.json()["active"] is False

    listed = app_client.get("/api/stories").json()["stories"]
    assert all(s["id"] != story_id for s in listed)

    with_inactive = app_client.get(
        "/api/stories", params={"include_inactive": True}
    ).json()["stories"]
    match = [s for s in with_inactive if s["id"] == story_id]
    assert len(match) == 1
    assert match[0]["active"] is False


def test_create_password_mismatch(app_client):
    res = app_client.post(
        "/api/stories",
        json={"password": PASSWORD, "password_confirm": "nope"},
    )
    assert res.status_code == 400


def test_roundtrip_cast_and_outline(app_client):
    story_id, token = _create_unlocked(app_client)
    h = _headers(token)

    ch = app_client.post(
        f"/api/stories/{story_id}/characters",
        headers=h,
        json={"name": "Asha", "role": "Protagonist", "personality": "Stubborn"},
    ).json()
    assert ch["name"] == "Asha"

    updated = app_client.put(
        f"/api/stories/{story_id}/characters/{ch['id']}",
        headers=h,
        json={"relationships": "Rivals with Kai"},
    ).json()
    assert updated["relationships"] == "Rivals with Kai"

    chapter = app_client.post(
        f"/api/stories/{story_id}/chapters",
        headers=h,
        json={"title": "Arrival", "purpose": "Setup", "summary": "Door opens"},
    ).json()
    assert chapter["sort_order"] == 1
    assert chapter["title"] == "Arrival"

    listed = app_client.get(
        f"/api/stories/{story_id}/chapters", headers=h
    ).json()["chapters"]
    assert len(listed) == 1


def test_correct_password_reunlock(app_client):
    story_id, token = _create_unlocked(app_client)
    app_client.put(
        f"/api/stories/{story_id}/canon",
        headers=_headers(token),
        json={"logline": SECRET_LOGLINE},
    )
    app_client.post(f"/api/stories/{story_id}/lock", headers=_headers(token))

    res = app_client.post(
        f"/api/stories/{story_id}/unlock",
        json={"password": PASSWORD},
    )
    assert res.status_code == 200
    new_token = res.json()["session_token"]
    canon = app_client.get(
        f"/api/stories/{story_id}/canon",
        headers=_headers(new_token),
    ).json()
    assert canon["logline"] == SECRET_LOGLINE


def test_password_story_list_label_visible_while_locked(app_client):
    """List name is plaintext registry metadata — separate from encrypted working title."""
    res = app_client.post(
        "/api/stories",
        json={
            "password": PASSWORD,
            "password_confirm": PASSWORD,
            "list_label": "Desk Card Name",
        },
    )
    assert res.status_code == 201
    data = res.json()
    story_id = data["id"]
    token = data["session_token"]

    app_client.put(
        f"/api/stories/{story_id}/canon",
        headers=_headers(token),
        json={"working_title": "Secret Vault Title"},
    )
    app_client.post(f"/api/stories/{story_id}/lock", headers=_headers(token))

    listed = app_client.get("/api/stories").json()["stories"]
    match = next(s for s in listed if s["id"] == story_id)
    assert match["list_label"] == "Desk Card Name"
    assert match["display_label"] == "Desk Card Name"

    renamed = app_client.put(
        f"/api/stories/{story_id}/list-label",
        json={"list_label": "Renamed While Locked"},
    )
    assert renamed.status_code == 200
    listed2 = app_client.get("/api/stories").json()["stories"]
    match2 = next(s for s in listed2 if s["id"] == story_id)
    assert match2["display_label"] == "Renamed While Locked"


def test_passwordless_create_unlock_still_encrypted(app_client, data_dir):
    res = app_client.post("/api/stories", json={"passwordless": True})
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["passwordless"] is True
    story_id = data["id"]
    token = data["session_token"]

    app_client.put(
        f"/api/stories/{story_id}/canon",
        headers=_headers(token),
        json={"logline": SECRET_LOGLINE, "working_title": "Open Desk"},
    )
    db_path = data_dir / "stories" / f"{story_id}.sqlite"
    raw = db_path.read_bytes()
    assert SECRET_LOGLINE.encode() not in raw
    assert b"Open Desk" not in raw

    sidecar = db_path.with_suffix(".vault.json")
    side = sidecar.read_text(encoding="utf-8")
    assert '"passwordless": true' in side.replace("True", "true")

    listed = app_client.get("/api/stories").json()["stories"]
    match = [s for s in listed if s["id"] == story_id][0]
    assert match["passwordless"] is True
    assert match["display_label"] == "Open Desk"

    app_client.post(f"/api/stories/{story_id}/lock", headers=_headers(token))
    listed_locked = app_client.get("/api/stories").json()["stories"]
    match_locked = [s for s in listed_locked if s["id"] == story_id][0]
    assert match_locked["display_label"] == "Open Desk"

    # One-click unlock: empty / omitted password
    unlocked = app_client.post(
        f"/api/stories/{story_id}/unlock",
        json={},
    )
    assert unlocked.status_code == 200, unlocked.text
    new_token = unlocked.json()["session_token"]
    canon = app_client.get(
        f"/api/stories/{story_id}/canon",
        headers=_headers(new_token),
    ).json()
    assert canon["logline"] == SECRET_LOGLINE


def test_passwordless_rejects_short_password_mode_when_flag_off(app_client):
    res = app_client.post(
        "/api/stories",
        json={"password": "short", "password_confirm": "short", "passwordless": False},
    )
    assert res.status_code == 400
