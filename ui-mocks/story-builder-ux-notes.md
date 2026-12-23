# Story Builder — Desktop UX notes (segment workflow)

**Status:** Updated for segment / beat-first cutover — align with [`../docs/functional-spec-segment-workflow.md`](../docs/functional-spec-segment-workflow.md)  
**Mocks:** [`index.html`](./index.html) + [`mocks.css`](./mocks.css)  
**Date:** 2026-12-19  

---

## Information architecture

| Layer | Items | Why |
|-------|--------|-----|
| Outside vault | Story list, Unlock, New, Settings | Unchanged |
| Primary path | Intake → Cast → Outline → Manuscript (Full story) | Methodology order |
| Chapter | From Outline / Manuscript | Plan beats → Write segments |
| More | Continuity, AI log, Settings | Continuity has **no chat** (one-shot after Save) |

Chat on Intake / Cast / Outline / Chapter (beat-plan + segment revise). Off on Manuscript. Continuity is form-only.

---

## Field kit (desktop mocks)

| Screen | Fields |
|--------|--------|
| **Intake** | Working title, logline, tone, rating only. Hand-fill or chat→Apply equal. Save canon. |
| **Cast** | Name, nicknames, role, personality, relationships. No optional old fields. |
| **Outline** | Per chapter: title, purpose, **chapter summary (plan)**. Refresh summary from prose. Status badge: **Saved** / **Working** (mirrors Save Chapter). |
| **Chapter · Plan** | Ordered beat rows: label + brief. No scene card. |
| **Chapter · Write** | Beat picker + segment prose + segment summary. Working chapter = all segments appended. |
| **Manuscript** | Saved chapters only. Gaps = not saved (may still have working segments). |
| **Continuity** | Rolling notes + **character evolution** (as of last saved chapter). No Continuity chat thread. |

---

## Chapter workspace

**Stages:** `1. Plan beats` → `2. Write segments` (tabs + path strip).

**Plan**
- Chat proposes beats from Outline chapter summary → Apply beats to list.
- Insert / reorder / delete beats; order = chapter reading order.

**Write (prose-first layout)**
- Compact **beat strip** on top (chips) — not a competing sidebar.
- Thin “this beat’s plan” context bar.
- **Segment prose** is the hero: tall editor (~half viewport).
- Three clear actions under the editor (with helper text):
  - **Draft with AI** — generate this beat from its plan (fresh draft).
  - **Keep going** — continue from the end if the model stopped mid-scene.
  - **Paste my writing…** — author-supplied text for this beat.
- **Beat summary** = expandable fold: collapsed shows **Done** / **Not done**; expand for larger textarea + Summarize (AI).
- **Save Chapter** / Cancel on a slim bar under that.
- Working chapter = **Preview chapter** disclosure beside Read aloud.

No legacy whole-chapter write button.

---

## Continuity UX

- Full-width (no chat column).
- Rolling notes editable anytime.
- Character evolution cards “as of end of Ch N”.
- **Summaries are not on Continuity:**
  - Per-beat → segment summary on the beat (Write)
  - Per-chapter → chapter summary on Outline
- Cast holds baseline personality/relationships.

## Settings (match live app)

Theme · Ollama URL · Model (+ Refresh) · Thinking · Self-review · Kokoro TTS URL · Test TTS · Idle auto-lock on/off + minutes · Save · Test Ollama.

---

## What stayed from v1 desktop

- Chrome, nav, More menu, Apply + Undo toasts, expand rich fields, help `?`, meter, idle lock, AI log, Settings, versions modal pattern.
- Outline insert / reorder / delete.
- Manuscript collapsed chapters + Read aloud affordances.

---

## Reviewer path (suggested)

1. **E Intake** — four fields only  
2. **F Cast** — relationships + personality  
3. **G Outline** — chapter summary + working/saved badges  
4. **H Plan beats** — beat rows  
5. **H Write segments** — picker + working chapter + Save chapter → Continuity modal  
6. **I Continuity** — evolution cards, no chat  
7. **K Manuscript** — Ch 3 gap = not saved  

---

## Mobile

Approved — see [`mobile/ux-notes.md`](./mobile/ux-notes.md). Implementer handoff: [`../story-builder-segment-impl-handoff.md`](../story-builder-segment-impl-handoff.md).
