# Story Builder — Implementer checklist (map 1:1 from mocks)

**UX approved 2026-12-15.** Source of truth: [`index.html`](./index.html) + [`story-builder-ux-notes.md`](./story-builder-ux-notes.md) + [`../story-builder-app.md`](../story-builder-app.md) §14.  
Do not treat `story-builder-ui-sketch.html` as final visuals.

---

## Shell & chrome

- [ ] **App frame** — desktop ~1280; raised surface; calm header
- [ ] **Brand** — “Story Builder” on list; working title when unlocked
- [ ] **Primary nav** — Intake · Cast · Outline · Manuscript
- [ ] **More menu** — Continuity · AI log · Settings
- [ ] **Save-state indicator** — Saved / Saving… / Couldn’t save (text + dot; not color alone)
- [ ] **Unlocked badge** — text + icon; Lock control always available
- [ ] **Chapter crumb** — `Outline / Ch N` + stage tabs Plan → Write only
- [ ] **Idle lock modal** — Stay unlocked / Lock now; copy per UX notes
- [ ] **Focus rings** — visible `:focus-visible` on controls

---

## Chat panel (sections with AI)

- [ ] Left column ~340px docked; sticky compose (min ~4 lines, resizable)
- [ ] **Expand chat / Dock chat** — drawer overlays form (~740px / 78%); taller compose; scrim click docks
- [ ] Scope label (`Intake`, `Cast`, `Outline`, `Chapter N`, `Manuscript`)
- [ ] Message bubbles (you / AI); thread per section/chapter
- [ ] Send + section-specific **Apply** (none on Manuscript — phrase-driven notes)
- [ ] Manuscript modes: Chapters | Full story | Notes (desktop = mobile)
- [ ] Notes: instant Create/Add/Save/Make a note… (for/in chapter N else Overall); Update note @note…; AI confirms + scroll; trash; missing @note ignored; no cap
- [ ] **AI status** on chat compose (app.md §8.5): Connecting → Loading model on PC (elapsed) → Replying/Drafting (stream + elapsed) → Done/Error; **Stop**; disable Send while busy
- [ ] Stream responses; time-to-first-token drives “Loading model…” copy (cold load ~20–40s)
- [ ] **Context meter** — bar + token estimate vs job window; OK / warn (~70%) / critical (~90%); icon + text
- [ ] Write-job **reply headroom** warning when draft+pack leave little room
- [ ] After truncated generation: plain message + **Continue** (never silent)
- [ ] Unreachable Ollama: plain error + Retry / Settings

---

## Field patterns

- [ ] Essentials visible; **Show optional** disclosure
- [ ] **Field help `?`** on key labels — click popover with “what this is for”; one open at a time
- [ ] **Rich fields** (logline, setting, must haves, hard nos, style notes, pressure, who’s-who, cast optional prose, beats, draft, import, rolling notes, summaries): always-visible **Expand** on label row; hover/focus fades **B / I / lists** at **bottom of field** (reserved padding — no layout shift); `spellcheck="true"`
- [ ] Short fields stay plain inputs (title, genre, tone, POV, tense, rating, voice, name, role…)
- [ ] Auto-grow + resize + **Expand** overlay (Done / Cancel)
- [ ] Autosave debounce (~1s) + blur; no Save buttons on story fields
- [ ] Apply toast + **Undo last apply** (persists until next Apply or Dismiss — no timer)

---

## Screens

| ID | Build | Notes |
|----|-------|-------|
| A | Story list | Locked cards only; soft-delete modal; inactive toggle |
| A2 | Empty list | CTA + password permanence copy |
| B / B2 | Unlock | Wrong password fail-closed |
| C / C2 | New story | Confirm mismatch; unrecoverable banner |
| E | Intake | Essentials + **Save canon** (re-save anytime; not a freeze) |
| F | Cast | List + sheet; **Add** / select to edit (autosave) / **Remove** (confirm); 3–6 guidance without nag |
| G | Outline | Add / insert / move / auto-renumber / Open / **Delete** (confirm → outline + manuscript + summary); Purpose, Turn, Hook, Subplot tags = multi-line |
| H | Chapter | Stages; Write primary; Paste/Continue/Versions secondary |
| K / K2 / Kn | Manuscript modes | **Chapters \| Full story \| Notes**; AI on Chapters+Notes (saved only); Notes timeline/search/add/trash; `@note` in briefs → Draft (missing = ignore) |
| K2 | Import | Position + paste → Save into Manuscript |
| I | Continuity | Rolling notes; summaries after Save chapter; Regenerate |
| L | AI log | Thread filter; expand pack/response; unlocked only |
| J | Settings | URL + model Save; idle 30 read-only |
| W | Idle | As modal over current section |

---

## Chapter stage actions

- [ ] **Plan:** chat → Apply to scene & beats → Next: Write
- [ ] **Write:** Write draft (AI) / Paste; revise via chapter chat → Apply revision; **Read aloud** on draft; **Save chapter** promotes draft to Manuscript + Continuity (no separate Accept page)
- [ ] **Read aloud (§6.6):** Manuscript per chapter (official text) + Draft prose; Pi proxy → Kokoro; Speaking/Stop/unreachable states; one at a time
- [ ] **Versions (§6.7):** list + read-only preview + Restore into draft (confirm; checkpoint current draft first); Save chapter still required for Manuscript
- [ ] Save chapter again after later edits replaces official text + refreshes that chapter’s summary
- [ ] Shell “Saved” = draft autosave; **Save chapter** = official manuscript promote

---

## Security UX (must not skip)

- [ ] No story content on locked list
- [ ] AI log unavailable when locked; cleared from memory on lock
- [ ] Soft delete only (inactive); no hard wipe in v1 UI
- [ ] Create-time password permanence warning
- [ ] Ops logs never receive prompts/prose (backend; UX must not imply file logs)

---

## Out of v1 UI (do not build from mocks as required)

- Polished export, phone-first layout, reactivate inactive, per-slice budget sliders, side-by-side Apply diff, drag-and-drop outline (↑↓ enough), whole-book read-aloud
- Kokoro wiring may land in Phase 4; **Read aloud** controls are required UX now (disable + “TTS not configured” until wired)
