"""Kokoro-FastAPI client (OpenAI-compatible /v1/audio/speech). Never log request text."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx

from app import config


class TtsError(Exception):
    def __init__(self, code: str, detail: str = "", http_status: int | None = None):
        super().__init__(detail or code)
        self.code = code
        self.detail = detail
        self.http_status = http_status


class TtsClient:
    def __init__(self, base_url: str | None = None, *, voice: str | None = None):
        self.base_url = (base_url or config.TTS_BASE_URL).rstrip("/")
        self.voice = voice or getattr(config, "TTS_VOICE", "af_bella")
        self.model = getattr(config, "TTS_MODEL", "kokoro")
        # Long manuscripts: keep connect tight; allow long idle between streamed chunks.
        # Chunked client requests keep each stream short; read still allows slow synth.
        self.timeout = httpx.Timeout(None, connect=8.0, read=300.0, write=60.0)

    async def ping(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self.base_url}/v1/models")
                return r.status_code == 200
        except Exception:
            return False

    async def speech(self, text: str, *, voice: str | None = None) -> bytes:
        """Buffer full audio (tests / small clips). Prefer speech_stream for UI."""
        chunks: list[bytes] = []
        async for chunk in self.speech_stream(text, voice=voice):
            chunks.append(chunk)
        data = b"".join(chunks)
        if not data:
            raise TtsError("empty_audio", "Kokoro returned empty audio")
        return data

    async def speech_stream(
        self, text: str, *, voice: str | None = None
    ) -> AsyncIterator[bytes]:
        """
        Stream MP3 from Kokoro (sentence chunks as they synthesize).
        Yields bytes as they arrive so the browser can start playback early.
        """
        payload = {
            "model": self.model,
            "input": text,
            "voice": voice or self.voice,
            "response_format": "mp3",
            "stream": True,
            "speed": 1.0,
        }
        client = httpx.AsyncClient(timeout=self.timeout)
        try:
            try:
                req = client.build_request(
                    "POST",
                    f"{self.base_url}/v1/audio/speech",
                    json=payload,
                )
                resp = await client.send(req, stream=True)
            except httpx.ConnectError as exc:
                await client.aclose()
                raise TtsError("unreachable", "Cannot connect to Kokoro") from exc
            except httpx.TimeoutException as exc:
                await client.aclose()
                raise TtsError("timeout", "Kokoro timed out") from exc

            if resp.status_code >= 400:
                await resp.aclose()
                await client.aclose()
                raise TtsError(
                    "http_error",
                    f"Kokoro returned HTTP {resp.status_code}",
                    http_status=resp.status_code,
                )

            try:
                got = False
                async for chunk in resp.aiter_bytes():
                    if chunk:
                        got = True
                        yield chunk
                if not got:
                    raise TtsError("empty_audio", "Kokoro returned empty audio")
            finally:
                await resp.aclose()
                await client.aclose()
        except TtsError:
            raise
        except Exception:
            await client.aclose()
            raise


def client_from_settings(settings: dict[str, Any]) -> TtsClient:
    return TtsClient(base_url=settings.get("tts_base_url") or config.TTS_BASE_URL)
