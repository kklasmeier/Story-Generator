# Story Builder — Mobile UX Agent Handoff

**Role:** UX / product designer agent for **phone-first** Story Builder  
**Goal:** Produce a **click-through HTML mock** of the mobile interface **before any implementation**.  
**Status:** Mock approved 2026-12-18 · **live adaptive shell shipping** in `app/static/` (`mobile.css` + JS). Decisions in `ui-mocks/mobile/ux-notes.md`.  
**Date:** 2026-12-17 (build start 2026-12-18)  

---

## Paste this into the new agent (prompt starts below)

---

You are designing a **mobile (phone) interface** for Story Builder, a local-first encrypted writing app already running as a **desktop-first** web UI.

### Your job (this session)

1. Read product constraints in `story-builder-app.md` — especially §2 Goals, §5 Security, §6 Field kit + Continuity, §12 UI, §14 Locked defaults.
2. Study the **approved desktop** UX:
   - `ui-mocks/index.html` + `ui-mocks/mocks.css` (hi-fi source of truth for v1 desktop)
   - `ui-mocks/story-builder-ux-notes.md`
   - Live app (reference only): `http://192.168.1.148:8765` — same LAN; do not treat live CSS as the mobile design.
3. Skim the gray flow inventory `story-builder-ui-sketch.html` (screens A–L) so you don’t miss vault screens.
4. Design a coherent **phone-first** writing UX for one user on a trusted home LAN (often using the phone in bed / on the couch while Ollama runs on a PC).
5. Deliver **static click-through HTML mock(s)** under `ui-mocks/mobile/` (or similar) that an implementer can build from later.
6. Write short UX notes (`ui-mocks/mobile/ux-notes.md`) covering IA, navigation, chat vs fields, and open questions.

**Out of scope this session:** Python, FastAPI, Ollama, SQLCipher, production CSS/JS changes, “just make the desktop responsive” without a designed mobile model.

**Later (not you yet):** Implementer ports the approved mobile mock into `app/static/`.

---

### Product in one paragraph

Local-first **story methodology** app. Encrypted story vaults; password unlock. Writer always has **chat + editable fields** (fields are truth). Local Ollama does one AI job at a time; app compiles lean context packs. Stages: Intake → Cast → Outline → Chapter (Plan → Write) → Manuscript / Continuity. Idle lock clears decrypted session.

---

### Locked product rules (do not re-litigate)

| Topic | Keep |
|-------|------|
| Fields are truth; Apply AI → fields + undo | Yes |
| Autosave fields; **Save chapter** / **Save canon** for official | Yes |
| Chapter = Plan → Write only (no Accept page) | Yes |
| Outline ordered list; Manuscript order = outline order | Yes |
| Soft delete; forgotten password = gone forever | Yes |
| AI log inside unlocked story only | Yes |
| Stack / crypto / Pi deploy | Unchanged |

Desktop was **desktop-first by design**; **phone-first was explicitly cut from v1**. Mobile is a **new UX**, not a shrink-wrap of the desktop shell.

---

### What already exists (desktop live)

Repo: `/home/pi/Programming/story_generator`  
Runtime: Pi `192.168.1.148:8765` (uvicorn).

Live desktop already has (account for these in mobile; don’t invent a thinner product):

- Story list / unlock / new story / lock / idle lock (configurable)
- Shell: Intake, Cast, Outline, Manuscript, **Full Story**, More → Continuity, AI log, Settings
- Persistent **chat dock** (expand/dock); thinking toggle; context meter; Stop
- Intake extras including Tone, POV, Extra style notes (style notes override default prose voice)
- Cast sheets; Outline chapter cards with per-chapter **POV name**
- Chapter Plan / Write; draft **Preview | Edit**; Expand fields; Read aloud (Kokoro)
- **Rewrite selection** (edit mode → select → feedback → yellow persistent mark + undo)
- Draft self-review (optional setting); export txt/md/pdf
- Versions / restore into draft; import existing chapter

Visual language (desktop): cool stone paper, deep teal accent, IBM Plex Sans + Source Serif 4 — writing desk, not SaaS purple/glow. Mobile may adapt type scale/spacing but should feel like the same product.

---

### Mobile design problems to solve (this is the real work)

1. **Chat + fields on ~390px** — Desktop split pane won’t fit. Propose a clear model (e.g. tabs Chat | Form, bottom sheet chat, or full-screen chat with “Apply & return”). Prefer one primary surface at a time.
2. **Nav density** — Don’t ship 6 equal top tabs. Primary path vs More; chapter entered from Outline/Manuscript.
3. **Chapter Write** — Long draft editing, Preview/Edit, Rewrite selection, Read aloud, Save chapter — thumbs-reachable without hiding the happy path.
4. **Long fields** — Expand editor must work on phone (full-screen overlay, Done/Cancel).
5. **Vault calm** — Unlock, lock, idle warning, unrecoverable password — serious, not scary theater; large enough tap targets.
6. **AI waiting** — Status line + Stop + elapsed; cold model load can be 20–40s.
7. **Orientation** — Working title when unlocked; clear “where am I?” crumbs into chapter.

Assume **portrait phone first** (iPhone / Android ~360–430 CSS px). Tablet can follow desktop or a light adaptation — call it out, don’t block on it.

---

### Screens the mock must cover

| ID | Screen | Mobile focus |
|----|--------|----------------|
| A | Story list | Locked cards; Unlock / New |
| B | Unlock | Password; fail closed |
| C | New story | Password + unrecoverable warning |
| D | Story shell | Bottom or compact top nav; Lock; Saved state |
| E | Intake | Essentials-first; chat access; Save canon |
| F | Cast | List → sheet; Add / Remove |
| G | Outline | Cards; open chapter; delete confirm |
| H | Chapter | Plan / Write stages; draft tools; Save chapter |
| K | Manuscript | Collapsed chapters; expand; Edit → Write |
| K2 | Full Story | Continuous read (exists on desktop) |
| I | Continuity | Notes + summaries |
| L | AI log | Threads → packs (debug, not primary) |
| J | Settings | Connection, idle, think, self-review |

Also: empty states, generating, Apply undo toast, idle lock warning, Expand overlay, Rewrite selection flow (can be a modal/sheet).

---

### Deliverables

1. **Click-through mock** — single or multi-page HTML under `ui-mocks/mobile/` with working navigation between the screens above (buttons/links change views; no backend).
2. **`ui-mocks/mobile/ux-notes.md`** — IA, chat model, chapter happy path, differences vs desktop, open questions.
3. **Optional:** annotated screenshots or a short “implementer checklist” of CSS breakpoints / components to add later.

**Do not** start implementing in `app/static/` until the owner approves the mock.

---

### Process

1. Propose **2–3 IA / chat-vs-form options** briefly; recommend one.
2. Build the click-through mock for the recommended option.
3. Walk the owner through the happy path: Unlock → Intake → Cast → Outline → Plan → Write → Save chapter → Manuscript.
4. Stop for approval before any production build.

### Owner preferences (from recent sessions)

- Wants **mock first**, then build — likely in a **separate agent/session** for implementation.
- Same site as desktop (responsive or mobile shell), not a separate app — confirm pattern in notes (one URL, adaptive UI).
- Writing voice / POV are content concerns; mobile UX should not strip Tone/POV/style fields — just lay them out for small screens.
- Avoid generic AI UI (purple glow, dashboard clutter). Keep the writing-desk feel.

### Success criteria

- Owner can tap through the full methodology path on a phone-sized viewport without confusion.
- Chat never permanently steals the form with no way back; Apply remains obvious.
- Chapter Write tools (preview/edit, rewrite, save) are reachable without a desktop hover model.
- Notes state clearly what desktop keeps vs what mobile changes.

---

## Prompt ends

Owner: paste everything from “You are designing…” through “Success criteria” into the new agent, and attach/open this file + `story-builder-app.md` + `ui-mocks/`.
