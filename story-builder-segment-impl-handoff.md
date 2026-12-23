# Story Builder — Segment Workflow Implementation Handoff

**Role:** Implementer / full-stack agent  
**Goal:** Cut over the live app to the **segment / beat-first** workflow (greenfield).  
**Status:** Spec + desktop + mobile mocks **owner-approved** (2026-12-19). Ready to build.  
**Date:** 2026-12-19  

---

## Paste this into the new agent (prompt starts below)

---

You are implementing a **greenfield cutover** of Story Builder to a **segment / beat-first** writing workflow. Spec and UX mocks are locked. Do not reopen product questions unless a technical blocker forces a narrow clarification.

### Your job (this session)

1. Read and obey the functional spec end-to-end:
   - `docs/functional-spec-segment-workflow.md` (source of truth for fields, AI packs, Save Chapter, Continuity)
2. Match UX to the approved mocks (behavior + layout language):
   - Desktop: `ui-mocks/index.html` + `ui-mocks/mocks.css` + `ui-mocks/story-builder-ux-notes.md`
   - Mobile: `ui-mocks/mobile/index.html` + `ui-mocks/mobile/mobile.css` + `ui-mocks/mobile/ux-notes.md`
3. Implement in the live app under `app/` (FastAPI + SQLCipher vault + `app/static/` adaptive shell).
4. **Wipe / replace** old story schemas and UI for Intake/Cast/Outline/chapter/draft — **no migration** of pre-cutover stories or field kits.
5. Keep vault/security, Ollama connection, idle lock, Apply+Undo, AI log, Settings, export, TTS patterns unless the spec explicitly changes them.

**Out of scope:** Re-designing the product; multi-user/cloud; scene card; legacy whole-chapter write; paste-full-chapter-and-split (deferred); smooth “joins” pass across segments.

---

### Product in one paragraph

Local-first encrypted writing app. Fields are truth; chat proposes → Apply. Local Ollama, one job at a time, lean context packs. New methodology: slim Intake/Cast → Outline chapters → **ordered beats** → **write one segment per beat** → segment summaries feed the next write → **Save Chapter** promotes into Manuscript/Full story and triggers a **one-shot Continuity** update (rolling notes + character evolution).

---

### Locked rules (do not re-litigate)

| Topic | Keep |
|-------|------|
| Greenfield wipe | Yes — throw away old stories/fields |
| Intake | Title, logline, tone, rating **only** |
| Cast | Name, nicknames, role, personality, relationships **only** |
| Outline | Title, purpose, chapter summary; Saved/Working badges |
| Scene card | **Dropped** |
| Write atom | One **segment** per beat |
| Next-segment context | Prior **segment summaries only** (not prior prose) |
| Write pack chat history | **No** plan/Intake/Cast/Outline threads |
| Save Chapter | Gates Manuscript/Full story |
| Continuity | One-shot after Save Chapter; **no Continuity chat** |
| Character evolution | Continuity; preferred in Beat-plan + Write packs |
| Hand-fill vs chat | Intake/Cast path **C** — equal |
| Legacy whole-chapter write | **Gone** |
| Adaptive shell | One URL; desktop split + mobile tabbar/Chat chip |

---

### AI assist inventory (implement exactly)

See spec §6. Quick matrix:

| Job | Chat history? | Outputs |
|-----|---------------|---------|
| Intake | Yes (Intake) | 4 fields |
| Cast | Yes (Cast) | Cast rows/fields |
| Outline | Yes (Outline) | Chapter list |
| Beat-plan | Yes (per chapter) | Ordered beats (label + brief) |
| Write segment | **No** (instruction / revise only) | This beat’s prose |
| Segment summary | **No** | Short summary on beat |
| Continuity | **No** (one-shot after Save) | Rolling notes + character evolution |
| Refresh chapter summary | **No** | Updated Outline chapter summary |

Write segment **goes in:** Intake four + cast (+ relationships) + character evolution + rolling notes + chapter title/purpose/summary + current beat + beat-order index + **prior segment summaries** + current segment prose only if continuing/revising this beat + this action’s instruction.  
**Does not get:** prior segment prose, future beat briefs, plan chat history.

---

### UX targets (build these)

**Desktop Write (prose-first):** beat chip strip → thin beat context → tall segment prose → Draft with AI / Keep going / Paste my writing… → expandable Beat summary (Done/Not done) → slim **Save Chapter** bar. Preview chapter = working assembly of segments.

**Mobile:** same product rules; Chat chip → sheet; Continuity hides chat; sticky Save Chapter + ···; stacked segment actions.

**Labels that matter:**
- Top-bar **Saved** = field autosave — **not** the same as Save Chapter
- **Save Chapter** = promote to Manuscript + Continuity offer
- Outline / Manuscript **Saved** vs **Working** mirrors whether Save Chapter has run

---

### Codebase starting points

Repo: `/home/pi/Programming/story_generator`  
Live (typical): Pi LAN uvicorn on `:8765`.

Likely touch areas (explore before rewriting blindly):

- `app/db/story.py` — schema / vault story payload
- `app/services/stories.py`, `app/services/chapters.py`
- `app/ai/compiler.py`, `app/ai/prompts.py`, `app/ai/jobs.py`, `app/ai/budgets.py`
- `app/api/routes.py`
- `app/static/index.html`, `app/static/app.js`, `app/static/mobile.css` (and related CSS)

Preserve: encryption/session model, settings (theme, Ollama URL/model, thinking, self-review, Kokoro TTS, idle lock), Apply undo, Stop/generating UX, AI log packing for debug.

---

### Acceptance criteria (must pass)

From spec §9 — summarize for testing:

1. Intake works with only the four fields.  
2. Cast has relationships; no old cast extras.  
3. Outline: title/purpose/chapter summary; reorder; refresh summary from prose.  
4. Beats ordered; AI proposes from chapter summary (+ evolution/notes).  
5. Write one segment at a time; working chapter = segments appended.  
6. Segment summary saved and used for next write.  
7. Write pack: evolution + notes; no plan chat history; prior = summaries only.  
8. Manuscript/Full story only after Save Chapter.  
9. Continuity one-shot: notes + character evolution.  
10. No scene card; no whole-chapter write.  
11. Pre-cutover data/fields not preserved.

Also verify desktop **and** mobile shells still work (adaptive).

---

### Process

1. Skim live `app/` vs mocks; list concrete schema + job renames before coding.  
2. Implement data model + AI packs first (correctness), then UI cutover to match mocks.  
3. Wipe/migrate strategy: on first run or explicit cutover, drop incompatible story DBs / clear registry as needed — **do not** half-support old chapters.  
4. Smoke-test happy path: Unlock → Intake → Cast → Outline → Plan beats → Write segments → Save Chapter → Continuity Apply → Manuscript / Full story.  
5. Stop and report: what changed, how to wipe old vaults, remaining gaps.

### Success criteria

- Spec §9 all green on a new story.  
- UI matches approved mocks in spirit (desktop + mobile).  
- Write segment never pulls plan-chat history or prior segment prose.  
- Owner can write Mag-Mell-length scenes beat-by-beat without a whole-chapter draft button.

---

## Prompt ends

Owner: paste everything from “You are implementing…” through “Success criteria” into the new agent. Open/attach:

- `docs/functional-spec-segment-workflow.md`
- `ui-mocks/` (desktop + `mobile/`)
- this file

Optional context (do not treat as UX source of truth over mocks): `story-builder-app.md` for vault/security history.
