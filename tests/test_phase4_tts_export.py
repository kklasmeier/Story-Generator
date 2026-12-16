"""Phase 4 — TTS proxy + Markdown export (Kokoro mocked)."""

from __future__ import annotations

from app.services import chapters as chapter_svc


PASSWORD = "phase4-tts-export-pw"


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


def test_export_markdown_contains_official(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    from app.services import sessions as sess

    db = sess.store.get(tok).db
    ch = db.create_chapter({"title": "Opening"}, after_sort=None)
    chapter_svc.write_official(db, ch["id"], "The flour door sighed open.")
    db.update_canon({"working_title": "Bakery Night"})

    res = app_client.get(f"/api/stories/{sid}/export.md", headers=h)
    assert res.status_code == 200
    assert "text/markdown" in res.headers.get("content-type", "")
    body = res.text
    assert "# Bakery Night" in body
    assert "Opening" in body
    assert "The flour door sighed open." in body


def test_tts_speech_proxies_audio(app_client, monkeypatch):
    sid, tok = _story(app_client)
    h = _h(tok)
    from app.services import sessions as sess

    db = sess.store.get(tok).db
    ch = db.create_chapter({"title": "Speak"}, after_sort=None)
    chapter_svc.write_official(db, ch["id"], "Hello from the bakery.")

    async def fake_speech(self, text, *, voice=None):
        assert "bakery" in text.lower()
        return b"ID3fake-mp3-bytes"

    monkeypatch.setattr("app.ai.tts_client.TtsClient.speech", fake_speech)

    res = app_client.post(
        f"/api/stories/{sid}/tts/speech",
        headers=h,
        json={"source": "official", "chapter_id": ch["id"]},
    )
    assert res.status_code == 200
    assert res.headers.get("content-type", "").startswith("audio/")
    assert res.content.startswith(b"ID3")


def test_tts_empty_draft_rejected(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    ch = app_client.post(
        f"/api/stories/{sid}/chapters", headers=h, json={"title": "Empty"}
    ).json()
    res = app_client.post(
        f"/api/stories/{sid}/tts/speech",
        headers=h,
        json={"source": "draft", "chapter_id": ch["id"]},
    )
    assert res.status_code == 400
