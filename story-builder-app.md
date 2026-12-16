# Story Builder App — Design Sketch & Handoff Notes

**Status:** UX approved · Phase 0–4 done (vault → Ollama → chapter UX → Kokoro read-aloud + export)  
**Date:** 2026-12-14 (build through Phase 2: 2026-12-15)  
**Owner intent:** Local-first story methodology app that uses a home Ollama model; app owns structure/memory; model fills one task at a time.  
**UI source of truth:** [`ui-mocks/`](./ui-mocks/). Runtime env: [`BUILDER.md`](./BUILDER.md). Gray sketch is inventory only.

---

## 1. Problem

Writing long-form fiction with a local LLM in a generic chat UI fails because:

- Context windows are limited (local hybrid GPU/RAM).
- Chat history is a poor source of truth.
- Users re-paste canon/outline/characters manually.
- Drafts become abstract, telegraphic, or lose continuity.
- “One big chat” cannot hold outline + all chapters + revise loops.

**Need:** An app that encodes a story-building *methodology* and carefully compiles small context packs for each AI call.

---

## 2. Goals

### Must have
- Guided flow: Intake → **Save canon** → Cast → Outline → Plan beats → Write → **Save chapter** → Continuity → Next chapter
- Local Ollama as the only required LLM backend
- Database as source of truth (not chat transcripts)
- Context compiler: each AI call gets a task-specific, budgeted prompt pack
- Structured extraction (JSON) for DB fields; free text for prose
- Works with existing home setup (see Environment)
- **Per-story password unlock** with **encryption at rest** for all story content
- **No plaintext story/chat/token content in logs** (app logs must be scrubbed or content-free)
- Chat history, drafts, prompts/responses retained by the app, and any stored token/usage artifacts that contain content — **encrypted**
- **Read aloud** on Manuscript (per official chapter) and on **Draft prose** — Kokoro on PC via piOther proxy (§6.6)

### Nice to have (later)
- Mobile-friendly UI (phone on LAN)
- Export (markdown / docx) — export is plaintext by user action only; warn before write
- Multiple projects/stories (each with its own password/key)
- Optional OpenWebUI-style chat for freeform exploration (secondary)

### Non-goals (v1)
- Cloud LLM dependency
- Multi-user collaboration / account recovery via vendor
- Image generation
- Guaranteeing perfect JSON without validation/retry
- Protecting story text **inside Ollama’s process memory during an active generation** (unavoidable for local inference; minimize retention)
- Passwordless unlock or server-side password storage

---

## 3. Environment (current lab setup)

Documented so implementers / builder agents wire correctly; do not hardcode secrets.

### 3.0 Dev vs run hosts (**read this first**)

This repo is edited from one machine and **runs on another**. Files are the same tree via SSHFS.

| Role | Hostname | LAN IP | Path | Notes |
|------|----------|--------|------|-------|
| **Edit / Cursor / agent workspace** | `pi5Desktop` | `192.168.1.42` | `/home/pi/Programming/story_generator` | SSHFS **mount** of the app host. Agents often sit here. |
| **App runtime + canonical disk** | `piOther` | `192.168.1.148` | `/home/pi/story_generator` | **Where the app and encrypted DB must run.** Source of truth on disk. |
| **LLM + TTS** | Windows PC | `192.168.1.29` | Ollama / Kokoro only | No app, no story DB |

```text
pi5Desktop (Cursor agent edits here)
   /home/pi/Programming/story_generator
            │  fuse.sshfs
            ▼
piOther (app + SQLCipher DB live here)
   /home/pi/story_generator
            │  HTTP to Ollama/TTS
            ▼
PC 192.168.1.29 :11434 / :8880
```

**Builder-agent rules**
1. Treat **`piOther:/home/pi/story_generator`** as the real project root. The path on `pi5Desktop` is only a mount.
2. **Run the app, venv, pip, pytest, uvicorn/systemd, and DB files on `piOther`** — not as long-running services on `pi5Desktop`.
3. Editing via the mount is fine. If a tool misbehaves on SSHFS (locks, watchers, native builds), **SSH to `piOther`** and run there:  
   `ssh pi@192.168.1.148` then `cd /home/pi/story_generator`.
4. Do **not** assume `localhost` Ollama on either Pi — Ollama is on the **PC** (`192.168.1.29`).
5. Do **not** put the encrypted story DB on the PC or on `pi5Desktop` local disk outside this mount.
6. Confirm mount if unsure: `findmnt -T .` should show `pi@192.168.1.148:/home/pi/story_generator` when cwd is the workspace on `pi5Desktop`.

Also see [`BUILDER.md`](./BUILDER.md) for a short agent checklist.

### 3.1 LLM / TTS host

| Component | Detail |
|-----------|--------|
| Host (LLM + TTS) | Windows PC on LAN (`192.168.1.29`) |
| LLM | Ollama `0.40.21` — `http://192.168.1.29:11434` |
| Story model | `richardyoung/qwen4-35b-a3b-rebel-think-uncensored:Q5_K_M` (MoE; fast for size; hybrid offload) |
| Models path | `D:\OllamaModels` |
| GPU / RAM | RTX 4080 Laptop ~12GB VRAM + ~128GB system RAM |
| OpenWebUI | Docker `:3000` (reference UI only; **app should call Ollama directly**) |
| TTS | Kokoro-FastAPI **CPU** Docker on PC `:8880` — OpenAI-compatible `/v1/audio/speech` (PC must be up for read-aloud) |

### 3.2 Target deployment stack (locked intent)

```text
[ Browser on phone / laptop / Pi ]
            |
            v
[ piOther — 192.168.1.148 ]
  - Story Builder website (UI)
  - App backend / API
  - Encrypted database (stories, chapters, chat)  ← PC has NO access to DB
  - Session unlock / crypto keys stay on piOther
            |
            +-----> Ollama on PC :11434   (generate/revise — PC receives prompt text in RAM only)
            |
            +-----> Kokoro on PC :8880    (read aloud — Pi sends chapter text; PC returns audio)
```

**Who owns what**
- **piOther:** app, website, database, clients hitting the site — source of truth for encrypted stories  
- **pi5Desktop:** convenient edit mount only — not the production runtime  
- **PC:** Ollama model + Kokoro TTS only — **no Story Builder app, no story database**  
- **Read aloud:** unlocked session on piOther decrypts chapter → backend (preferred) sends text to Kokoro → audio streams to the browser. PC only hears/speaks what it was sent for that request  
- **LLM calls:** same idea — piOther sends compiled prompts to Ollama; PC does not read the DB  

**Honest transient exposure:** While generating or speaking, the PC process sees that plaintext in memory (unavoidable for local inference/TTS). It is not stored in the Story Builder DB on the PC.

**Config:** `OLLAMA_BASE_URL=http://192.168.1.29:11434`, `TTS_BASE_URL=http://192.168.1.29:8880` (or hostnames). Prefer piOther **backend proxy** for TTS (not browser→Kokoro direct) for CORS and so ciphertext never leaves the unlocked session incorrectly.

### Relevant Ollama defaults already tuned on PC (User env)
- `OLLAMA_NUM_CTX=8192` (global default)
- `OLLAMA_FLASH_ATTENTION=1`
- `OLLAMA_KV_CACHE_TYPE=q8_0`
- `OLLAMA_MAX_LOADED_MODELS=1`
- `OLLAMA_KEEP_ALIVE=30m`
- `OLLAMA_NUM_PARALLEL=1`

**App note:** Per-request `options.num_ctx` can override for specific jobs; prefer lean packs over maxing context. Fiction experiments used up to 32k successfully but quality/speed are better with smaller working sets.

---

## 4. Core design principle

> **The database is memory. The model is a specialist hired for one task. The app is a context compiler.**

- Never send the whole project into one prompt.
- Chat can *feel* continuous; under the hood each action is a fresh curated call.
- Field edits **autosave** to the encrypted DB. **Save chapter** / **Save canon** promote official manuscript text and AI-pack canon (see §14). Unapplied AI chat output is ephemeral until Apply.
- Locked stories are ciphertext at rest; plaintext exists only in memory after password unlock for an active session.

---

## 5. Security & encryption (must have)

### 5.1 User experience
- **Create story:** user sets a story password (with confirmation). App derives encryption keys; story is created in locked-capable form from the start.
- **Open story:** user must supply the password before any canon/cast/chapters/chat decrypt and render.
- **Lock story / lock app:** wipe decrypted material from memory (best effort); require password again.
- **Wrong password:** fail closed; no partial plaintext, no “hint” from decrypted blobs.
- **Password loss:** data is unrecoverable (document clearly at create time). No cloud reset.

### 5.2 What must be encrypted at rest
Encrypt all sensitive story payloads, including at minimum:
- Canon, style rules, rating/genre and other story metadata that reveals content
- Character sheets and who’s-who text
- Chapter outline fields, beats, prose, feedback, version history
- Continuity notes and chapter summaries
- Intake/chat message history stored by the app (**required** — see §5.4a)
- Per-thread AI interaction records for troubleshooting (**required**, encrypted — compiled prompt pack + model output + metadata)
- Export staging files (prefer not to leave unencrypted temp files; delete after use)

**Allowed plaintext at rest (examples):**
- Story id (UUID)
- Opaque encrypted blob envelope metadata (salt, kdf params, cipher id, nonce/iv, version)
- Non-content prefs: Ollama base URL, model id, UI theme
- Locked/unlocked is a session state, not a DB secret

**Display title:** Prefer encrypting the real title. UI story list may show a user-chosen **label** that is also encrypted, or a non-sensitive placeholder (“Story 1”) until unlock — decide in implementation; default = **encrypt title**, show “Locked story” + date until unlocked.

### 5.3 Cryptography sketch (implementer may refine, not weaken)
- **KDF:** Argon2id (preferred) or scrypt — per-story random salt; parameters documented and versioned
- **Key hierarchy:** password → KDF → story master key (SMK); SMK wraps per-story data key(s); support key rotation later
- **Cipher:** AES-256-GCM or XChaCha20-Poly1305 for field/blob encryption; include auth tag; bind AAD to story id + field/table version where practical
- **Never store the password** or SMK at rest
- **Session:** keep SMK/data keys in memory only while unlocked; zeroize on lock/logout/timeout
- **DB approach (pick one in Phase 0, document choice):**
  - **A (preferred for v1 clarity):** SQLCipher / encrypted SQLite database file per story (or per vault), opened with key derived from password
  - **B:** Normal SQLite/Postgres with encrypted payloads in columns (`ciphertext`, `nonce`, `kdf_salt` on story row)
- App-level encryption is mandatory either way; do not rely on full-disk BitLocker alone (defense in depth OK, not sufficient for this requirement)

### 5.4 Logging & telemetry — zero content **in server/file logs**
Hard rules for implementers:
- **Do not write** prompts, completions, chat, canon, prose, passwords, or keys to **application log files**, stdout dumps, or telemetry
- Structured **ops** logs may include: timestamp, request id, job_type, story id (UUID only), success/fail, latency, token *counts* **without** content
- Disable verbose HTTP dumps in production defaults
- No crash reporters that upload local data without explicit opt-in (default off)
- Assume Ollama may write its own server logs; keep Ollama debug off; residual host risk

### 5.4a In-story chat & AI debug history (**required**, encrypted DB — not log files)

User wants to **see what the AI was sent and what came back**, inside the opened story, for troubleshooting.

**Chat threads**
- Every scoped chat (Intake, Cast, Outline, Continuity, per-chapter, etc.) is a **thread** row owned by the story
- Each user/assistant turn is a **`chat_messages`** row attached to that thread (role, timestamp, encrypted content)
- Visible in the normal chat panel while unlocked (scroll history for that section)

**AI interaction log (troubleshoot view)**
- Each Ollama call also writes an **`ai_interactions`** (or `ai_runs`) record attached to the same thread (and story/chapter ids)
- Store **encrypted**:
  - job_type (`chat`, `apply_plan`, `write_chapter`, `revise`, `extract_json`, …)
  - compiled **system + pack + messages** actually sent (or a faithful reconstruction)
  - raw **model output**
  - options used (`num_ctx`, temperature, format/json flag, model name)
  - latency, token counts if available, success/error
- **UI (unlocked story only):** e.g. “AI log” / “Troubleshoot” on the section or story shell
  - list interactions for current thread / chapter
  - expand one row → see pack + reply (read-only)
  - never available on locked story list; wiped from memory on lock
- This is **database content for the user**, not plaintext files on disk outside the encrypted store

**Retention:** keep for the life of the story (or user “clear AI log” later). Do not mirror into server logs.

### 5.5 Runtime / LAN caveats (honest scope)
- While generating, prompt text is sent to **local Ollama** over HTTP on the LAN/host — use `127.0.0.1` when UI and Ollama are on the same machine; if phone/UI is remote on LAN, use HTTPS or tunnel carefully in later phases (v1 may be desktop-only for quieter threat model)
- Decrypted story exists in app memory while unlocked; OS swap/crash dumps are residual risk — document; optional “lock on idle” timer
- TTS (Kokoro) also receives plaintext if used — same trust boundary as Ollama (local); do not log TTS request text

### 5.6 Tests the build must include
- Create story → kill app → verify DB/files contain no plaintext samples of known strings
- Wrong password cannot open
- Logs from a draft/revise session contain no chapter substrings
- Lock/logout clears ability to read story without password (including API routes)

---

## 6. User flow (product)

```text
Intake conversation
    → Edit essentials → Save canon (re-save anytime)
    → Cast (who’s who + sheets; Add / edit autosave / Remove)
    → Chapter outline (book-level; autosave; Delete with confirm)
    → Story Build loop (per chapter):
          Plan beats → Write draft → revise in chat → Save chapter
          → Continuity summary update
    → Next chapter (Manuscript for reading; collapsed chapters, expand to read)
```

### 6.1–6.4 Field kit (writer-informed, kept simple)

Real novelists vary wildly. For *this* app we collect only what consistently helps **consistency + good AI drafts**, and hide the rest behind **Optional**.

**Principle:** If a field doesn’t change what the AI writes next or what you’ll forget later, skip it in v1.

#### Intake / Canon — **Essential**
| Field | Control | Why writers care (plain English) |
|-------|---------|----------------------------------|
| **Working title** | text | Something to call the project |
| **Logline** | **rich text**, auto-grow | The **basic story definition** in compressed form: who wants what, what’s in the way, stakes. Usually 1–3 sentences (can be a short paragraph). Not the whole outline — the spine. |
| **Genre** | text | Sets expectations (fantasy, thriller, romance…). Subgenre can sit in the same box. |
| **Tone** | text | How it should *feel* (grim, witty, tender…). |
| **POV** | text or select | Who tells it (1st / 3rd limited / etc.) and whether POV can rotate |
| **Tense** | **dropdown** | Almost always **Past** for novels; **Present** is a deliberate style choice (many YA/thriller experiments). Keep consistent unless you know why you’re breaking it. Options: `Past` (default), `Present`, `Mixed (advanced)`. |
| **Rating** | **dropdown** | Content boundary. Options: `PG`, `PG-13`, `R`, `Explicit` (labels can be refined). |
| **Story setting (overall)** | **rich text**, auto-grow | The **default world frame**: where/when the story lives (city, era, vibe). Not every location. |
| **Must haves** | **rich text**, auto-grow | Things that must appear or be true (bullets OK). |
| **Hard nos** | **rich text**, auto-grow | Things that must not appear (bullets OK). |

**Setting when the character travels:**  
- **Intake = overall story setting** (the world/frame).  
- **Chapter / scene card = local place** for that unit (`Place` on the scene card — already essential).  
- Optional later: a short **locations list** if many places repeat. v1: overall setting + per-chapter/scene place is enough.

**Logline vs everything else:**  
Yes — **logline is where the basic story is defined** for the app and the AI. Outline/chapters expand *how* it unfolds; cast expands *who*; logline stays the one-sentence (or short) promise of the book.

**Rich text fields (v1 decision):**  
Logline, Story setting, Must haves, Hard nos, rolling continuity notes, chapter summaries, draft prose, beats, and similar long fields use a **simple rich editor** (bold/italic + bullet/numbered lists + paragraphs). Prefer stored **Markdown** under the hood for encryption-friendly plain-ish text.

**Expandable long fields (required UX):**  
Long multiline fields must be comfortable to **read and edit**, not tiny locked boxes.
- **Auto-grow** with content (min ~2–3 lines)
- **Manual resize** (drag corner/edge) and/or an **Expand** control that opens a larger editor (modal or full-width tall panel)
- In expanded mode: easy scrolling, full toolbar, same spellcheck/rich text
- Collapse/done returns to the inline field without losing cursor content
- Applies at least to: logline, story setting, must haves, hard nos, beats, draft prose, continuity rolling notes, chapter summaries, pasted import prose

**Spellcheck:**  
Yes for a browser app — use the browser’s built-in spellcheck.  
- Native `<textarea>` / text inputs: spellcheck is **on by default** in major browsers (still set `spellcheck="true"` explicitly so nothing disables it).  
- **Rich / `contenteditable` editors do not always inherit this** — implementers must set `spellcheck="true"` on the editable surface (and not strip it in the editor library).  
- Respect OS/browser language dictionaries; no custom spell-engine required for v1.

#### Intake / Canon — **Optional** (collapsed in UI)
| Field | When it’s useful |
|-------|------------------|
| Themes | Only if you care about a message; many writers discover this later |
| Ending intention | Helpful if you already know tragic/bittersweet/hopeful |
| “Feels like” comps | e.g. “X meets Y” — quick taste signal for the AI |
| Extra style notes | Override the app’s default literary-readable style |

**Skip for v1:** full world bible, magic-system docs, research dossiers, marketing blurbs.

#### Cast — **Essential** (per character)
| Field | Why |
|-------|-----|
| **Name** | Identity |
| **Role** | Protagonist, antagonist, ally, mentor… |
| **Goal** | What they want *in the story* (external) |
| **Pressure** | What hurts or scares them / what they might do wrong (keeps them human). One short box — not a therapy file. |
| **Voice** | How they talk (one line). Huge for dialogue. |
| **POV?** | Can we narrate from their eyes? |
| **Who’s-who line** | One sentence for prompt packs |

#### Cast — **Optional**
| Field | When |
|-------|------|
| Appearance (2–3 details) | Only if looks matter to plot/recognition |
| Relationship notes | Useful once the cast grows |
| Secret | If the plot hinges on it |
| Arc note | “Starts X → ends Y” when you know it |

**Skip for v1:** childhood timelines, personality-test labels, inventory of possessions.

**How many characters?** Start with **3–6**. Add more only when a chapter needs them.

#### Outline (chapter list) — **Essential** (per chapter)
| Field | Why |
|-------|-----|
| **# / Title** | Navigation (number is derived from order, not hand-typed forever) |
| **POV** | Whose eyes (if more than one allowed) |
| **Purpose** | What this chapter is *for* (e.g. “force her to trust Kael”) — not a summary of scenes yet |
| **Turn** | What has changed by the end |

#### Outline — **list operations (required UX)**
- **Add at end** and **Insert between** chapters (expand the middle of the book without renumbering by hand)
- **Move up / Move down** (and preferably drag-and-drop later) to reorder
- After insert/reorder, **chapter numbers renumber automatically** (1…N)
- Open/workspace links follow the chapter id, not a fragile hard-coded number
- Outline fields **autosave** (no separate Save on the list)
- **Delete chapter** (confirm): removes Outline row + official Manuscript prose + Continuity summary for that chapter; remaining chapters renumber
- Purpose, Turn, Hook into next, Subplot tags = **multi-line** text areas

#### Manuscript / Full story (required screen)
- Separate nav section: **Manuscript** — read the book as one continuous piece
- Assembles **official (Save chapter)** prose in **current outline order** (same order as the chapter list)
- **Outline order is the single source of truth.** If you move chapter 2 to after chapter 5, the Manuscript view **automatically** shows that new sequence — there is no second “story order” to maintain
- Chapters start **collapsed** (title + one-line preview); user expands to read full prose
- Chapters with no official Save chapter yet show a placeholder (**Not drafted**) so gaps are obvious
- **Edit** opens Chapter workspace Write stage with **Save chapter** and **Cancel** — both return to Manuscript (Cancel does not promote a new official version; draft keystrokes still autosave)
- **Read aloud** (per chapter that has official prose): speaks **that chapter’s official Manuscript text** only — see §6.6
- **Import existing writing (required):** user can bring in chapters already written elsewhere
  - From Manuscript: **+ Add existing chapter**
  - Flow: choose insert position (end or between) → title (+ optional POV/purpose/turn) → paste prose into rich text → **Save into Manuscript**
  - Creates the outline row **and** the official prose in one step (so Manuscript shows it immediately) and queues a Continuity summary
  - Also available from Chapter workspace: **Paste my own writing** → autosaves as draft; **Save chapter** makes it official
  - After import, user can still open the chapter for beats/AI revise later; beats can be empty or AI-extracted optionally
- Optional later: export from this screen; filter official-only vs include working drafts; import multiple files at once

#### Outline — **Optional**
| Field | When |
|-------|------|
| Hook into next | Nice for cliffhangers; can wait |
| Subplot tags | Only if you’re juggling A/B plots consciously |

**Skip for v1:** full Save-the-Cat beat board, Snowflake 10-page expansion, act diagrams. A **numbered list of chapters with purpose + turn** is enough to draft.

#### Chapter workspace — **Essential**
| Field | Why |
|-------|-----|
| **Scene card:** place, goal, obstacle (+ POV/time) | Grounds the draft so it isn’t abstract |
| **Beats** (about 3–7 bullets) | Concrete events the chapter must hit |
| **Draft prose** | The writing |
| **Read aloud** (on draft) | Speaks the **current draft** via Kokoro — see §6.6 |

**Optional:** emotional shift label, word-count target.

##### How Chapter workspace is supposed to feel (happy path)
Keep this **simple** — chat first, then write, then save.

1. **Talk** — User describes what should happen in this chapter (chat, left panel; **Expand chat** for long briefs).  
2. **Fill plan** — AI proposes **scene card + beats**; user clicks **Apply plan to form** (or edits fields by hand).  
3. **Write** — Primary: **Write draft from beats** (AI). Or **Paste my own writing**.  
4. **Fix** — Edit the draft and/or ask the **chapter chat** → **Apply revision to draft**. If output stopped early → **Continue**.  
5. **Done** — **Save chapter** → official text in Manuscript + Continuity summary refresh. Save again later after more edits.

**UI rule:** Don’t dump every action as equal buttons. Use stages: **Plan → Write** only (no separate Accept/Finish page). Secondary actions (paste, continue, versions) stay quieter.

**Yes — the user does *not* have to fill scene card/beats manually.** Describing the chapter to the AI and applying its plan is the normal path; manual edit is always available.

#### Continuity — **Essential (keep loose)**
| Field | Why |
|-------|-----|
| **Rolling notes** | Freeform: who knows what, injuries, time passed, open threads (autosave) |
| **Per-chapter summary** (auto after Save chapter, editable) | Feeds future drafts without pasting full chapters |

**When chapter summaries refresh:**
- **Not** on every keystroke or draft revise — only when the chapter is **Save chapter**’d (or saved again)
- First **Save chapter** → AI generates the summary and saves it
- **Save chapter again** after a later edit → AI **replaces** that chapter’s summary to match the new official text (and can propose rolling-notes updates)
- While you’re still drafting/revising and have **not** saved the chapter officially, the Continuity summary stays as-is
- User can **edit the summary by hand** anytime; each saved chapter has its own **Regenerate…** if they want a fresh AI pass without changing prose
- Imported “Save into Manuscript” chapters also get a summary generated on import (or user pastes their own)

**Skip for v1:** formal timeline database, relationship graphs, inventory trackers.

### 6.5 Flow (approved UX)
1. Chat + fill **Intake essentials** → **Save canon** (re-save anytime)  
2. **Cast:** Add / select to edit (autosave) / Remove (confirm)  
3. Chat + build **chapter list** (purpose + turn; autosave; Delete with confirm)  
4. Per chapter: Plan beats → Write → revise in chat → **Save chapter** → summary into Continuity  

**UI:** Chat beside editable fields everywhere (see §12). Optional fields behind “Show optional.” Hi-fi: [`ui-mocks/`](./ui-mocks/).

### 6.6 Read aloud (required UX)

**Where (only these two places)**
| Place | Control | Text spoken |
|-------|---------|-------------|
| **Manuscript** | **Read aloud** on each chapter that has official prose | That chapter’s **official** Manuscript text (after Save chapter / import) |
| **Chapter → Write → Draft prose** | **Read aloud** next to the draft | The **current draft** field (autosaved keystrokes included) |

**Not required in v1:** whole-book continuous read-aloud, Cast/Intake/Outline read-aloud, Continuity notes.

**Gap chapters** (Not drafted): no Read aloud on Manuscript until there is official prose.

**How it works (runtime)**
1. Story must be **unlocked** on **piOther**.
2. User clicks **Read aloud** for one chapter or for the draft.
3. App decrypts that text in memory → **piOther backend** `POST`s plaintext to Kokoro on the PC (`TTS_BASE_URL`, OpenAI-compatible `/v1/audio/speech`) → audio streams/plays in the browser.
4. Browser does **not** call Kokoro directly (CORS + keep proxy as the trust boundary).
5. PC must be up; Kokoro is **CPU** Docker on `:8880`.

**UI while speaking**
| State | Copy / controls |
|-------|-----------------|
| Connecting | “Connecting to read-aloud on PC…” + **Stop** |
| Speaking | “Speaking chapter N…” or “Speaking draft…” + elapsed + **Stop** |
| Unreachable | “Can’t reach Kokoro at {URL}. Is the PC TTS container running?” + Retry |
| Stop / done | Clears status; audio stops |

**Rules**
- One read-aloud at a time; starting another stops the current one.
- Stop cancels the request / playback immediately.
- Do **not** write spoken text to ops logs (same content ban as Ollama).
- Idle lock: stop playback and tear down audio when the story locks.
- Implementation may ship UI first (disabled + “TTS not configured”) then wire Kokoro in Phase 4 — affordances stay as specified.

### 6.7 Chapter versions (required — minimal)

On **Write → Draft prose**, **View older versions…** opens a panel (modal or side sheet).

**What the user can do**
1. **See** a list of older versions for this chapter (newest first): timestamp + label (`Official` after Save chapter, or `Draft checkpoint` if taken before an AI write/revise — implementer may only snapshot on Save chapter in the thinnest build).
2. **Select** one → **read** the full prose (read-only).
3. **Restore** the selected version into the **current draft** (with confirm).

**Restore rules**
- Restore copies that snapshot’s text into the live draft field and **autosaves** as draft.
- Restore does **not** by itself change Manuscript official text — user must **Save chapter** again to promote.
- Before overwrite, confirm: “Replace current draft with this version? Your current draft will be kept as a new version first.” (So restore is reversible: current draft is snapshotted, then replaced.)
- No side-by-side diff in v1. No branching. No restore directly to Manuscript without Save chapter.

**When versions are created (minimum)**
- Every **Save chapter** → store an **Official** snapshot of the prose just promoted.
- Before **Restore** → store current draft as a checkpoint (so restore isn’t one-way).
- Optional (nice): checkpoint when starting **Write draft from beats** / Apply revision if draft was non-empty.

**Not in v1:** diff view, named labels beyond Official/Draft, delete individual versions UI, infinite autosave history.

---

## 7. Context organization (critical)

Every Ollama call is assembled by the **prompt compiler**. Chat UI threads are **not** the model’s full memory — each send builds a fresh pack from the DB + a short slice of **that thread only**.

### 7.0 Message shape (every call)

```text
1. system  — role + job rules (+ §9 style block when the job writes prose)
2. context — compiled pack slices listed below for that job (DB snapshot)
3. history — recent turns from THIS thread only (cap; drop oldest first)
4. user    — this Send / button action
```

**Hard rules**
- **Manuscript has no chat thread** and no chat pack.
- **Plan beats** and **Write** for chapter N share **one** thread: `scope=chapter`, `chapter_id=N`.
- **Regenerate summary** is a **job**, not a thread. It may attach to the Continuity thread for AI-log grouping, but the call’s history is empty or Continuity-only — never Intake/Cast/Outline/Chapter history.
- Do **not** concatenate other sections’ chat into this call.
- Do **not** put full prior chapter prose into draft packs — use **summaries** + **rolling notes**.

### 7.1 Named pack slices (definitions)

| Slice id | Exact contents | Source |
|----------|----------------|--------|
| `system_role` | Job role + “fields are truth / Apply required / stay in scope” | Template |
| `style` | §9 voice/clarity block + story “extra style notes” if set | Template + DB |
| `canon` | **Save canon** snapshot only: title, logline, genre, tone, POV, tense, rating, story setting, must haves, hard nos (+ optional themes/ending/comps if filled) | Intake fields marked by last Save canon |
| `cast_whos_who` | Every character’s **who’s-who line** (one line each), name, role | Cast |
| `cast_sheet` | Full essentials (+ optional if present) for **one** character | Cast selected / POV |
| `outline_list` | All chapters: #, title, POV, purpose, turn (hooks/subplots if present) | Outline |
| `outline_neighbors` | Chapter N−1 and N+1: title + purpose + turn **only** (no prose) | Outline |
| `chapter_row` | Chapter N: title, POV, purpose, turn, hook, subplot tags | Outline |
| `scene_beats` | Chapter N scene card (place, goal, obstacle, POV, time) + beats list | Chapter workspace |
| `draft` | Current chapter N draft prose | Chapter draft |
| `rolling_notes` | Continuity **rolling notes** field only | Continuity |
| `summaries_tail` | Continuity **per-chapter summaries** for the **last 1–2 saved chapters before N** (by outline order). If N=1: empty. If N=2: Ch1 only. If N≥3: Ch(N−2) and Ch(N−1). | Continuity |
| `summary_K` | Continuity summary text for chapter K only | Continuity |
| `official_prose_K` | Manuscript official prose for chapter K (after Save chapter) | Manuscript |
| `json_schema` | Schema the model must return for this extract job | Template |
| `thread_history` | Last *T* user/assistant messages from **this** thread (implementer picks T; drop oldest) | Chat |

**Naming note:** “Continuity” in the UI is a **screen**. In packs, never say “continuity” alone — use `rolling_notes` and/or `summaries_tail` / `summary_K`.

### 7.2 Chat threads (exact inventory)

| Thread scope | `chapter_id` | Exists? |
|--------------|--------------|---------|
| `intake` | null | Yes |
| `cast` | null | Yes |
| `outline` | null | Yes |
| `chapter` | N | Yes — **one per chapter**; Plan and Write share it |
| `continuity` | null | Yes |
| Manuscript | — | **No thread** |

### 7.3 Packs by job — MUST INCLUDE / MUST EXCLUDE

Compiler builds **only** the include list. Anything in exclude is a bug if present.

#### Intake — chat / Apply to canon fields / extract

| MUST INCLUDE | MUST EXCLUDE |
|--------------|--------------|
| `system_role` (Intake) | All chapter prose / drafts |
| Current Intake field snapshot (even if not yet Save canon — user is editing) | `outline_list`, `scene_beats`, `draft` |
| `thread_history` (`intake`) | `cast_sheet` (full sheets) |
| | `rolling_notes`, `summaries_tail`, other threads |

#### Cast — chat / Apply to selected character

| MUST INCLUDE | MUST EXCLUDE |
|--------------|--------------|
| `system_role` (Cast) | Chapter prose / drafts / beats |
| `canon` (last Save canon; if none yet, current Intake essentials truncated to canon budget) | `outline_list` beyond a count of chapters if needed — **default: omit outline** |
| `cast_whos_who` | `rolling_notes`, `summaries_tail` |
| `cast_sheet` for **selected** character (or empty sheet when Add) | Other threads’ history |
| `thread_history` (`cast`) | |

#### Outline — chat / Apply chapter suggestions

| MUST INCLUDE | MUST EXCLUDE |
|--------------|--------------|
| `system_role` (Outline) | Full chapter prose / drafts |
| `canon` | `scene_beats`, `draft` |
| `cast_whos_who` | Full `cast_sheet` (unless user asks about one POV — still prefer who’s-who) |
| `outline_list` | `rolling_notes`, `summaries_tail` |
| `thread_history` (`outline`) | Other threads |

#### Chapter N — Plan (chat / Apply plan to form)

| MUST INCLUDE | MUST EXCLUDE |
|--------------|--------------|
| `system_role` (Plan beats) | **All** chapter prose except none — **no** `draft`, **no** `official_prose_*` |
| `canon` | Summaries older than the tail window |
| `cast_whos_who` + `cast_sheet` for chapter POV character | Other chapters’ beats/drafts |
| `chapter_row` + `outline_neighbors` | Other threads (`intake`/`cast`/`outline`/`continuity`) |
| `rolling_notes` | Full `outline_list` (neighbors + row are enough) |
| `summaries_tail` (last 1–2 **before** N) | |
| Current `scene_beats` if any already filled | |
| `thread_history` (`chapter`, N) | |

#### Chapter N — Write draft / Continue

| MUST INCLUDE | MUST EXCLUDE |
|--------------|--------------|
| `system_role` (Draft) + `style` | Full prose of any chapter except current `draft` |
| `canon` | `official_prose` of other chapters |
| `cast_whos_who` + `cast_sheet` for POV (+ scene partners only if named on scene card — else who’s-who only) | Summaries outside `summaries_tail` |
| `chapter_row` + `scene_beats` (required — do not draft without beats/scene unless Paste path) | Other threads |
| `rolling_notes` | Full `outline_list` |
| `summaries_tail` | |
| `draft` so far (for Continue; empty on first Write) | |
| `thread_history` (`chapter`, N) | |

#### Chapter N — Revise (chat / Apply revision)

| MUST INCLUDE | MUST EXCLUDE |
|--------------|--------------|
| Everything in **Write draft** | Same excludes as Write |
| Full current `draft` | Unrelated chapters’ prose |
| | |

User feedback is the latest user message (and/or explicit revise instruction). Do not attach other chapters’ drafts.

#### Continuity — chat / Apply to rolling notes

| MUST INCLUDE | MUST EXCLUDE |
|--------------|--------------|
| `system_role` (Continuity notes) | Full manuscript of multiple chapters |
| `rolling_notes` (current) | Intake/Cast/Outline/Chapter thread histories |
| `summaries_tail` (last 1–2 saved chapters in outline order) | Full `draft` / `official_prose_*` |
| `canon` | All older `summary_K` beyond the tail (unless the user message names a specific chapter — then add that `summary_K` only) |
| `thread_history` (`continuity`) | Full `outline_list` / cast sheets |

#### Continuity — Regenerate summary for chapter K

| MUST INCLUDE | MUST EXCLUDE |
|--------------|--------------|
| `system_role` (summary extract) + `json_schema` | Chat history from other threads |
| `official_prose_K` (required) | Other chapters’ prose |
| `summary_K` (current, if any — to replace) | `scene_beats`, cast sheets, outline list |
| `chapter_row` for K (title/purpose/turn for orientation) | `thread_history` **or** Continuity history only if you want tone consistency — **default: no chat history** |
| | |

#### Save chapter (post-save summary job)

Same include/exclude as **Regenerate summary** for that chapter (official prose just written). May also propose a small `rolling_notes` delta as a **separate** JSON field; Apply is still user-gated for notes if desired — summary write is automatic on Save chapter.

### 7.4 System prompt inventory (role intent per job)

Templates are Phase 0; **content obligations** are locked here.

| Job | System must say | System must not |
|-----|-----------------|-----------------|
| Intake | Help fill Intake essentials; propose field updates for Apply; logline is the spine | Draft chapters; manage cast list as primary |
| Cast | Add/refine characters; target selected sheet; prefer 3–6 cast; propose Apply JSON | Write chapter prose |
| Outline | Shape ordered chapter list (purpose/turn); propose row updates; order = story order | Write chapter prose; invent full beats |
| Plan beats | Propose scene card + 3–7 **concrete event** beats for chapter N; Apply = JSON into fields | Write the chapter prose |
| Write draft | Write readable literary prose (§9) from scene+beats+pack; ground who/where/doing | Summarize instead of dramatizing; dump bullet synopsis as the chapter |
| Continue | Continue from cutoff; no restart; same voice | Restart the chapter |
| Revise | Revise current draft per user feedback; keep continuity with pack | Ignore beats/rolling notes |
| Continuity chat | Propose rolling-notes edits; keep notes short and factual | Rewrite manuscript prose |
| Regenerate / Save-chapter summary | Return short summary bullets (+ optional notes delta) as JSON matching schema | Return full chapter prose |

### 7.5 Token budgets (working set)

Stay under the job’s `num_ctx`. Prefer truncating **thread_history** and optional outline extras before dropping `canon`, `scene_beats`, `rolling_notes`, or `summaries_tail`.

| Slice | Approx budget |
|-------|----------------|
| `system_role` + (`style` if prose) | 400–800 |
| `canon` | 400–800 |
| `cast_whos_who` or `cast_sheet` | 300–1000 |
| `rolling_notes` | 200–500 |
| `chapter_row` + `scene_beats` / outline slice | 300–800 |
| `summaries_tail` | 200–600 |
| **Reserve for model output** | **2k–6k** |

**Windows (§14):** structure/extract ~8k `num_ctx`; draft/revise/continue 16384 or 32768.

### 7.6 Non-negotiable compiler behaviors
1. Use **Save canon** blurb as `canon` — never replay the full Intake transcript into later jobs.
2. On **Save chapter**, write `official_prose` + generate `summary_K` (5–10 bullets). That summary is what later `summaries_tail` reads.
3. Two-step when needed: prose job free text; field updates JSON + validate + Apply.
4. Revise/Continue in place: only chapter N `draft` + pack above.
5. Cast detail: default `cast_whos_who`; full `cast_sheet` for POV (and scene-card partners only).
6. One thread per scope; history never crosses scopes.

---

## 8. AI call contract

### 8.1 Backend
- Primary: Ollama HTTP API `POST /api/chat` (or `/api/generate`) with **streaming** enabled for chat and draft jobs
- Model id (configurable): `richardyoung/qwen4-35b-a3b-rebel-think-uncensored:Q5_K_M`
- App supplies `options` per call (`temperature`, `num_ctx`, etc.)
- Only call Ollama while story is **unlocked**; do not persist prompt/response plaintext
- PC env keeps the model warm (`OLLAMA_KEEP_ALIVE=30m`). **Cold load** still happens on first call after idle/restart — often ~20–40s before the first token. That is normal; the UI must explain it (see §8.5).

### 8.2 Structured vs free text
- **Prose drafts:** free text (markdown ok).
- **DB fields (beats, canon extract, continuity, cast updates):** demand JSON.
- Use Ollama `format: "json"` for extraction calls.
- App must: validate schema → retry once with “return only JSON” → optional repair extract pass.
- **Never** assume the model writes to the DB; parsing is app responsibility.

### 8.3 Example extraction schema (beats)
```json
{
  "chapter_number": 3,
  "title": "string",
  "beats": ["concrete event 1", "concrete event 2"],
  "turn": "what changes by end",
  "hook": "into next chapter",
  "open_threads": ["..."]
}
```

### 8.4 Example continuity extract
```json
{
  "chapter_number": 3,
  "summary_bullets": ["...", "..."],
  "timeline_note": "string",
  "injuries_status": ["..."],
  "knowledge_changes": ["Who learned what"],
  "continuity_flags": ["..."]
}
```

### 8.5 Wait-state UX (Ollama on PC — required)

Local models do not answer instantly. The UI must show **what phase** the call is in — especially cold model load.

**Where:** a persistent **AI status** line on the chat compose panel (every thread that can Send), plus the existing draft **toast** on Write jobs. Use text + elapsed time; do not rely on a spinner alone.

| Phase | When | User-visible copy (examples) | Controls |
|-------|------|------------------------------|----------|
| **1. Queued / connecting** | Request started; TCP/HTTP to Ollama not confirmed or just opened | “Connecting to Ollama on your PC…” | **Stop** (cancel client-side) |
| **2. Loading model** | Connected, **no completion tokens yet** for ≥ ~2s (cold load / VRAM load) | “Loading model on PC… often 20–40s the first time after idle. Elapsed 0:18” | **Stop** |
| **3. Generating** | First token received; stream in progress | Chat: “Replying…” + elapsed. Draft: “Drafting chapter N… 412 words so far · 0:47” | **Stop** |
| **4. Applying / extracting** | Stream done; app validating JSON / preparing Apply | “Checking response…” (short) | — |
| **5. Done** | Success | Status clears; assistant bubble (chat) or draft filled; Apply available when relevant | — |
| **Error: unreachable** | Connection refused / timeout to PC | “Can’t reach Ollama at {URL}. Is it running on the PC?” | Retry · Open Settings |
| **Error: stopped** | User Stop or server abort | “Stopped.” | Send again |
| **Error: mid-cutoff** | Context/output limit | Plain “Stopped mid-reply — output limit.” | **Continue** (chapter) |

**Rules**
- Disable **Send** / primary AI buttons while phases 1–4 run; keep **Stop** available in 1–3.
- Show **elapsed mm:ss** during 2–3 so a 30s load does not feel frozen.
- Prefer **streaming** so phase 3 shows tokens/words arriving; if a job cannot stream, still advance 2→3 on first byte and show a pulse + elapsed.
- Do **not** pretend Progress % of model load (Ollama does not give a reliable load %). Elapsed time + honest copy is enough.
- After warm keep-alive, phase 2 may be skipped or flash briefly — that is fine; still implement detection via “no tokens yet”.
- AI log may record phase timings (connect / time-to-first-token / stream duration) as **non-content** metadata for troubleshooting.

---

## 9. Writing style defaults (readable literary)

Style rules should live in DB per story (editable). Starting point refined from OpenWebUI experiments:

**Goals:** vivid AND easy to follow; full grammar (articles); not telegraphic; not abstract mush.

```text
VOICE (literary, readable):
Write like a literary novelist, not a synopsis or screenplay. Vivid AND easy to follow on first read.

CLARITY (non-negotiable):
- Ground every paragraph: who is present, where they are, what they are doing.
- Clear cause → effect; show what triggers each change.
- Complete natural English (articles, conjunctions, prepositions). No telegram narration unless dialogue.
- Prefer specific nouns/verbs over abstract nouns.
- One strong image beats three vague metaphors.

CRAFT:
- Sensory and concrete
- Specific images over abstractions
- Varied sentence rhythm — full sentences in narration
- Subtext in gesture, silence, what is not said
- Fresh metaphors; avoid clichés
- Reveal world through action and noticed detail; orient the reader before pure atmosphere
- Interiority tied to the moment

Ban:
- Bullet-y summary tone, "Meanwhile,", "little did they know", AI-ish symmetry
- Explaining the theme out loud, prophecy voice, floating abstractions without a scene
```

**Sampling notes (starting point, configurable):**
- Draft: temperature ~0.78–0.85; avoid high `repeat_penalty` (caused dropped articles like “the” at 1.1). Prefer `repeat_penalty` 1.0; light `presence_penalty` if needed (~0.35).
- Thinking models: thinking tokens consume output budget; set adequate `num_predict` and/or ask for smaller chunks; support “continue” in UI.

---

## 10. Data model (sketch)

**Phase 0 normative schema:** [`phase-0/schema.md`](./phase-0/schema.md). Summary below; if they diverge, Phase 0 wins until revised.

**Unless using SQLCipher-per-story, assume content fields below are stored as authenticated ciphertext envelopes** (`ciphertext`, `nonce`, `alg_ver`), not plaintext columns.

### `stories`
- id (UUID, plaintext ok)
- status (`intake` | `outlined` | `drafting` | `done`) — plaintext ok if non-sensitive; else encrypt
- **active** / soft-delete flag (plaintext) — inactive stories hidden from default list; reactivate in Phase 2; no hard delete in v1 UI
- kdf_salt, kdf_params, key_envelope (for wrapped data key) — plaintext params + encrypted key material
- enc_title / enc_canon / enc_style_rules / enc_story_meta (genre, rating, tense, pov_rules, etc.)
- crypto_version, created_at, updated_at, inactivated_at nullable
- content_lock concept is session-side (password), not a stored password

### `characters`
- id, story_id
- enc_payload (name, role, is_pov_eligible, summary_blurb, sheet_json, sort_order) **or** per-field envelopes
- sort_order may be plaintext if it leaks nothing sensitive (prefer inside payload)

### `chapters`
- id, story_id, number (number plaintext ok for ordering)
- enc_payload (title, purpose, turn, hook, subplot_flags, status)

### `beats`
- id, chapter_id, position
- enc_text

### `chapter_versions` (or drafts)
- id, chapter_id, version, created_at
- kind: `official` (Save chapter) | `draft_checkpoint` (pre-restore / optional pre-AI)
- enc_prose (full snapshot)
- UI: §6.7 — list, read, restore into current draft — see [`phase-0/schema.md`](./phase-0/schema.md)

### `continuity`
- story_id, updated_at
- enc_rolling_notes

### `chapter_summaries`
- chapter_id
- enc_summary_bullets, enc_continuity_delta

### `chat_threads`
- id, story_id, scope (`intake` | `cast` | `outline` | `continuity` | `chapter`), chapter_id nullable
- created_at, updated_at

### `chat_messages`
- id, thread_id, story_id, role (`user` | `assistant` | `system`), created_at
- enc_content
- **No plaintext message bodies**

### `ai_interactions` (required for in-app troubleshoot)
- id, thread_id, story_id, chapter_id nullable
- job_type, model, created_at, latency_ms, prompt_tokens, completion_tokens, ok, error_code nullable
- enc_request_payload (compiled prompt / messages sent to Ollama)
- enc_response_payload (raw model output)
- options_json non-secret subset may be plaintext (e.g. num_ctx, temperature) or inside envelope

---

## 11. App modules (suggested)

1. **Project / Story home** (locked list → password unlock)
2. **Crypto / vault service** (KDF, unlock, lock, encrypt/decrypt field helpers)
3. **Intake chat + Canon editor** (**Save canon**)
4. **Cast manager** (Add / edit autosave / Remove)
5. **Outline board** (ordered list + Delete)
6. **Chapter workspace** (Plan → Write, Save chapter, versions, Continue)
7. **Continuity panel** (rolling notes + per-chapter summaries / Regenerate)
8. **Settings** (Ollama base URL, model name; idle read-only) — no story secrets here
9. **Prompt compiler service** (in-memory while unlocked only)
10. **Ollama client** + JSON validate/retry (no body logging **to files**; persist encrypted `ai_interactions`)
11. **Chat thread + AI log UI** (history in chat; Troubleshoot panel for pack/response)
12. **Export** (explicit user action; warn that export is plaintext)
13. **Idle auto-lock**

### Tech (locked preference — see §14)
- **Python web app** on Pi (e.g. FastAPI) + browser UI + **SQLCipher per story**
- Single-user; Phase 1 assumes **trusted home LAN** (HTTP OK)
- Configurable `OLLAMA_BASE_URL` / `TTS_BASE_URL` pointing at the **PC** (not localhost on the Pi)

*Frontend library is implementer’s choice; prioritize local-first, encryption-at-rest, and zero content logging.*

---

## 12. UI (approved)

**Hi-fi source of truth:** [`ui-mocks/index.html`](./ui-mocks/index.html) (+ notes / checklist).  
**Gray inventory only:** [`story-builder-ui-sketch.html`](./story-builder-ui-sketch.html) — do not build visuals from it.

### 12.0 Interaction model (locked)

**Always-on AI chat + always-editable fields.**

- On every story section (Intake, Cast, Outline, Chapter list/workspace, Continuity), the UI is a **split**:
  - **Left (or persistent panel): AI chat** — talk through what you want; AI helps invent and refine.
  - **Right (or main): structured fields / boards** — the source of truth; **fully typed and edited by hand** at any time.
- Chat is **always available** while a story is unlocked. It is *not* one endless model context.
- **Per-section chat threads** (and per-chapter thread in Chapter workspace): the UI can feel continuous; each send compiles a **tight pack** for that section only (canon blurb + that section’s current fields + recent turns in *this* thread).
- AI may propose updates into fields (“Apply to form”); user can ignore, edit, or type from scratch. **Fields win** — DB stores field values, not chat as truth.
- Optional helper actions still exist (“Apply AI suggestions to canon”, “Draft from beats”) but chat is first-class everywhere.

### 12.1 Navigation map

```text
Story list (locked)
   ├─ New story → set password → Intake
   └─ Unlock story (password) → Story shell
         ├─ Intake / Canon     ← chat + editable fields + Save canon
         ├─ Cast               ← chat + list/sheet (Add / edit autosave / Remove)
         ├─ Outline            ← chat + chapter list (order = story order; Delete)
         ├─ Chapter workspace  ← from Outline/Manuscript only; Plan → Write
         ├─ Manuscript         ← collapsed chapters; expand to read; Edit/Import
         ├─ More ▾
         │    ├─ Continuity    ← chat + rolling notes + per-chapter summaries
         │    ├─ AI log        ← unlocked only
         │    └─ Settings      ← Ollama URL/model; idle 30 read-only
         └─ Lock story
```

### 12.2 Screen inventory

| Screen | Purpose | Primary actions |
|--------|---------|-----------------|
| **A. Story list** | See projects without revealing content | New story, Unlock, soft-delete |
| **B. Unlock modal** | Password gate | Unlock / Cancel |
| **C. New story** | Optional list label + password + confirm; unrecoverable warning | Create & continue to Intake |
| **D. Story shell** | Primary nav + **More** + lock + save-state + chat chrome | Section switch, Lock now |
| **E. Intake + Canon** | Chat + editable canon form | Chat, Apply, **Save canon** (re-save anytime) |
| **F. Cast** | Chat + list + editable sheet | **Add**, select to edit (autosave), **Remove**, Apply |
| **G. Outline / chapter list** | Chat + ordered editable chapters; **defines story order** | Add/insert/move, **Delete**, Open chapter |
| **H. Chapter workspace** | Chat + Plan / Write (editable) | Apply plan, Write draft, Apply revision, **Read aloud** (draft), **Save chapter**, Cancel |
| **K. Manuscript** | Read book in outline order; chapters collapsed by default | Expand/collapse, **Read aloud** per chapter, Edit (Save/Cancel back), **Add existing chapter** |
| **K2. Import** | Paste existing prose into outline + manuscript | Position, paste, **Save into Manuscript** |
| **I. Continuity** | Chat + rolling notes / summaries | Edit (autosave), **Regenerate…** per saved chapter |
| **L. AI log / Troubleshoot** | Per-thread history + compiled Ollama packs/responses | Filter thread, view pack (unlocked only) |
| **J. Settings** | Ollama URL, model; idle shown read-only 30 | **Save connection** |

### 12.3 Layout principles (approved)
- **Desktop-first persistent split:** Chat **left**; workspace right. Chat on Intake / Cast / Outline / Chapter / Continuity. Off on Manuscript, AI log, Settings.
- **Expand chat** drawer for long briefs; dock returns beside the form
- Primary nav: **Intake · Cast · Outline · Manuscript**; Continuity / AI log / Settings under **More**
- Show which **chat scope** is active so the user knows context is section-local
- All structured controls are normal inputs — never AI-only
- **Apply** = one-click into fields + **Undo last apply** (until next Apply or Dismiss; no timer)
- Shell: **Saved / Saving… / Couldn’t save** + **Locked/Unlocked** + Lock
- Never show decrypted content on the story list
- Context meter: pack vs job window; warn ~70% / ~90%; reply-headroom warning on draft jobs
- Rich long fields: Expand + hover format tools at **bottom** of field (no layout jump); `?` help tips on key fields

### 12.4 Rough wireframes (text) — superseded by ui-mocks

Prefer [`ui-mocks/index.html`](./ui-mocks/index.html). Sketch below is orientation only:

**Story shell**
```text
+----------------------------------------------------------------------+
| [Title] Intake | Cast | Outline | Manuscript | More▾   Saved  Lock   |
+-------------------------+--------------------------------------------+
| AI chat (Expand)        | Section workspace (EDITABLE fields)        |
| scope: …                |  autosave · Apply from chat                |
| [ message…      Send ]  |                                            |
| meter                   |                                            |
+-------------------------+--------------------------------------------+
```

**H. Chapter**
```text
+----------------------------------------------------------------------+
| Manuscript|Outline / Ch N     Tabs: 1. Plan beats | 2. Write         |
+-------------------------+--------------------------------------------+
| AI chat                 | Plan: scene + beats → Write draft          |
| scope: Chapter N        | Revise via chat → Save chapter | Cancel    |
+-------------------------+--------------------------------------------+
```

### 12.5 Closed / deferred UI questions
- Chat: **left** + Expand drawer (approved). Stack under ~960px later if needed.
- Read aloud: **Manuscript per chapter** + **Draft prose** (§6.6). Not whole-book in v1.
- Export entry: omitted from Manuscript chrome for now (thin/later).

**Locked for v1 UI:** Outline = **ordered list** (not kanban). Apply AI → fields = **one-click + undo** (not side-by-side). Chapter stages = **Plan → Write** only.

---

## 13. Scene card (for draft prompts)

When drafting, compile a scene card into the pack:

```text
POV: ...
Place: ...
Time: ...
Goal: ...
Obstacle: ...
Must-include beats: ...
Tone: literary but clear
Open on physical action; end on turn/tension
```

---

## 14. Locked handoff defaults (owner decisions)

Use these unless the owner revises them. Do not re-litigate in Phase 0.  
*(Stack/crypto rows: 2026-12-14. UX/save-model rows: approved 2026-12-15 from [`ui-mocks/`](./ui-mocks/).)*

| Decision | Locked choice |
|----------|----------------|
| **Runtime** | **Web app on Pi** — **Python** backend is preferred / enough (FastAPI or similar); browser UI |
| **Crypto** | **Option A:** SQLCipher / encrypted SQLite **per story** (Section 5.3) |
| **Models** | **One model** for v1 (configured story model on PC Ollama) |
| **UI priority** | **Desktop-first**; phone polish later |
| **TTS / Read aloud** | **Required UX:** **Read aloud** on each Manuscript chapter (official prose) and on **Draft prose**. Flow = §6.6 (piOther proxy → Kokoro on PC). Wire Kokoro in **Phase 4**; mocks/UI affordances are approved now |
| **Export** | Thin / later; warn that export is plaintext; no primary Export on Manuscript chrome in v1 |
| **Idle auto-lock** | **30 minutes** of inactivity → warning (~28m) with **Stay unlocked** / **Lock now**; clear in-memory keys / session so API cannot read content |
| **Apply AI → fields** | **One-click Apply** + **Undo last apply** (stays until next Apply or Dismiss; no countdown). No side-by-side diff in v1 |
| **Outline** | **Ordered list** (insert / move / auto-renumber / **Delete** with confirm) — not kanban |
| **Forgotten password** | **Unrecoverable by design** — warn clearly at story create |
| **Delete story** | **Soft delete** — mark inactive in DB; hide from default list. **Reactivate** in Phase 2. No hard wipe in v1 UI |
| **Backup** | Address in **Phase 2** (copy encrypted story files on Pi is fine) |
| **LAN / TLS** | Home LAN is **trusted for Phase 1**; HTTP OK. TLS / harder network later |
| **Where LLM runs** | **PC only** (Ollama). **piOther** = app + encrypted DB + UI (`BUILDER.md`) |
| **Settings v1 / Budgets** | **Option A:** Settings shows Ollama URL + model only; idle **30 minutes** shown **read-only**. No per-slice pack budget sliders; §7.2 stays built-in defaults. Per-job `num_ctx`: ~8k for structure/extract; **16384 or 32768** for draft / revise / continue. Meter: warn ~70% / ~90%, reply-headroom warning, plain **Continue** on mid-cutoff |
| **Field autosave** | All story field truth autosaves to encrypted DB (debounce ~1s + blur). Shell: **Saved · Saving… · Couldn’t save** (text + icon, not color alone). Cast/Outline/Continuity: **no** separate Save buttons |
| **Save canon** | Intake control that marks current essentials as the AI-pack canon. Fields stay editable; **re-save anytime**. Not a freeze / not “Lock canon” |
| **Save chapter** | Only path that promotes draft → **official Manuscript** prose and refreshes that chapter’s Continuity summary. **No Accept / Finish page.** Stages: **Plan → Write** only. Re-save after later edits replaces official text + summary |
| **Primary nav** | **Intake · Cast · Outline · Manuscript**. Continuity / AI log / Settings under **More** |
| **Cast CRUD** | **Add** (immediate blank sheet), edit (autosave), **Remove** (confirm). No cast Save button |
| **Manuscript read** | Chapters **collapsed by default**; expand to read. Edit → Save chapter / Cancel back to Manuscript |
| **UI mocks** | Approved hi-fi in `ui-mocks/` is the interaction source of truth for v1 |
| **Context packs** | **§7 is normative** — named slices, MUST INCLUDE / MUST EXCLUDE per job, `summaries_tail` = last 1–2 saved chapters before N, `rolling_notes` separate from summaries. No squishy “usually” packs |
| **Ollama wait UX** | **§8.5** — Connecting / Loading model (elapsed) / Generating (stream) / errors with Stop; required for PC cold load |
| **Chapter versions** | **§6.7** — View older versions: list, read full text, **Restore** into draft (confirm; snapshot current draft first). Save chapter still required to update Manuscript |

**Still for implementer (not product forks):** exact `num_ctx` choice between 16384 and 32768 for draft/revise/continue; thread history cap *T*; Python framework / frontend library; SQLCipher packaging on Pi. Schema may keep an `is_accepted` / `is_official` flag under the hood — UI copy is **Save chapter**.

---

## 15. Implementation phases (suggested)

### Phase 0 — Spec freeze
- Deliverables in [`phase-0/`](./phase-0/): schema, job types + prompt templates, token budgets, crypto envelope + logging policy
- Respect §7 packs, §8.5 wait UX, §6.6–6.7, §14 locks

### Phase 1 — Skeleton + vault
- Story create with password, unlock/lock, encrypted CRUD for canon/cast/outline
- Soft-delete (inactive) stories; verify no plaintext in DB files; no content in logs
- Stub or skip AI; trusted-LAN HTTP OK
- Idle auto-lock **30 min**

### Phase 2 — Ollama integration + ops basics
- Prompt compiler + chat/generate client (**no body logging**)
- Jobs: extract canon, propose cast, outline, beats, draft, revise, continuity JSON
- Encrypted persistence of chat + `ai_interactions` + drafts; validation/retry for JSON jobs
- Soft-delete **reactivate**; backup guidance for encrypted story files on Pi

### Phase 3 — Chapter workspace UX
- Plan → Write stages; revise via chapter chat; **Save chapter** + Continuity summary refresh
- Versions panel (§6.7): list / read / restore; Continue for truncated outputs
- Manuscript collapse/expand, Edit Save/Cancel, import (K2); AI log UI (required — not deferred)

### Phase 4 — Polish
- Wire **Kokoro read-aloud** (§6.6) if not done earlier; export with plaintext warning
- Phone / drawer layout polish; TLS if leaving trusted-LAN assumption

---

## 16. Risks & mitigations

| Risk | Mitigation |
|------|------------|
| Context overflow / truncated drafts | Budget compiler; chunked generation; Continue |
| JSON rambling | `format: json`; narrow schemas; retry; separate extract job |
| Dropped articles / telegraphic prose | No high repeat_penalty; clarity rules in style block |
| Abstract hard-to-follow prose | Scene cards; clarity-first style; revise-for-clarity action |
| Continuity drift | Summaries on Save chapter; continuity pack; Save canon |
| GPU contention with TTS | Kokoro **CPU** only if TTS added |
| Stolen disk / DB copy | Encryption at rest + per-story password; no stored password |
| Secrets in logs | Content-free logging policy + automated tests |
| Forgotten password | Unrecoverable by design; warn at story create (accepted) |
| Accidental “delete” | Soft-delete (inactive); reactivate Phase 2 |
| Prompt visible on LAN | Prefer localhost; TLS or desktop-first before phone |
| Plaintext in Ollama memory/logs during gen | Inherent to local inference; don’t retain; keep Ollama debug off |

---

## 17. Reference: lessons from current OpenWebUI usage

- MoE Qwen4 35B-A3B feels fast vs dense large models; good fit for this app’s iterative loops.
- Mid-response stops were usually **token budget / context remaining**, not RAM OOM.
- `repeat_penalty` 1.1 contributed to omitted “the”.
- Literary prompts without clarity rules → atmospheric but hard to follow.
- Save durable artifacts outside chat; paste lean packs into new sessions — **this app automates that.**

---

## 18. Handoff instruction for build agent

0. Read **[`BUILDER.md`](./BUILDER.md)** and **§3.0** — workspace on `pi5Desktop` is an SSHFS mount; **run the app and DB on `piOther`** (`192.168.1.148:/home/pi/story_generator`). Ollama is on the PC, not localhost on the Pi.
1. Read this document end-to-end; treat **§14 Locked handoff defaults** and **§7** context packs as owner decisions.
2. Propose any schema/API refinements as a short delta (do not ignore context-compiler **or encryption** constraints).
3. Implement Phase 1 (vault + encrypted skeleton) before or with Phase 2; do not ship plaintext story storage “temporarily.” Soft-delete only (no hard wipe in v1 UI).
4. Keep all LLM I/O behind a single client module and all prompt assembly behind a compiler module.
5. Treat **Save chapter** as the only path that advances Continuity summaries / official manuscript text; **Save canon** marks Intake for AI packs. Field autosave ≠ official promote.
6. Do not depend on OpenWebUI for the app runtime; Ollama API only (PC `192.168.1.29`). App/DB on **piOther**.
7. Ask the user before introducing cloud services.
8. **Never write story content, prompts, completions, or passwords to server/file logs.** Do persist encrypted chat + `ai_interactions` for in-app troubleshoot while unlocked.
9. Include automated tests from Section 5.6 (including: AI log visible only when unlocked; absent from ops log files).
10. Build UI from **`ui-mocks/`** (approved). `story-builder-ui-sketch.html` is flow inventory only.
11. Implement **§8.5** Ollama wait UX (Connecting / Loading model + elapsed / streaming).
12. Implement **§6.6** Read aloud affordances and **§6.7** versions (list/read/restore). Follow [`phase-0/`](./phase-0/) for schema/jobs.

---

## 19. Changelog (sketch doc)

| Date | Change |
|------|--------|
| 2026-12-14 | Initial sketch from methodology + local context constraints discussion |
| 2026-12-14 | Added per-story password unlock, encryption at rest, zero content logging |
| 2026-12-14 | Added UI ideation section + clickable `story-builder-ui-sketch.html` |
| 2026-12-14 | Persistent per-section AI chat + always-editable fields across story shell |
| 2026-12-14 | Writer-informed field kit: essentials vs optional for Intake/Cast/Outline/Chapter |
| 2026-12-14 | UI sketch updated to essentials + toggleable optional panels |
| 2026-12-14 | Rating/tense dropdowns; split Must haves / Hard nos; overall vs scene setting; rich auto-grow fields |
| 2026-12-14 | Outline: insert chapter in middle + move up/down with auto-renumber |
| 2026-12-14 | Manuscript/Full story screen; order always follows outline |
| 2026-12-14 | Import/paste existing chapters into Manuscript as accepted prose |
| 2026-12-14 | Chapter workspace clarified: chat→apply plan→write→finish; simpler UI stages |
| 2026-12-14 | Long fields: auto-grow + expand-for-editing UX required |
| 2026-12-14 | Deployment: Pi hosts app/DB; PC hosts Ollama+Kokoro only; TTS via Pi proxy |
| 2026-12-14 | Per-thread chat + encrypted AI interaction log viewable in unlocked story |
| 2026-12-14 | UI sketch: AI log / Troubleshoot screen (L) |
| 2026-12-14 | Locked handoff defaults: Python web on Pi, SQLCipher, soft-delete, 30m idle lock, v1 scope cuts |
| 2026-12-14 | Designer-agent handoff: `story-builder-designer-handoff.md` (hi-fi mocks before implement) |
| 2026-12-15 | **UX approved:** sync to `ui-mocks/` — Save chapter / Save canon, Plan→Write only, field autosave, nav+More, Cast/Outline CRUD, Manuscript collapse, Continuity regenerate-per-chapter; §14 extended |
| 2026-12-15 | **§7 context packs made concrete:** named slices; MUST INCLUDE/EXCLUDE per job; chapter gets `rolling_notes` + `summaries_tail`; system prompt inventory; §14 locks §7 |
| 2026-12-15 | **§8.5 Ollama wait UX:** Connecting → Loading model (elapsed) → Generating/stream → errors; required for PC cold load |
| 2026-12-15 | **§3.0 + BUILDER.md:** pi5Desktop SSHFS edit mount → piOther runtime (`192.168.1.148`); builder must run app/DB on piOther |
| 2026-12-15 | **§6.6 Read aloud:** Manuscript per chapter + Draft prose; Pi→Kokoro proxy; §14 UX locked (wire Phase 4) |
| 2026-12-15 | **§6.7 Chapter versions:** list, read, restore into draft (confirm + checkpoint); §14 locked |
| 2026-12-15 | Spec consistency pass; **Phase 0** freeze docs in `phase-0/` |
| 2026-12-15 | Phase 1 vault + Phase 2 Ollama/compiler reported complete (14 tests on piOther) |
