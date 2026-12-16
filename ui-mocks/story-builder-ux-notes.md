# Story Builder — UX notes (hi-fi mocks)

**Status:** **Owner approved** 2026-12-15 — recorded in [`../story-builder-app.md`](../story-builder-app.md) §14  
**Mocks:** [`index.html`](./index.html) (UI source of truth for v1)  
**Approved model:** autosave fields + **Save chapter** / **Save canon** for official; primary nav Intake/Cast/Outline/Manuscript; Continuity/AI log/Settings under **More**; chat left; idle Stay unlocked / Lock now.

---

## Information architecture

| Layer | Items | Why |
|-------|--------|-----|
| Outside vault | Story list, Unlock, New, Settings | No decrypted content |
| Primary path | Intake → Cast → Outline → Manuscript | Methodology order; one job each |
| Chapter | Entered from Outline/Manuscript only | Avoids another equal top-level tab |
| More | Continuity, AI log, Settings | Needed, not “every session” |

Chat is persistent on Intake / Cast / Outline / Chapter / Continuity. Off on Manuscript (read), AI log (debug), Settings.

**Manuscript:** Chapters start **collapsed** (title + one-line preview); expand to read full prose. **Read aloud** per chapter (official prose → Kokoro via Pi proxy). **Edit** opens Write with **Save chapter** / **Cancel** back to Manuscript.

**Draft Read aloud:** On Write → Draft prose, **Read aloud** speaks the current draft (autosaved text).

**Versions:** **View older versions…** → list (Official / Draft checkpoint) → read selected text → **Restore into draft** (confirm; current draft checkpointed first). Does not change Manuscript until Save chapter.

**Chat drawer:** Docked left by default (~340px). **Expand chat** pulls the panel as a wide drawer over the form (~740px / 78%) with a taller compose box for long descriptions; scrim or **Dock chat** returns it. Chapter briefs and intake dumps are the main reason.

**Rich fields:** Logline, setting, must haves, hard nos, style notes, pressure, who’s-who, optional cast prose, beats, draft, import paste, rolling notes, and chapter summaries use `.field-rich`: **Expand** always on the label row; hover/focus fades in **B / I / lists** as an overlay on the **bottom** of the editor (space reserved — no layout jump). Short single-line fields stay plain inputs.

**Field help (`?`):** Key fields show a small **?** next to the label. Click opens a short popover (what the field is for / how the AI uses it). Click again or elsewhere to close. Copy comes from the field kit in the product spec.

**Outline multi-line:** Purpose, Turn, Hook into next, and Subplot tags are multi-line text areas (resizable), not single-line inputs.

Quiet **next-step** cues on Intake and Cast replace a tutorial without blocking free navigation.

**Cast CRUD:** **+ Add** creates a new person immediately and opens a blank sheet (no Save/Cancel commit). Click a name to edit — fields **autosave** (no cast Save button; Intake keeps **Save canon**). **Remove** confirms, then deletes from the cast.

**Outline chapters:** Fields autosave. Each card has **Delete…** → confirm removes Outline row + Manuscript prose + Continuity summary for that chapter; remaining chapters renumber.

---

## Happy paths

1. **New book:** List → New (strong password warning) → Intake (chat → Apply → edit → **Save canon**) → Cast → Outline → Open chapter → Plan beats → Write → **Save chapter** → Continuity updates → Manuscript. Canon/chapter stay editable; save again anytime.
2. **Import:** Manuscript → Add existing → paste → Save into Manuscript (outline row + prose + summary job).
3. **Resume:** Unlock → last section (implementer; mocks land on Intake after unlock demo).
4. **Idle / lock:** Warning at ~28 min → Stay unlocked or Lock now. Saved work kept; Saving… may be lost.

### Chapter path (must feel obvious)

| Stage | You do | Result |
|-------|--------|--------|
| **1. Plan beats** | Talk in chat → **Apply plan to form** (or type beats) | Scene card + event checklist — not prose |
| **2. Write** | **Write draft from beats** (or Paste) → edit / revise in chat → **Save chapter** | Official chapter in Manuscript + Continuity summary |

Two stages only — no separate Accept page. **Save chapter** is the official promote (same role Accept had). Keystrokes still autosave as draft; Save chapter is the Manuscript write. Revise = chapter chat → Apply revision to draft.

You can Save chapter again later after more edits (Re-save / re-accept under the hood).

---

## Save model (approved)

- **Autosave** all field truth (canon, cast, outline, scene/beats, draft prose, continuity) to encrypted story DB.
- Shell: **Saved** · **Saving…** · **Couldn’t save** (text + icon, not color alone).
- **Apply** = AI → fields + **Undo last apply** (stays until the next Apply, or you dismiss), then autosave.
- **Save chapter** (and re-save) = only path to official manuscript text + continuity summary refresh. No Accept page.
- **Save canon** = promote Intake fields to locked-for-AI canon (editable anytime; save again).
- Draft autosave ≠ official. Idle copy assumes autosave is current.
- Settings connection: explicit **Save connection**. Idle = read-only **30 minutes**.

---

## Apply + undo

One-click Apply on Intake / Cast / Outline / Chapter plan / Continuity notes. After Apply: **Undo last apply** stays available until you Apply again or dismiss it — no countdown. Restores the field values from just before that Apply. No side-by-side diff in v1.

---

## Empty / loading / error patterns

| Pattern | Treatment in mocks |
|---------|-------------------|
| Empty list | A2 — CTA + encryption reminder |
| Wrong password | B2 — fail closed, no reset |
| Password mismatch | C2 — create disabled |
| Ollama wait | Chat **AI status** line: Connecting → Loading model on PC (elapsed, ~20–40s cold) → Replying/Drafting (stream + elapsed) → Done/Error. **Stop** while waiting/generating. See app.md §8.5 |
| Generating | Write toast with Stop + word progress + elapsed (same phases) |
| Context pressure | Meter bar + ●/▲/■ + plain language (~70% warn, ~90% critical) |
| Mid-cutoff | Explicit Continue; AI log can show “Stopped · output limit” |
| Soft delete | Modal → inactive; reactivate later (not v1 UI) |
| Expand editor | Overlay Done/Cancel for long fields |

---

## Changes vs gray sketch

| Sketch | Hi-fi | Why |
|--------|-------|-----|
| 7 equal shell tabs | 4 primary + More | Nav density |
| Save on Cast/Continuity | Autosave + Saved indicator | Idle-lock safety; less friction |
| Idle: Save and lock / Lock without saving | Stay unlocked / Lock now | Matches autosave model |
| Weak meter copy | Bar + severity + reply-headroom warning | Locked context UX |
| “Unlocked story” brand | Working title when unlocked | Orientation |
| Chapter drops story nav | Crumb to Outline + stages | Hierarchy |
| Thin password warning | Warning banner on create | Unrecoverable is serious |
| Settings editable idle | Read-only 30 min | §14 lock |
| Export on Manuscript | Omitted from primary chrome | Thin/later export |

Visual: cool stone paper, deep teal accent, IBM Plex Sans + Source Serif 4 — writing desk, not SaaS purple/glow.

---

## Vault UX

- List: “Locked story” + date only until unlock.
- Unlocked badge + Lock always in shell.
- AI log only while unlocked.
- Soft delete = inactive, not wipe.
