# Story Builder — Desktop UX notes (segment workflow)

**Status:** Manuscript Notes locked for build  
**Mocks:** [`index.html`](./index.html) + [`mocks.css`](./mocks.css)  
**Date:** 2026-12-24  

---

## Information architecture

| Layer | Items | Why |
|-------|--------|-----|
| Outside vault | Story list, Unlock, New, Settings | Unchanged |
| Primary path | Intake → Cast → Outline → Manuscript | Methodology order |
| Manuscript modes | **Chapters \| Full story \| Notes** (same as mobile) | Peer tabs under Manuscript |
| Chapter | From Outline / Manuscript | Plan beats → Write segments |
| More | Continuity, AI log, Settings | Continuity has **no chat** |

**Chat on:** Intake, Cast, Outline, Chapter, Manuscript **Chapters** + **Notes**.  
**Chat off:** Full story, Continuity, AI log, Settings, vault, Import.

---

## Manuscript Notes (locked for build)

| Topic | Decision |
|-------|----------|
| Modes | **Chapters \| Full story \| Notes** on desktop and mobile |
| AI pack | Saved chapters only — not working segments, not Continuity |
| Create (AI) | Instant on **Create / Add / Save / Make a note…** (and “Make a note of…”) |
| Chapter vs Overall | Chapter when user says **for / in chapter N…**; otherwise **Overall** |
| Update (AI) | Instant on **Update note @note…** |
| Confirm | AI replies that it created or updated the note (id + tag) |
| Scroll | If Notes tab is open (or user opens it), **scroll to that note** + flash |
| Remove | Trash icon → confirm; AI never deletes |
| Missing `@note` in brief | Silent ignore at Draft — **no warn**, no strip |
| Note count in Draft | **No cap** for v1 |
| `@note` placement | In the **beat brief** text; Draft resolves bodies as reference |
| Continuity | Separate — world state after Save ≠ research notes |
| v1 scope | Ship all of the above (including AI note search) |

---

## Field kit

| Screen | Fields / behavior |
|--------|-------------------|
| **Intake / Cast / Outline** | Unchanged |
| **Chapter · Plan** | Beats; `@note…` in briefs; Insert @note… |
| **Chapter · Write** | Resolved note ref bar when tags found |
| **Manuscript · Chapters** | Saved chapters + gaps; AI chat |
| **Manuscript · Full story** | Continuous read; no chat |
| **Manuscript · Notes** | Timeline / All; search; + Add; trash; AI chat |
| **Continuity** | Rolling notes + evolution; no chat |

---

## Reviewer path

1. **K** Chapters → chat → *Make a note for chapter 2…* → confirm  
2. **Kn** Notes → see scrolled/flashed note  
3. **K2** Full story  
4. **H Plan** — `@note` in brief → **Write** ref bar  

---

## Mobile

Parity — [`mobile/ux-notes.md`](./mobile/ux-notes.md).
