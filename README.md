# Story Builder

**Local-first, encrypted fiction workshop** — a web app that owns your story structure and memory, then asks a home **Ollama** model to do one job at a time (intake, cast, outline, chapter drafts, continuity). Optional **Kokoro** text-to-speech reads chapters aloud.

Designed for a home LAN: app + vault on a small always-on host (e.g. Raspberry Pi), LLM and TTS on a GPU/CPU PC.

---

## What you get

| Area | Features |
|------|----------|
| **Vault** | Per-story **SQLCipher** DB; password (or optional passwordless) unlock; idle auto-lock (~30 min); soft-delete (inactive) |
| **Intake** | Canon essentials + optional fields; chat → **Apply** → fields; **Save canon** for AI packs |
| **Cast** | People list + sheet; Add / autosave edit / Remove; optional appearance/secret/arc |
| **Outline** | Ordered chapters; insert / ↑↓ reorder / delete; purpose / turn / optional hook & subplot tags |
| **Chapter** | **Plan** (scene card + beats) → **Write** (draft, revise via chat, versions, Continue on cutoff) → **Save chapter** |
| **Manuscript** | Collapsed official chapters; Edit / **Read aloud**; import existing prose; **Export…** Markdown (plaintext warning) |
| **Continuity** | Rolling notes + editable per-chapter summaries; Apply suggested notes deltas after Save |
| **AI** | Prompt compiler with strict context packs; SSE streaming; context meter; Apply + Undo; AI log |
| **TTS** | Read aloud on Manuscript + Draft via **Pi → Kokoro** streaming proxy |

**Not in v1:** whole-book continuous read-aloud, TLS by default, phone-first layout, side-by-side Apply diffs, kanban outline.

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

Full product notes: [`story-builder-app.md`](./story-builder-app.md). Builder / SSHFS notes: [`BUILDER.md`](./BUILDER.md).

---

## Requirements

- **Python 3.11+** (3.13 tested)
- **SQLCipher** available to `sqlcipher3` (system libs + pip package)
- Network access to:
  - **Ollama** OpenAI-compatible chat API (default `http://192.168.1.29:11434`)
  - Optional **Kokoro-FastAPI** (`http://…:8880`, `/v1/audio/speech`)
- A desktop browser (Chromium recommended for streaming TTS)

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

1. **+ New story** (set a strong password — or passwordless for a desk machine you trust).
2. Settings → confirm Ollama URL / model; optional Kokoro URL → **Test Ollama** / **Test TTS**.
3. Work **Intake → Cast → Outline → chapter Plan/Write → Save chapter → Manuscript**.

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
- `*.sqlite`, `*.db`
- `*.vault.json`
- `.env`

**Do not** force-add those paths. If you already created stories locally, they stay only on that machine (or your backups).

### Backup (recommended)

Copy the opaque encrypted files (each story DB + matching `.vault.json`) and optionally `app.sqlite`. Treat them as sealed blobs. Losing the password still means the story is unreadable.

Override storage location:

```bash
export STORY_DATA_DIR=/var/lib/story_generator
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
| `STORY_HOST` / `STORY_PORT` | `0.0.0.0` / `8765` | Bind address |

Ollama / TTS URLs can also be edited in **Settings** (stored in the local registry DB, still under `data/`).

---

## Using the app (short tour)

1. **Intake** — Talk in chat, **Apply** to fill fields, edit, **Save canon**.
2. **Cast** — Add people; fields autosave; optional sheet fields behind **Show optional**.
3. **Outline** — Build the chapter list; open a chapter when ready.
4. **Plan** — Scene card + beats (concrete events, not prose).
5. **Write** — Draft from beats / paste / revise in chat; **View older versions…**; **Save chapter** promotes to Manuscript and refreshes Continuity summary.
6. **Manuscript** — Read official text; **Read aloud**; **Export…** (plaintext Markdown warning).
7. **More → Continuity** — Rolling notes + hand-editable summaries; Apply AI note deltas when offered.
8. **Lock** — Wipes in-memory keys; content stays encrypted on disk.

Field help (**?**), Expand editors, and B/I/list markdown helpers are available on long fields.

---

## Security (read this)

- **Forgotten password cannot be recovered.**
- Ops logs are **content-banned** (no prompts/prose/passwords).
- Export and TTS intentionally handle plaintext **only** for that user action / request.
- Trusted LAN HTTP is the v1 default; add TLS if the network is not trusted.

See [`SECURITY.md`](./SECURITY.md).

---

## Development & tests

```bash
source .venv/bin/activate
pytest -q
```

Layout:

```text
app/           FastAPI app, static UI, crypto, AI compiler, TTS client
data/          Runtime only (gitignored)
tests/         Pytest
ui-mocks/      Approved UX mocks
phase-0/       Schema / jobs / budgets / logging freeze
story-builder-app.md   Full product + pack specification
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
