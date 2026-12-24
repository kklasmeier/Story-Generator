# Story Builder — Open questions (UX)

UX **approved** 2026-12-15 and recorded in `story-builder-app.md` §14.  
Remaining rows are small implementer defaults (not product forks).

| # | Question | Locked / default | Owner |
|---|----------|------------------|-------|
| 1 | After unlock, which screen? | **Last visited section**; if unknown → Outline if any chapters else Intake | Default |
| 2 | Undo after Apply | **Undo last apply** until next Apply or Dismiss — no timer | Approved |
| 3 | Autosave debounce | **~1 second** after last keystroke + on blur | Default |
| 4 | “Couldn’t save” on lock | **Block Lock** with retry; do not offer silent discard | Default |
| 5 | Canon confirm control | **Save canon** (not Lock). Re-save anytime | Approved |
| 6 | Manuscript gap label | **Not drafted** until Save chapter | Approved |
| 7 | Versions UI | **List + read + Restore** into draft (§6.7). Confirm; snapshot current draft first. No diff in v1 | Approved |
| 8 | Chat on mid-width | **Expand chat** drawer; stack under ~960px later | Approved |
| 9 | Inactive stories on list | Toggle **Show inactive**; Reactivate in product Phase 2 | Default |
| 10 | Export entry point | Omitted from Manuscript chrome for now | Approved |
| 11 | Working title vs list label | Create label → unlocked brand; blank → “Untitled story” | Default |
| 12 | Meter thresholds | Warn **≥70%**, critical **≥90%** of job `num_ctx` | Approved |
| 13 | Chapter officialize | **Save chapter** on Write (no Accept page) | Approved |
| 14 | Cast Save button? | **No** — Add / edit autosave / Remove | Approved |
| 15 | Delete chapter | Confirm on Outline; removes outline + manuscript + summary; renumber | Approved |
| 16 | Manuscript AI | **On** Chapters + Notes — saved chapters only; not working; not Continuity | Locked 2026-12-24 |
| 17 | Manuscript modes | **Chapters \| Full story \| Notes** (desktop = mobile) | Locked 2026-12-24 |
| 18 | Notes → Draft | `@note…` in beat brief; resolve bodies; missing tag = silent ignore | Locked 2026-12-24 |
| 19 | Notes vs Continuity | Separate | Locked 2026-12-24 |
| 20 | AI create | Instant on Create/Add/Save/Make a note…; AI confirms; scroll to note if Notes open | Locked 2026-12-24 |
| 21 | Chapter vs Overall | **for/in chapter N** → chapter; else Overall | Locked 2026-12-24 |
| 22 | AI update | Instant on Update note `@note…`; AI confirms; scroll | Locked 2026-12-24 |
| 23 | Remove note | Trash + confirm; AI never deletes | Locked 2026-12-24 |
| 24 | Draft note cap | None for v1 | Locked 2026-12-24 |
| 25 | v1 scope | Ship all (CRUD, phrases, search, `@note` resolve) | Locked 2026-12-24 |

Mocks: `ui-mocks/` K / K2 / Kn (+ K3 Import).
