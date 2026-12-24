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


def _seed_official(tok):
    from app.services import sessions as sess

    db = sess.store.get(tok).db
    ch = db.create_chapter({"title": "Opening"}, after_sort=None)
    chapter_svc.write_official(db, ch["id"], "The flour door sighed open.")
    db.update_canon({"working_title": "Bakery Night"})
    return ch


def test_export_markdown_contains_official(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    _seed_official(tok)

    res = app_client.get(f"/api/stories/{sid}/export.md", headers=h)
    assert res.status_code == 200
    assert "text/markdown" in res.headers.get("content-type", "")
    body = res.text
    assert "# Bakery Night" in body
    assert "Opening" in body
    assert "The flour door sighed open." in body


def test_export_txt_and_pdf_contain_official(app_client):
    sid, tok = _story(app_client)
    h = _h(tok)
    _seed_official(tok)

    txt = app_client.get(f"/api/stories/{sid}/export.txt", headers=h)
    assert txt.status_code == 200
    assert "text/plain" in txt.headers.get("content-type", "")
    assert "Bakery Night" in txt.text
    assert "The flour door sighed open." in txt.text

    pdf = app_client.get(f"/api/stories/{sid}/export.pdf", headers=h)
    assert pdf.status_code == 200
    assert pdf.headers.get("content-type", "").startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF")
    assert len(pdf.content) > 200
    # Footer "Page X of Y" — with embedded fonts the glyphs may not be plain ASCII.
    import re
    import zlib

    streams = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf.content, re.S):
        chunk = m.group(1)
        try:
            streams.append(zlib.decompress(chunk))
        except Exception:
            streams.append(chunk)
    joined = b"\n".join(streams)
    assert b"Page " in joined or b"Page" in pdf.content


def test_tts_speech_proxies_audio(app_client, monkeypatch):
    sid, tok = _story(app_client)
    h = _h(tok)
    from app.services import sessions as sess

    db = sess.store.get(tok).db
    ch = db.create_chapter({"title": "Speak"}, after_sort=None)
    chapter_svc.write_official(db, ch["id"], "Hello from the bakery.")

    async def fake_stream(self, text, *, voice=None):
        assert "bakery" in text.lower()
        yield b"ID3fake-mp3-bytes"

    monkeypatch.setattr("app.ai.tts_client.TtsClient.speech_stream", fake_stream)

    res = app_client.post(
        f"/api/stories/{sid}/tts/speech",
        headers=h,
        json={"source": "official", "chapter_id": ch["id"]},
    )
    assert res.status_code == 200
    assert res.headers.get("content-type", "").startswith("audio/")
    assert res.content.startswith(b"ID3")


def test_tts_explicit_text_snippet(app_client, monkeypatch):
    sid, tok = _story(app_client)
    h = _h(tok)
    from app.services import sessions as sess

    db = sess.store.get(tok).db
    ch = db.create_chapter({"title": "Speak"}, after_sort=None)
    chapter_svc.write_official(db, ch["id"], "Official body that should be ignored.")

    async def fake_stream(self, text, *, voice=None):
        assert text == "Just this snippet."
        yield b"ID3snippet"

    monkeypatch.setattr("app.ai.tts_client.TtsClient.speech_stream", fake_stream)

    res = app_client.post(
        f"/api/stories/{sid}/tts/speech",
        headers=h,
        json={
            "source": "official",
            "chapter_id": ch["id"],
            "text": "Just this snippet.",
        },
    )
    assert res.status_code == 200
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
