"""Single Ollama HTTP client — streaming; never logs prompt/completion bodies."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Optional

import httpx

from app import config
from app.ops_log import ops_log

# Last num_ctx used process-wide (detect reload thrash)
_last_num_ctx_lock = threading.Lock()
_last_num_ctx: int | None = None


class OllamaError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        self.code = code
        super().__init__(message or code)


@dataclass
class StreamEvent:
    kind: str  # status | token | done | error
    text: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


class OllamaClient:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float = 600.0,
    ) -> None:
        self.base_url = (base_url or config.OLLAMA_BASE_URL).rstrip("/")
        self.model = model or config.OLLAMA_MODEL
        self.timeout = timeout

    async def ping(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                return r.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        """Return installed model names from Ollama `/api/tags` (sorted)."""
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                r.raise_for_status()
                data = r.json() or {}
        except Exception as exc:
            raise OllamaError("unreachable", str(exc) or "unreachable") from exc
        names: list[str] = []
        for m in data.get("models") or []:
            name = (m or {}).get("name") or (m or {}).get("model")
            if name and name not in names:
                names.append(str(name))
        names.sort(key=str.lower)
        return names

    async def chat_stream(
        self,
        messages: list[dict[str, str]],
        *,
        job_type: str,
        story_id: str,
        options: dict[str, Any] | None = None,
        format_json: bool = False,
        model: str | None = None,
        think: bool | None = None,
        cancel_event: Any | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """
        Yield status/token/done/error events.
        Ops log: options + eval metrics only — never message bodies.
        """
        opts = dict(options or {})
        payload: dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
            "stream": True,
            "keep_alive": config.OLLAMA_KEEP_ALIVE,
            "options": opts,
        }
        if think is not None:
            payload["think"] = bool(think)
        elif not config.OLLAMA_THINK:
            payload["think"] = False
        if format_json:
            payload["format"] = "json"

        yield StreamEvent(kind="status", text="connecting", meta={"phase": "connecting"})
        t0 = time.monotonic()
        ttft_ms: Optional[int] = None
        first_token = False
        full: list[str] = []
        prompt_tokens = None
        completion_tokens = None
        eval_duration_ns = None
        prompt_eval_duration_ns = None
        load_duration_ns = None
        eval_tps = None
        prompt_tps = None
        ok = False
        error_code = None
        think_flag = bool(payload.get("think", False))
        num_ctx = opts.get("num_ctx")
        num_batch = opts.get("num_batch")

        global _last_num_ctx
        ctx_changed = False
        with _last_num_ctx_lock:
            if _last_num_ctx is not None and num_ctx is not None and num_ctx != _last_num_ctx:
                ctx_changed = True
            if num_ctx is not None:
                _last_num_ctx = int(num_ctx)

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                # Some fiction GGUFs reject think:true with HTTP 400. Retry once without it.
                for attempt in range(2):
                    async with client.stream(
                        "POST",
                        f"{self.base_url}/api/chat",
                        json=payload,
                    ) as resp:
                        if resp.status_code >= 400:
                            raw = (await resp.aread()).decode(
                                "utf-8", errors="replace"
                            )
                            detail = raw[:300]
                            try:
                                err_obj = json.loads(raw)
                                if isinstance(err_obj, dict) and err_obj.get("error"):
                                    detail = str(err_obj["error"])[:300]
                            except Exception:
                                pass
                            if (
                                attempt == 0
                                and think_flag
                                and resp.status_code == 400
                                and "thinking" in detail.lower()
                            ):
                                think_flag = False
                                payload["think"] = False
                                yield StreamEvent(
                                    kind="status",
                                    text="retry_no_think",
                                    meta={
                                        "phase": "connecting",
                                        "detail": "Model does not support thinking — retrying without it",
                                    },
                                )
                                continue
                            error_code = f"http_{resp.status_code}"
                            if "thinking" in detail.lower():
                                error_code = "no_think"
                            yield StreamEvent(
                                kind="error",
                                text=detail or error_code,
                                meta={
                                    "error_code": error_code,
                                    "http_status": resp.status_code,
                                    "detail": detail,
                                },
                            )
                            return

                        yield StreamEvent(
                            kind="status",
                            text="connected",
                            meta={"phase": "loading_model"},
                        )
                        async for line in resp.aiter_lines():
                            if cancel_event is not None and getattr(
                                cancel_event, "is_set", lambda: False
                            )():
                                error_code = "stopped"
                                yield StreamEvent(
                                    kind="error",
                                    text="stopped",
                                    meta={"error_code": "stopped"},
                                )
                                return
                            if not line:
                                continue
                            try:
                                chunk = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            msg = chunk.get("message") or {}
                            thinking = msg.get("thinking") or ""
                            piece = msg.get("content") or ""
                            if thinking and not first_token:
                                yield StreamEvent(
                                    kind="status",
                                    text="thinking",
                                    meta={"phase": "loading_model"},
                                )
                            if piece:
                                if not first_token:
                                    first_token = True
                                    ttft_ms = int((time.monotonic() - t0) * 1000)
                                    yield StreamEvent(
                                        kind="status",
                                        text="generating",
                                        meta={
                                            "phase": "generating",
                                            "ttft_ms": ttft_ms,
                                        },
                                    )
                                full.append(piece)
                                yield StreamEvent(kind="token", text=piece)
                            if chunk.get("done"):
                                prompt_tokens = chunk.get("prompt_eval_count")
                                completion_tokens = chunk.get("eval_count")
                                eval_duration_ns = chunk.get("eval_duration")
                                prompt_eval_duration_ns = chunk.get(
                                    "prompt_eval_duration"
                                )
                                load_duration_ns = chunk.get("load_duration")
                                ok = True
                                break
                        break
        except httpx.ConnectError:
            error_code = "unreachable"
            yield StreamEvent(
                kind="error",
                text="unreachable",
                meta={"error_code": "unreachable", "url": self.base_url},
            )
        except httpx.TimeoutException:
            error_code = "timeout"
            yield StreamEvent(
                kind="error", text="timeout", meta={"error_code": "timeout"}
            )
        except Exception:
            error_code = "ollama_error"
            yield StreamEvent(
                kind="error",
                text="ollama_error",
                meta={"error_code": "ollama_error"},
            )
        finally:
            latency_ms = int((time.monotonic() - t0) * 1000)
            eval_duration_ms = None
            prompt_eval_duration_ms = None
            load_duration_ms = None
            if eval_duration_ns and completion_tokens:
                eval_tps = round(
                    completion_tokens / (eval_duration_ns / 1e9), 2
                )
                eval_duration_ms = int(eval_duration_ns / 1e6)
            if prompt_eval_duration_ns and prompt_tokens:
                prompt_tps = round(
                    prompt_tokens / (prompt_eval_duration_ns / 1e9), 2
                )
                prompt_eval_duration_ms = int(prompt_eval_duration_ns / 1e6)
            if load_duration_ns:
                load_duration_ms = int(load_duration_ns / 1e6)
            ops_log(
                event="ollama",
                msg="request",
                story_id=story_id,
                job_type=job_type,
                ok=ok,
                error_code=error_code,
                latency_ms=latency_ms,
                ttft_ms=ttft_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                http_status=200 if ok else None,
                num_ctx=num_ctx,
                num_batch=num_batch,
                think=think_flag,
                stream=True,
                eval_tps=eval_tps,
                prompt_tps=prompt_tps,
                eval_duration_ms=eval_duration_ms,
                prompt_eval_duration_ms=prompt_eval_duration_ms,
                load_duration_ms=load_duration_ms,
                ctx_changed=ctx_changed,
            )

        if ok:
            yield StreamEvent(
                kind="done",
                text="".join(full),
                meta={
                    "latency_ms": int((time.monotonic() - t0) * 1000),
                    "ttft_ms": ttft_ms,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "num_ctx": num_ctx,
                    "num_batch": num_batch,
                    "think": think_flag,
                    "eval_tps": eval_tps,
                    "prompt_tps": prompt_tps,
                    "load_duration_ms": (
                        int(load_duration_ns / 1e6) if load_duration_ns else None
                    ),
                    "ctx_changed": ctx_changed,
                },
            )

    async def chat_once(
        self,
        messages: list[dict[str, str]],
        *,
        job_type: str,
        story_id: str,
        options: dict[str, Any] | None = None,
        format_json: bool = False,
        model: str | None = None,
        think: bool | None = None,
    ) -> tuple[str, dict[str, Any]]:
        text = ""
        meta: dict[str, Any] = {}
        async for ev in self.chat_stream(
            messages,
            job_type=job_type,
            story_id=story_id,
            options=options,
            format_json=format_json,
            model=model,
            think=think,
        ):
            if ev.kind == "done":
                text = ev.text
                meta = ev.meta
            elif ev.kind == "error":
                raise OllamaError(ev.meta.get("error_code") or "ollama_error")
        return text, meta


# Process default
client = OllamaClient()
