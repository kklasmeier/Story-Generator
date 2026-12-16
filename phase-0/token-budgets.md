# Phase 0 — Token budgets & sampling

Aligned with app.md §7.5 and §14. Constants are code defaults (not Settings sliders).

---

## Windows (`num_ctx`)

| Profile | `num_ctx` | Jobs |
|---------|-----------|------|
| `structure` | **32768** (pinned with draft; avoids reload thrash) | intake/cast/outline/plan extract & chat, continuity, chapter_summary |
| `draft` | **32768** (matches OpenWebUI fiction model) | chapter_draft, chapter_continue, chapter_revise |

**Lab note (2026-12-15):** OpenWebUI fiction model uses `num_ctx: 32768`, `num_batch: 512`, and reaches ~16–21 eval tok/s when the PC runner is healthy (large prompts OK). App defaults mirror that + `think: false` + `keep_alive: 30m`. Do not bounce ctx every call. Temperature is not a speed lever.

Ollama server env `OLLAMA_NUM_CTX=8192` is overridden **per request** via options. `PIN_NUM_CTX=32768` forces one stable window for all jobs.

---

## Slice caps (approx tokens)

| Slice | Cap | Truncation order if over |
|-------|-----|--------------------------|
| system_role (+ style if prose) | 800 | rarely truncate; shorten style notes first |
| canon | 800 | trim optional fields; keep logline + hard nos |
| cast_whos_who | 600 | drop non-POV lines last |
| cast_sheet | 1000 | drop optional fields first |
| rolling_notes | 500 | keep newest bullets |
| chapter_row + scene_beats / outline slice | 800 | trim hooks/subplots first |
| summaries_tail | 600 | one summary if two don’t fit |
| draft (in pack for continue/revise) | fits remainder | never omit entirely for revise — fail job with “draft too large” instead |
| **Reserve for output** | **2048** structure / **4096** draft | hard reserve inside num_ctx |

Compiler: `pack_tokens + history_tokens + reserve <= num_ctx`.

---

## Thread history cap *T*

| Scope | *T* (messages) |
|-------|----------------|
| intake, cast, outline, continuity | **12** (6 turns) |
| chapter | **16** (8 turns) |

Drop **oldest** first. Never pull other threads.

---

## Meter thresholds (UI)

| Level | Pack / window |
|-------|----------------|
| OK | < 70% |
| Warn | ≥ 70% |
| Critical | ≥ 90% |

Also warn when `pack + draft + reserve > num_ctx` for draft jobs (reply headroom).

---

## Sampling defaults

| Job class | temperature | top_p | top_k | repeat_penalty | presence_penalty | num_batch | notes |
|-----------|-------------|-------|-------|----------------|------------------|-----------|-------|
| structure / JSON | 0.4 | 0.88 | 60 | 1.0 | 0 | **512** | `format: json`; same ctx as draft while pinned |
| draft / revise / continue / chat | **0.78** | **0.88** | **60** | **1.0** | **0.35** | **512** | mirrors OpenWebUI fiction model |
| summary extract | 0.4 | 0.88 | 60 | 1.0 | 0 | **512** | JSON |

`num_predict`: **8192** for draft/chat (OWUI); Continue if truncated.

---

## Estimator

Phase 1–2 may use a cheap char/4 heuristic for the meter; Phase 2+ may switch to a tokenizer. Meter must not block Send on estimate error — prefer warn.
