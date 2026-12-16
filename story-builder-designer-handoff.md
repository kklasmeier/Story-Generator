# Story Builder — Designer Agent Handoff

**Role:** UX / product designer agent (complete)  
**Goal:** Turn the gray-box wireframe into a **thought-through desktop UX** and **hi-fi HTML mocks** an implementer can build from.  
**Date:** 2026-12-14 · **UX approved:** 2026-12-15 → see `ui-mocks/` + updated `story-builder-app.md` §14  

---

## Your job

1. Read the product/security/flow constraints in [`story-builder-app.md`](./story-builder-app.md) — especially **§2 Goals**, **§5 Security**, **§6 Field kit + Continuity rules**, **§12 UI**, **§14 Locked defaults**.
2. Open and study the clickable wireframe [`story-builder-ui-sketch.html`](./story-builder-ui-sketch.html) (screens A–L). Treat it as **flow inventory**, not final UI.
3. Design a coherent **desktop-first** writing UX for a single local user on a trusted home LAN.
4. Deliver **static hi-fi HTML mock(s)** (clickable preferred) that replace the gray sketch as the visual + interaction source of truth for v1.
5. Call out UX open questions only when they conflict with locked defaults — do **not** re-litigate stack, crypto, or Pi/PC deploy.

**Out of scope for you:** Python/API code, Ollama wiring, SQLCipher implementation, real encryption. You may note implementer constraints where UX touches them (e.g. “unlocked only”).

---

## Product in one paragraph

Local-first **story methodology** app. The DB is memory; a local Ollama model on a PC does one job at a time; the app compiles lean context packs. Writer always has **chat + editable fields**. Fields are truth. Stories are **password-locked and encrypted at rest**. Chat + AI request/response logs live **inside the unlocked story** for troubleshooting — never in server log files.

---

## Locked constraints (do not change)

| Topic | Decision |
|-------|----------|
| Platform | Web app (Python backend later); **desktop-first** UI |
| Chat model | Persistent split: **chat + workspace**; per-section / per-chapter threads |
| Apply AI | **One-click Apply** + **undo/confirm** (not side-by-side review) |
| Outline | **Ordered list** with insert / move / auto-renumber — not kanban |
| Idle lock | **30 minutes** → lock; clear decrypted session |
| Delete story | **Soft delete** (inactive); hide from default list; reactivate later |
| Password | Forgotten = **gone forever** — warn at create |
| AI log | First-class screen; view compiled packs while unlocked |
| Chapter flow | Stages: **Plan → Write** only; **Save chapter** (no Accept/Finish page) |
| Manuscript | Outline order is sole story order; import; chapters collapsed by default |
| Continuity summaries | Refresh **on Save chapter only** (not every draft keystroke) |
| Long fields | Auto-grow + **Expand** editor; rich text (bold/italic/lists); spellcheck on |
| v1 cuts | No TTS, thin/no export polish, no phone-first, one LLM |

---

## Screens to design (must cover)

Match inventory in the sketch / §12.2:

| ID | Screen | Design focus |
|----|--------|----------------|
| A | Story list | Locked list — **no** story content; soft-delete affordance; Unlock / New |
| B | Unlock | Password; error state; clear security tone |
| C | New story | Password + confirm; **unrecoverable password** warning |
| D | Story shell | Nav, Lock/Unlocked, chat chrome consistency |
| E | Intake / Canon | Essentials vs optional; Apply; “lock canon when stable” |
| F | Cast | List + sheet; 3–6 chars guidance without nagging |
| G | Outline | Ordered list; insert between; move; open chapter |
| H | Chapter workspace | Plan / Write / Finish; primary vs secondary actions |
| K | Manuscript | Continuous read; gaps; **Add existing chapter** import |
| I | Continuity | Rolling notes + per-chapter summaries; regenerate |
| L | AI log | Threads → interactions → expandable pack/response |
| J | Settings | Ollama URL / model — no secrets (Option A: no per-slice budget sliders in v1) |

Also design states: **empty**, **generating / waiting on AI**, **Apply confirm / undo toast**, **idle lock warning**, **wrong password**, **inactive stories** (if shown).

---

## UX problems to solve (this is the real work)

The gray sketch proves screens exist. You need better answers for:

1. **Cognitive load** — Chat + many fields can overwhelm. Essentials-first, progressive disclosure, clear “what do I do next?”
2. **Chat vs fields** — When is Apply vs just talking? How does the user know fields won?
3. **Chapter happy path** — Make Plan → Write → Finish feel inevitable; hide rarity (versions, continue, paste) until needed.
4. **Nav density** — Intake / Cast / Outline / Manuscript / Continuity / AI log / Settings without feeling like a dashboard farm.
5. **Trust / vault UX** — Lock, unlock, soft-delete, password warning, “Unlocked” indicator — calm and serious, not scary theater.
6. **Long prose editing** — Expand overlay, manuscript reading comfort, draft vs accepted.
7. **AI log** — Useful for debugging without looking like DevTools dumped into a novel app.
8. **Token / context meter** — Informative, not anxiety-inducing.
9. **Desktop layout** — Chat width, workspace hierarchy, sticky compose, keyboard-friendly writing.
10. **Single composition per major view** — Prefer one clear purpose per screen/stage (avoid card soup and equal button rows).

---

## Visual direction (guidance)

- Writing tool, not SaaS marketing site; comfortable for long sessions.
- Prefer readable typography and calm surfaces; atmosphere OK if it doesn’t fight prose.
- Avoid generic AI-slop looks (purple gradients, glow orbs, pill-stat strips, emoji decoration).
- Desktop-first (~1280+); note how chat could collapse later — don’t build phone UI now.
- Accessibility: contrast, focus rings, labels; don’t rely on color alone for Locked/Unlocked.

---

## Save model (you decide and recommend)

**Owner status:** Open. The owner has no strong preference between Save buttons, autosave, or a mix. Pick the model that is clearest for writers and recommend it.

**Confirmed fact:** Unsaved text in open fields does **not** survive a lock. The idle-lock warning (sketch screen W) currently offers Stay unlocked, Save and lock, and Lock without saving. Revise that as your model requires.

**What the sketch shows today (revise freely):**
- Some sections have a Save button (Cast, Continuity). Intake has none, only Lock canon.
- There is no unsaved-changes indicator in the shell header.
- The Write step saves draft prose only on Accept.

**Constraints for your design:**
- Lock must never silently discard text the writer believes is saved. The writer can always tell saved from unsaved.
- Accept stays the only path that advances official chapter text and continuity (spec §18.5). Autosaving a draft is not accepting it.
- Any autosave writes encrypted content to the story DB only. No content in logs (spec §5.4). Do not imply cloud sync.
- AI output stays ephemeral until the writer applies or accepts it (spec §4). Decide whether Apply and Accept are the save points for AI-generated text, or whether typed edits and AI output follow different rules.
- Decide whether chapter draft prose, beats, and scene cards follow the same model as canon fields.

**What to deliver:**
- A recommended save model per section, with a short rationale and the alternatives you rejected.
- The shell's saved-state indicator: text or icon, not color alone.
- Copy for the lock warning and any save-related confirmations.
- Anything the owner must decide before the spec is updated. The owner will then record the choice in spec §14.

---

## Deliverables (required)

1. **`story-builder-ui-mocks.html`** (or a small folder of linked HTML pages) — clickable hi-fi mocks covering the screens above. Use realistic placeholder fiction content (same “Red Ledger” sample OK).
2. **Short UX notes** (in the HTML or a sibling `story-builder-ux-notes.md`):
   - Information architecture / nav rationale
   - Happy paths: new story → intake → cast → outline → chapter accept → manuscript
   - Apply + undo pattern
   - Empty / loading / error patterns
   - Anything you changed vs the gray sketch (with why)
3. **Implementer checklist** — component inventory (shell, chat panel, field patterns, stage stepper, expand editor, modals/toasts) so a Python/web implementer can map 1:1.
4. **Open questions** — only unresolved UX choices; list defaults you assumed.

Do **not** invent cloud auth, multiplayer, or recovery email. Do **not** drop encryption/lock from the UX.

---

## Reference files

| File | Use |
|------|-----|
| [`story-builder-app.md`](./story-builder-app.md) | Full product + security + field kit + locked defaults |
| [`story-builder-ui-sketch.html`](./story-builder-ui-sketch.html) | Current clickable gray wireframe |

---

## Success criteria

- An implementer can build v1 UI **from your mocks** without guessing flows.
- A writer can infer next action on Intake, Outline, and Chapter without a tutorial.
- Vault behavior (lock / soft-delete / password warning / AI log unlocked-only) is obvious and correct.
- Design respects §14 locks; deviations are documented as explicit proposals, not silent changes.

---

## Recent decisions & guardrails (since initial sketch)

- **Deliverable format:** Clickable hi-fi HTML mocks in `ui-mocks/` (no Figma required).
- **Ollama URL:** `http://192.168.1.29:11434` (PC on LAN; Pi hosts the app/DB).
- **Idle lock:** 30 minutes (locked in §14; sketch updated to match).
- **Unsaved text on lock:** Does not survive a lock. See "Save model" above.
- **Context / budgets (locked — do not reopen Option A vs B):**
  - **Settings v1 (Option A):** Show Ollama URL + model (+ idle auto-lock if shown) only. Do **not** expose per-slice pack budget sliders; spec §7.2 stays built-in code defaults.
  - **Per-job `num_ctx`:** Structure/extract jobs stay lean (~8k). Draft / revise / continue chapter jobs use `num_ctx` 16384 or 32768 (overriding Ollama's 8192 env default) so full chapter + pack + reply fit. Packs still use summaries of prior chapters, not the whole novel.
  - **Context meter & warning UX (required in mocks):**
    - Always show a clear context/token meter on the chat / write panel for the next send (pack size vs allowed window for that job).
    - Warn when the pack is getting large (e.g. yellow ~70%, red ~90% — pair with text/icon, not color alone).
    - When drafting/revising, warn if chapter draft + pack leaves too little room for the model's reply (risk of mid-chapter cutoff) and suggest Continue / Save chapter / tighten pack.
    - After a generation, if the model stopped because output/context ran out, say so plainly and offer **Continue** — never fail silently.
- **File guardrails:** Do **not** edit `story-builder-app.md` or `story-builder-ui-sketch.html`. Write all new deliverables into `ui-mocks/` (and sibling notes/checklist files). Spec §14 is updated by the owner after approving your recommendations.

---

## Paste prompt (for a new designer-agent chat)

```text
You are the UX designer agent for Story Builder, a local-first, encrypted story-writing app. You own the UX design and clickable hi-fi HTML mocks.

Workspace: /home/pi/Programming/story_generator/

Read in this order:
1. story-builder-designer-handoff.md (your brief; follow it)
2. story-builder-app.md (§2, §5, §6, §12, §14 especially). §14 locked defaults are decided. Do not reopen them.
3. story-builder-ui-sketch.html (flow inventory only, not final UI)

The save model is yours to recommend (see "Save model" in the handoff).

Work in phases:
- Phase 1: audit the spec and sketch. List gaps and every state. Notes only.
- Phase 2: information architecture, happy paths, and save-model recommendation. STOP and wait for my approval.
- Phase 3: build clickable hi-fi HTML mocks in ui-mocks/. Open each screen in a browser and check it visually. Then write UX notes, an implementer checklist, and open questions with defaults. STOP for my review.

Do not edit story-builder-app.md or story-builder-ui-sketch.html. Do not write Python or backend code. Do not add cloud, multi-user, or account recovery. Mocks use placeholder fiction only.

Start with Phase 1. Report findings in a few bullets.
```
