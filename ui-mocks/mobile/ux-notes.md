# Story Builder — Mobile UX notes (segment workflow)

**Status:** Aligned with desktop segment cutover + [`../../docs/functional-spec-segment-workflow.md`](../../docs/functional-spec-segment-workflow.md)  
**Mocks:** [`index.html`](./index.html) + [`mobile.css`](./mobile.css)  
**Date:** 2026-12-19  
**Shell:** Form primary + **Chat chip → bottom sheet** (same as prior mobile approval)

---

## Locked shell decisions (unchanged)

| # | Topic | Decision |
|---|--------|----------|
| 1 | Chat access | **Compact Chat chip** → draggable sheet. Hidden while open / on no-chat screens. |
| 2 | Full story | Manuscript mode: **Chapters \| Full story** |
| 3 | Lock | **More only** — no top-bar Lock |
| 4 | Shipping | **One URL**, adaptive shell |

---

## Segment workflow (parity with desktop)

| Screen | Mobile fields / behavior |
|--------|--------------------------|
| **Intake** | Title, logline, tone, rating. Chat → Apply. |
| **Cast** | Name, nicknames, role, personality, relationships. |
| **Outline** | Collapsed cards: title + **Saved / Working** + Open. Expand → purpose + **chapter summary**. |
| **Chapter · Plan** | Ordered beat rows (label + brief). Chat proposes → Apply beats. |
| **Chapter · Write** | Beat chips → context → **segment prose** → Draft / Keep going / Paste → **Beat summary** fold (Done/Not done) → sticky **Save Chapter** + ··· |
| **Manuscript** | Saved chapters only. Gaps = Working (segments exist, not saved). |
| **Continuity** | Rolling notes + character evolution. **No chat.** Summaries live on Write / Outline. |
| **Settings** | Theme · Ollama · think · self-review · TTS · idle — match live app. |

---

## Chat on / off

**On:** Intake, Cast, Outline, Chapter (beat plan + segment revise).  
**Off:** Manuscript, Full story, Continuity, AI log, Settings, vault.

Sheet Apply labels:
- Plan → **Apply beats to list**
- Write → **Apply revision to draft**

---

## Chapter happy path (phone)

1. Outline → **Open** (or Manuscript gap → Open).
2. **1. Plan beats** — chip → propose → Apply → edit/reorder → **Next: Write segments**.
3. **2. Write** — pick beat chip → prose → optional Beat summary → **Save Chapter**.
4. Sheet: Continuity one-shot → Apply / Skip → Manuscript.

**Thumbs:** Primary = **Save Chapter**. Secondary under **···** (Read aloud, Preview, Versions, Cancel, Edit plan beats).

---

## Mobile vs desktop (chrome only)

| Desktop | Mobile |
|---------|--------|
| Left chat column | Chat chip → sheet |
| Top nav | Bottom tabs + More sheet |
| Full Story peer nav | Manuscript mode toggle |
| Lock in chrome | More → Lock |
| Beat chips with short labels | Compact numbered chips (✓ / now) |
| Seg actions in a 3-col grid | Stacked full-width buttons |

**Unchanged product rules:** Fields are truth; Save Chapter gates Manuscript; Continuity one-shot; no Continuity chat; autosave working segments.

---

## Implementer checklist

- [ ] Adaptive shell: desktop split vs mobile tabbar + Chat chip
- [ ] Lock only in More
- [ ] Chat sheet drag + remember height; Apply always visible
- [ ] Continuity = form-only (hide chip)
- [ ] Outline Saved/Working badges mirror Save Chapter
- [ ] Write: beat chips, tall prose, summary fold Done/Not done, Save Chapter sticky
- [ ] Safe-area + keyboard avoidance; touch ≥44px
- [ ] Reuse desktop tokens (stone/teal, IBM Plex + Source Serif 4)

---

## Demo path

**Unlock → Intake → Cast → Outline → Plan beats → Write segments → Save Chapter → Continuity sheet → Manuscript.**  
Lock via **More → Lock story**.
