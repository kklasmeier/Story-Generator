# Story Builder

**Local-first story workshop** — a web app that owns your story structure and memory, then asks a home **Ollama** model to do one job at a time (intake, cast, outline, beat plan, segment drafts, continuity). Optional **Kokoro** text-to-speech reads chapters aloud.

### How the workshop works

Story Builder is built around **Mag-Mell-class** storytelling models: they write strongest in **short, focused prose units**, not long one-shot chapters. The app mirrors that strength with a beat-first workflow:

1. **Beat** — a small planning unit (label + brief) that says what this moment must do.
2. **Segment** — the prose written for one beat; this is the **atomic write unit**. Draft, extend, revise, or paste one segment at a time.
3. **Chapter** — ordered segments stitched in beat order. Working preview shows the assembled chapter; **Save Chapter** promotes it into the manuscript.
4. **Story** — saved chapters in outline order become Manuscript / Full story, with Continuity (rolling notes + character evolution) carrying state forward.

Progress between segments uses **short summaries**, not the full prior prose, so each new write stays focused. Forms (outline, beats, cast) are the source of truth; chat proposes structured updates you **Apply**. Partial planning is normal — you can draft chapter 1 before the whole book is outlined.

Designed for a home LAN: app + vault on a small always-on host (e.g. Raspberry Pi), LLM and TTS on a GPU/CPU PC.

**Current workflow (schema v2):** slim Intake/Cast → Outline chapters → **ordered beats** → **write one segment per beat** → segment summaries feed the next write → **Save Chapter** → Manuscript / Full story + Continuity (rolling notes + character evolution).

Product/pack source of truth: [`docs/functional-spec-segment-workflow.md`](./docs/functional-spec-segment-workflow.md). Longer historical notes: [`story-builder-app.md`](./story-builder-app.md). Builder / SSHFS notes: [`BUILDER.md`](./BUILDER.md).

---

## What you get

| Area | Features |
|------|----------|
| **Vault** | Per-story **SQLCipher** DB; password (or optional passwordless) unlock; idle auto-lock (~30 min); soft-delete (inactive) |
| **Intake** | Four fields only: working title, logline, tone, rating — chat → **Apply**, or hand-fill |
| **Cast** | Name, nicknames, role, personality, relationships — Add / autosave / Remove; chat → Apply (delta) |
| **Outline** | Ordered chapters (title, purpose, chapter summary); insert / reorder / delete; refresh summary from prose |
| **Chapter · Plan beats** | **Chapter setup** (saved brief); ordered beats (label, brief, optional notes); chat → Apply (never wipes beats that already have writing) |
| **Chapter · Write segments** | One beat at a time: Draft / Keep going / Paste / revise; beat summary; working chapter preview; **Save Chapter** |
| **Manuscript / Full story** | Saved chapters only; Edit; **Read aloud** (chapter queue, from selection); import; **Export…** (md / txt / pdf) |
| **Continuity** | Rolling notes + **character evolution** (as-of last saved chapter); one-shot after Save Chapter → Apply |
| **AI** | Strict context packs; SSE streaming; context meter; Apply + Undo; AI log; optional draft self-review |
| **TTS** | Kokoro via app proxy; chunked streams; Pause / −15s / Restart; Full story from-here + from selection |
| **Shell** | Adaptive UI — desktop chat/work split; mobile tab bar + Chat chip |

**Not in scope:** multi-user/cloud, TLS by default, scene cards, legacy whole-chapter write, kanban outline.

---

## Architecture (typical home setup)

```text
Browser (LAN)
    │
    ▼
piOther / app host          Windows PC (or any LAN box)
  FastAPI + static UI         Ollama  :11434
  Encrypted story DBs         Kokoro  :8880  (CPU Docker OK)
  data/app.sqlite registry
```

| Role | Runs | Does **not** hold |
|------|------|-------------------|
| App host | Story Builder, SQLCipher files | Your Ollama weights |
| PC | Ollama + optional Kokoro | Story vault / passwords |

While the model generates or TTS speaks, that process sees **plaintext in RAM** for the request (same as any local LLM). Story Builder does **not** store that plaintext on the PC disk.

---

## Requirements

- **Python 3.11+** (3.13 tested)
- **SQLCipher** available to `sqlcipher3` (system libs + pip package)
- Network access to:
  - **Ollama** OpenAI-compatible chat API (default `http://192.168.1.29:11434`)
  - Optional **Kokoro-FastAPI** (`http://…:8880`, `/v1/audio/speech`)
- A desktop or mobile browser (Chromium recommended for streaming TTS)

---

## Quick start

```bash
git clone <your-repo-url> story_generator
cd story_generator

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Optional: point at your machines
export OLLAMA_BASE_URL=http://192.168.1.29:11434
export OLLAMA_MODEL=your-model-tag
export TTS_BASE_URL=http://192.168.1.29:8880

uvicorn app.main:app --host 0.0.0.0 --port 8765
```

Open `http://<app-host>:8765`.

1. **+ New story** (strong password — or passwordless on a desk machine you trust).
2. Settings → confirm Ollama URL / model; optional Kokoro URL → **Test Ollama** / **Test TTS**.
3. Work **Intake → Cast → Outline → Plan beats → Write segments → Save chapter → Manuscript / Full story**.

Schema is **v2 (segment / beat-first)**. Pre-cutover story DBs are not migrated — start a new story after upgrading.

---

## Database: created on first run — **not** in Git

### Will a fresh install create the DB?

**Yes.**

| When | What happens |
|------|----------------|
| **App starts** | Creates `STORY_DATA_DIR` (default `./data`) and `data/stories/` |
| **First registry use** | Creates empty `data/app.sqlite` (story list + settings) |
| **You create a story** | Creates a **new encrypted** file under `data/stories/` plus a small vault sidecar |

You do **not** need to commit or seed any database. A clone + `pip install` + `uvicorn` is enough; the vault appears when you create stories in the UI.

### Keep vaults off GitHub

`.gitignore` already excludes:

- `data/` (entire runtime directory)
- `backups/` (dated copies from the backup script)
- `*.sqlite`, `*.db`
- `*.vault.json`
- `.env`

**Do not** force-add those paths. If you already created stories locally, they stay only on that machine (or your backups).

### Backup (recommended)

Copy the opaque encrypted files (each story DB + matching `.vault.json`) and optionally `app.sqlite`. Treat them as sealed blobs. Losing the password still means the story is unreadable.

A daily helper is included:

```bash
# Keeps newest 10 dated folders under ./backups/YYYY-MM-DD/
./scripts/backup-data.sh

# Example cron (on the data host), 03:15 local:
# 15 3 * * * /home/pi/story_generator/scripts/backup-data.sh
```

Override storage location:

```bash
export STORY_DATA_DIR=/var/lib/story_generator
export STORY_BACKUP_DIR=/var/lib/story_generator_backups   # optional
```

If Plan Apply ever wiped segment prose (fixed: written beats are preserved), you can dump draft text from the AI log / morning backup without changing the live story:

```bash
.venv/bin/python scripts/recover_lost_segments.py
# writes recovery_out/<story-id>/ — check from_ai_log/ first
```

---

## Configuration

| Variable | Default | Purpose |
|----------|---------|---------|
| `STORY_DATA_DIR` | `./data` | Registry + story DBs |
| `OLLAMA_BASE_URL` | `http://192.168.1.29:11434` | LLM host |
| `OLLAMA_MODEL` | (project default model tag) | Model name |
| `OLLAMA_THINK` | off | Thinking models (slower) |
| `TTS_BASE_URL` | `http://192.168.1.29:8880` | Kokoro |
| `TTS_VOICE` | `af_bella` | Kokoro voice |
| `IDLE_LOCK_MINUTES` | `30` | Auto-lock after idle |
| `PIN_NUM_CTX` | `32768` | Stable Ollama context window for all jobs |
| `STORY_HOST` / `STORY_PORT` | `0.0.0.0` / `8765` | Bind address |

Ollama / TTS URLs, idle lock, and draft self-review can also be edited in **Settings** (stored in the local registry DB under `data/`).

---

## Using the app

### Core idea

**Forms are the source of truth.** Chat proposes; you review and **Apply** (or type by hand — both are equal on Intake and Cast). The AI only sees a **lean context pack** for the current job — not your whole book — so later drafts stay focused.

Typical loop:

```text
Intake → Cast → Outline
       → open a chapter
       → Plan beats (Chapter setup → draft beats → Apply)
       → Write segments (one beat at a time → beat summary → next)
       → Save Chapter → Continuity Apply
       → Manuscript / Full story (read aloud, export)
```

Partial outlines and incomplete beat lists are fine. You do not need the whole book planned before writing chapter 1.

### Unlock & lock

- Home list shows your stories. **Unlock** with the story password (or one-click **Open** if passwordless).
- **Lock** (or idle auto-lock) wipes keys in memory. Files on disk stay encrypted; forgotten passwords cannot be recovered.
- Field help (**?**), Expand on long editors, and B / I / list helpers are available where useful.

### Chat & Apply

- Left (desktop) or Chat chip (mobile): talk to the model for the **current section**.
- **Apply** / **Apply beats to list** / etc. runs an extract job that writes structured updates into the forms.
- **Undo** (when shown) reverts the last Apply.
- Writing segments does **not** use Plan-beats chat history — only the beat brief (and prior beat summaries), so plan talk cannot override the form.

---

### 1. Intake

Fill the four essentials (hand-fill or chat → Apply):

| Field | Role |
|-------|------|
| Working title | Name of the story |
| Logline | One-breath “what it’s about” |
| Tone | Voice / feel |
| Rating | `pg` · `pg13` · `r` · `explicit` |

Nothing else belongs on Intake. Extra color goes inside logline or tone.

---

### 2. Cast

Add people as rows. Each sheet has:

- **Name** (full name is fine in one field)
- **Nicknames**
- **Role**
- **Personality** (baseline how they act / sound)
- **Relationships** (how they relate to others)

Fields autosave. Chat can propose new or changed people → **Apply** (delta — should not re-dump the whole cast).  
Later chapters use **Continuity → character evolution** for “who they are *now*” after saves — that does not replace the baseline Cast sheet unless you edit Cast yourself.

---

### 3. Outline

Build an ordered chapter list. Each row has:

- **Title**
- **Purpose** — what this chapter is for
- **Chapter summary** — short plan/intent (fuels early beat proposals; you can **refresh from prose** later so it matches what you wrote)

Insert, reorder (↑↓), or delete empty chapters. Open a chapter to enter the chapter workspace.  
**Saved** vs **Working** badges: a chapter only appears in Manuscript / Full story after you **Save Chapter**.

---

### 4. Plan beats (step 1 in the chapter)

When a chapter has no beats yet (or you want to reshape them):

1. **Chapter setup** — Write (or paste) your long planning brief here. It **autosaves** on the chapter. This is what you used to dump into chat for ~30 minutes; keep it in the form instead.
2. In chat, ask something like: *“Draft beats from the chapter setup.”*
3. Review the reply, then **Apply beats to list**.
4. Edit each beat’s **label**, **brief**, and optional **notes**:
   - **Brief** is what Draft uses (should be detailed — multi-line / bullets — not a vague one-liner).
   - **Notes** are Keep-going reminders only; they are **not** sent in the Draft pack.
5. Reorder beats = reading order of the chapter.

**Important:** Apply keeps beats that already have segment prose or a beat summary. Empty unused beats may be replaced; written work is not wiped. Prefer including existing `beat_id`s when the AI updates the list.

When the list looks right → **Write segments**.

---

### 5. Write segments (step 2 in the chapter)

One beat at a time:

1. Select a beat on the strip (status: Not started / Started / Finished).
2. Read **This beat’s plan** (label + brief).
3. Produce prose:
   - **Draft with AI** — fresh segment from the brief (+ prior beat summaries, cast, continuity).
   - **Keep going** — continue from the end of this beat’s prose (optional direction).
   - **Paste my writing…** — your own text.
   - Chat revise — feedback only for this segment (Apply revision when offered).
4. After drafting, fill **Beat summary** (short recall of what happened). The **next** beat’s draft uses these summaries — not the full prior prose.
5. **Preview chapter** shows all segments appended in beat order (working view).
6. When the chapter is ready for the book: **Save Chapter**.

Save Chapter:

- Promotes assembled segment prose into **Manuscript / Full story**.
- Offers a **Continuity** update (rolling notes + character evolution). **Apply** it before planning later chapters so those packs see current character state.

Optional: on Outline, **Refresh summary from prose** so the chapter summary matches what you actually wrote.

---

### 6. Manuscript & Full story

| View | What you see |
|------|----------------|
| **Manuscript** | Saved chapters as collapsible cards |
| **Full story** | Continuous read of saved chapters in outline order |

From either view you can **Edit** (opens Write segments), **Read aloud**, or **Export…** (Markdown / text / PDF — plaintext leaves the device; confirm the warning).

**Read aloud**

- Per chapter, or **from here** onward (Full story).
- **Read from selection** — select text (or place the cursor in a draft segment), then start from there.
- Transport: Pause / Resume, −15s, Restart, Stop. Long chapters are chunked so playback stays stable.

---

### 7. Continuity

Book-level memory (not a second chat thread):

- **Rolling notes** — freeform facts (who knows what, time, open threads, props, injuries, …).
- **Character evolution** — per cast member, “as of end of chapter N,” updated after Save Chapter.

Apply Continuity after each Save before you rely on it in later Plan / Write packs. You can also edit notes by hand.

To **rebuild Continuity from all Saved chapters** (auto-Apply, prints how notes/evolution grow, writes a markdown report):

```bash
cd /home/pi/story_generator   # on the data host
.venv/bin/python scripts/rebuild_continuity.py --reset
# STORY_ID=… STORY_PASSWORD='…' .venv/bin/python scripts/rebuild_continuity.py --dry-run
```

---

### 8. Settings & AI log

- **Settings** — Ollama URL / model, Kokoro URL, idle lock, optional draft self-review (second pass after Draft / Keep going for continuity and physical sense).
- **AI log** — recent jobs (encrypted payloads). Useful if you need to recover draft text; see `scripts/recover_lost_segments.py` under Backup above.

---

### Tips that save pain

- Put chapter detail in **Chapter setup** and rich text in each beat **brief** — Draft never sees Plan chat or beat notes.
- After Save Chapter, **Apply Continuity** before outlining the next chapter.
- Don’t expect Apply on Plan beats to delete written segments; if you must remove a drafted beat, delete it explicitly on the Plan list (confirm).
- Hard-refresh after app updates when static assets bump (`app.js?v=…`).

---

## Security (read this)

- **Forgotten password cannot be recovered.**
- Ops logs are **content-banned** (no prompts/prose/passwords).
- Export and TTS intentionally handle plaintext **only** for that user action / request.
- Trusted LAN HTTP is the default; add TLS if the network is not trusted.

See [`SECURITY.md`](./SECURITY.md).

---

## Development & tests

```bash
source .venv/bin/activate
pytest -q
```

Layout:

```text
app/                 FastAPI app, static UI, crypto, AI compiler, TTS client
data/                Runtime only (gitignored)
backups/             Dated data copies from backup-data.sh (gitignored)
scripts/             backup-data.sh, recover_lost_segments.py, …
tests/               Pytest
docs/                Functional spec (segment workflow)
ui-mocks/            Approved desktop + mobile UX mocks
phase-0/             Schema / jobs / budgets / logging freeze
story-builder-app.md Historical product notes (prefer docs/functional-spec-…)
```

Contribution guide: [`CONTRIBUTING.md`](./CONTRIBUTING.md).

---

## License

MIT — see [`LICENSE`](./LICENSE).

---

## Credits / stack

- **FastAPI** + **uvicorn**
- **SQLCipher** via `sqlcipher3`
- **Argon2id** (`argon2-cffi`) for password → DEK wrap
- **Ollama** for local LLM chat
- **Kokoro-FastAPI** for OpenAI-compatible speech
