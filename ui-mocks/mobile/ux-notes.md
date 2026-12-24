# Story Builder — Mobile UX notes (segment workflow)

**Status:** Manuscript Notes locked for build (parity with desktop)  
**Mocks:** [`index.html`](./index.html) + [`mobile.css`](./mobile.css)  
**Date:** 2026-12-24  
**Shell:** Form primary + **Chat chip → bottom sheet**

---

## Locked shell decisions

| # | Topic | Decision |
|---|--------|----------|
| 1 | Chat access | **Compact Chat chip** → draggable sheet |
| 2 | Manuscript modes | **Chapters \| Full story \| Notes** |
| 3 | Lock | **More only** |
| 4 | Shipping | **One URL**, adaptive shell |

---

## Manuscript Notes (locked)

Same product rules as desktop [`../story-builder-ux-notes.md`](../story-builder-ux-notes.md):

- Instant create on Create / Add / Save / Make a note…  
- Chapter if **for/in chapter N**; else Overall  
- Instant update on Update note `@note…`  
- AI confirms create/update; if Notes tab open → scroll to note  
- Trash + confirm; AI never deletes  
- Missing `@note` → silent ignore at Draft  
- No note-count cap  

**Chat on:** Chapters + Notes (Manuscript scope). **Off:** Full story, Import, Continuity, …

---

## Demo path

**… → Manuscript Chapters → Make a note for chapter 2… → Notes tab (scrolled) → Plan `@note` → Write.**
