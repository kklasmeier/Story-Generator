# Functional Spec — Segment / Beat-first Story Builder

**Status:** Aligned for build handoff  
**Date:** 2026-12-19  
**Driver:** Mag-Mell-class storytelling model works best on short, focused prose units; current “write whole chapter from a bullet list” under-uses the model.  
**Build stance:** **Greenfield cutover.** Existing story content, old Intake/Cast/Outline/beat/draft shapes, and legacy “write whole chapter” are **throwaway** — no migration, no preserve-old-fields path. Implement the new model; wipe/replace prior data and UI as needed.  
**Out of scope for this doc:** low-level API shapes, exact schemas, UI polish. Those belong to the build agent.

---

## 1. Problem

1. The preferred model writes **excellent short scenes**, not long one-shot chapters.
2. Chapter “beats” today are a **single text blob**; draft jobs pack **chapter chat history** and often the **existing draft**, so regenerating ignores updated beats.
3. The current field kit is heavier than needed for this storytelling workflow.

**Goal:** Atomic write unit = **chapter segment (one beat)**; chapters = **ordered stitches of segments**; foundation fields = **minimal but enough**.

---

## 2. Design principles

| # | Principle |
|---|-----------|
| P1 | **Segment is the write atom.** AI generates one beat/segment at a time. |
| P2 | **Forms beat chat for structure.** Outline/beat rows are source of truth; chat proposes; user Applies / edits. |
| P3 | **Order is reading order.** Reorder chapters → Full story order; reorder beats → how that chapter reads. |
| P4 | **Partial planning is normal.** A handful of chapters / incomplete beat lists are fine. |
| P5 | **Minimal canon.** Only fields that change what the model writes stay Essential. |
| P6 | **Progress via summaries.** After each segment, a short segment summary feeds the next write — not the full prior prose (avoids model confusion). |
| P7 | **Save chapter gates the Full story.** Working chapter view can show all segments; Full story / Manuscript only after explicit Save chapter. |

---

## 3. Clarifications (glossary)

### What was a “scene card”? (current app — going away)

In today’s Story Builder, under Plan, each chapter has a **scene card**: fields like **Place**, **Goal**, **Obstacle**, plus optional POV/time, sitting above a single **Beats** text box. That whole block was meant to ground one chapter draft.

**Decision for this redesign:** We are **not** carrying the scene card forward. Your beat/segment list replaces it. Place/goal/obstacle are not separate chapter fields unless we later add optional per-beat notes.

### What “chat history in Write” meant (question 5)

Today, Plan and Write share one chapter chat. When you click **Write draft**, the AI also receives recent messages from that chat (old plan talk, earlier drafts). That can override the beats form.

**Locked:** When writing a **segment**, do **not** feed Plan/beat-planning chat history. The Write pack uses only the concrete fields listed in §6.4. Chat is for *planning* (outline / beats) and for *revise feedback* you type for that segment — not as a second outline.

### What “OWUI steps 4+” meant (question 6)

You had described steps 1–3 (Intake → Outline → Beats). “Steps 4+” meant: please describe how you finish a chapter in Open WebUI after beats exist (write segment 1 → summarize → write 2 → … → save). You’ve now answered that via items 1 and 4; it’s captured in §5.

---

## 4. Information model (locked from alignment)

### 4.1 Intake (Essential)

| Field | Notes |
|-------|--------|
| **Working title** | Project name |
| **Logline** | Story spine |
| **Tone** | Feel / voice |
| **Rating** | Content boundary |

**Removed (do not keep as Optional):** genre, POV, tense, setting, must haves, hard nos, themes, ending, comps, style notes, and any other prior Intake fields. New Intake = these four only.

### 4.2 Cast (Essential per character)

| Field | Notes |
|-------|--------|
| **Name** | Identity |
| **Nicknames** | Alternate names prose may use |
| **Role** | Protagonist, ally, etc. |
| **Personality** | **Free text only** — baseline how they act / sound (starting state) |
| **Relationships** | Free text — how this person relates to other cast members (allies, rivalry, secret, history, etc.) |

**Removed (do not keep):** goal, pressure, voice, POV flag, who’s-who, appearance, secret, arc, and other prior Cast fields. New Cast = these five only.

**Note:** Baseline Personality/Relationships stay on the cast sheet. **As-of-chapter character state** lives under Continuity (§4.5) and updates after Save chapter — that evolution is what later beat-plan / write packs prefer when present.

### 4.3 Outline (chapter list)

| Field | Notes |
|-------|--------|
| **Title** | Chapter title |
| **Purpose** | What the chapter is for |
| **Chapter summary** | **Planned up front** as intent; **primary input when AI first proposes beats**. After segments exist, user can **refresh summary from assembled segment prose** (AI assist) so the stored summary matches what was actually written. |

List ops: add / insert / reorder / renumber / delete / autosave. Partial outlines OK. AI helps build ordered list from chat → Apply.

### 4.4 Beat / segment (first-class, ordered under a chapter)

| Field | Notes |
|-------|--------|
| **Order** | Position; defines chapter reading / assembly order |
| **Beat label** | Short list title (e.g. “Pool dare”) |
| **Beat brief** | Plan text for this segment (what must happen) |
| **Segment prose** | Draft writing for this beat only |
| **Segment summary** | **Short summary written/saved after the segment is drafted** (AI or user). Feeds the **next** segment write. |

List ops: add / insert / reorder / delete / autosave. Reorder = chapter read order.

**No scene card** on the chapter.

### 4.5 Continuity (book-level state)

| Field / artifact | Notes |
|------------------|--------|
| **Rolling notes** | Freeform book facts (who knows what, time, open threads, injuries, etc.) — updated by one-shot Continuity assist after Save chapter |
| **Character evolution (per character, as of last saved chapter)** | **New.** After Save chapter, Continuity assist proposes an updated “as of end of chapter N” snapshot per cast member (how they are *now* — attitude, knowledge, relationship shifts, wounds, resolve, etc.). Stored in Continuity (not overwrite of baseline Cast Personality unless user chooses). **Fed into later Beat-plan (and Write segment) packs** so planning/prose use current character state |

**Cross-chapter truth:** Continuity (rolling notes + character evolution) is the book-level memory. It is **not too light if Applied after each Save** before planning/writing later chapters. Segment summaries only cover *within* the current chapter.

---

## 5. Target workflow (aligned)

```text
1. Intake
   → Working title, logline, tone, rating

2. Outline (partial OK)
   → Chat + Apply → ordered chapters (title, purpose, chapter summary)
   → Chapter summary written as plan/intent

3. Chapter → plan beats
   → AI uses chapter summary (+ purpose, slim canon/cast) to propose ordered beats
   → User insert / reorder / edit beat labels + briefs

4. Write segments (loop)
   → Select beat k → AI writes segment prose for that beat only
   → After segment is written → save a short segment summary
   → Next beat: AI gets prior segment summaries (not full prior prose)
   → In Chapter view: read all segment prose appended together (working chapter)

5. Save chapter (explicit)
   → Promotes chapter into Full story / Manuscript
   → One-shot Continuity: rolling notes + **character evolution as of end of this chapter**
   → User Applies before relying on that state in later chapters
   → Until Save: chapter does NOT appear in Full story

6. Optional: refresh this chapter’s outline **chapter summary** from assembled segment prose
   (so later re-plans / reader-facing summary match what was written)
```

### Display rules

| View | What you see |
|------|----------------|
| **Chapter (working)** | All current segment prose **appended in beat order** (readable whole chapter while drafting) |
| **Full story / Manuscript** | Only chapters that have been **Saved**; each saved chapter shows assembled segment prose |
| **Continuity update** | Runs / is offered **after Save chapter**, based on the saved chapter — not after each segment |

---

## 6. AI assist inventory

For each use: **Goes in** (context pack) · **Produces / goes out** · **Chat history** · **Happy path**.  
The user’s latest message for that action is always included. “Chat history” = prior messages in **that** thread only.

---

### 6.1 Intake assist

| | |
|--|--|
| **Goes in** | Current working title, logline, tone, rating (may be empty). **Intake chat history.** |
| **Produces** | Proposed updates to working title, logline, tone, rating → user **Applies**. |
| **Chat history** | **Yes** — Intake thread only. |
| **Does not get** | Cast, outline, beats, any prose. |
| **Happy path** | **Both equally first-class (locked):** user may fill title/logline/tone/rating by hand, or chat → AI proposes → Apply. Neither path is preferred. |

---

### 6.2 Cast assist

| | |
|--|--|
| **Goes in** | Intake four. Current cast (name, nicknames, role, personality, **relationships** per person). **Cast chat history.** |
| **Produces** | Proposed cast members / field updates → user **Applies**. |
| **Chat history** | **Yes** — Cast thread only. |
| **Does not get** | Outline, beats, segment prose, Full story. |
| **Happy path** | **Both equally first-class (locked):** user may fill cast sheets by hand, or chat → AI proposes → Apply. Neither path is preferred. |

---

### 6.3 Outline assist

| | |
|--|--|
| **Goes in** | Intake four. Full cast (name, nicknames, role, personality, relationships). Current chapter list (title, purpose, chapter summary). **Outline chat history.** |
| **Produces** | Proposed ordered chapters (title, purpose, chapter summary) → user **Applies**. |
| **Chat history** | **Yes** — Outline thread only. |
| **Does not get** | Beat lists, segment prose, Full story. |
| **Happy path** | **Confirmed:** chat → AI proposes chapter list → Apply; user can also add/edit/reorder by hand. |

---

### 6.4 Beat-plan assist (per chapter)

| | |
|--|--|
| **Goes in** | Intake four. Cast (including relationships). **Character evolution snapshots** from Continuity (as-of latest saved chapter), when present — preferred over baseline Personality alone for “who they are now.” Rolling notes (current). This chapter’s **title, purpose, chapter summary**. Current beat list (labels + briefs). Optional: prior **saved** chapters’ titles + chapter summaries only. **Beat-plan chat history** (this chapter). |
| **Produces** | Proposed ordered beats (label + brief) → user **Applies**. |
| **Chat history** | **Yes** — Beat-plan thread for that chapter. |
| **Does not get** | Segment prose, Full story, other chapters’ beat lists. |
| **Happy path** | **Confirmed:** chapter summary + current character evolution fuel beat proposals → Apply; user can also add/edit/reorder beats by hand. |

---

### 6.5 Write segment

| | |
|--|--|
| **Goes in** | Intake four. Cast (including relationships). **Character evolution** from Continuity when present. Rolling notes (current). Chapter title, purpose, chapter summary. **Current beat** label + brief. Beat-label index (order only). **Prior segment summaries** (1…k−1). Current segment prose only if continuing/revising **this** beat. User’s write/revise instruction for this action. |
| **Produces** | Segment prose for **this beat only** (into the beat’s draft field). |
| **Chat history** | **No** — does **not** include Intake/Cast/Outline/Beat-plan threads. Only this action’s instruction (and revise feedback if that is the action). |
| **Does not get** | Prior segment **prose**, future beat briefs, plan chat, other chapters’ prose. |
| **Happy path** | **Confirmed:** select beat → Write segment → prose lands on that beat. Pack as above; no plan chat history; prior continuity = segment summaries only. |

---

### 6.6 Segment summary (after segment written)

| | |
|--|--|
| **Goes in** | This segment’s prose. Beat label + brief. Chapter title. |
| **Produces** | Short **segment summary** saved on that beat (feeds later Write segment packs). |
| **Chat history** | **No.** |
| **Does not get** | Other segments’ prose, any plan/write chat threads. |
| **Happy path** | **Confirmed:** after a segment is written (auto or one-click); summary stored on the beat. No chat history. |

---

### 6.7 Continuity assist (after Save chapter)

| | |
|--|--|
| **Goes in** | Assembled saved chapter prose (preferred). Current rolling continuity notes. Current character-evolution snapshots (if any). Cast baselines (name, personality, relationships) for reference. Prior saved chapter summaries (tail). |
| **Produces** | (1) Proposed **rolling-notes** updates. (2) Proposed **character evolution** per cast member “as of end of this chapter.” User **Applies** (timing: only after Save chapter). |
| **Chat history** | **No** — **one-shot** on Save chapter (no Continuity chat thread for this assist). |
| **Does not get** | Unrelated chapters’ full prose; does not run per-segment; no prior continuity chat. |
| **Happy path** | **Confirmed:** Save chapter → Full story → one-shot Continuity (notes + character evolution) → Apply before planning later chapters. |

### 6.7b Refresh chapter summary (optional assist)

| | |
|--|--|
| **Goes in** | Assembled working or saved chapter prose (segments in order). Current chapter title / purpose / existing summary. |
| **Produces** | Updated **chapter summary** on the outline row (reflects what was written). User Applies. |
| **Chat history** | **No** — one-shot. |
| **Happy path** | After segments are drafted (or after Save), refresh summary so it matches the prose. |

---

### 6.8 Quick matrix

| AI use | Chat history? | Path | Main inputs | Main outputs |
|--------|---------------|------|-------------|--------------|
| Intake | **Yes** (Intake) | **C** — hand-fill or chat+Apply, equal | Intake fields + chat | Title, logline, tone, rating |
| Cast | **Yes** (Cast) | **C** — hand-fill or chat+Apply, equal | Intake + cast (+ relationships) + chat | Cast rows / fields |
| Outline | **Yes** (Outline) | Confirmed OK | Intake + cast + outline + chat | Chapter list |
| Beat-plan | **Yes** (per chapter) | Confirmed OK | Intake + cast + **char evolution** + rolling notes + chapter summary + beats + chat | Beat list |
| Write segment | **No** (instruction only) | Confirmed OK | Intake + cast + **char evolution** + rolling notes + chapter + beat + prior **segment summaries** | Segment prose |
| Segment summary | **No** | Confirmed OK | This segment prose | Segment summary |
| Continuity | **No** (one-shot) | After Save chapter | Saved chapter + notes + cast baselines | Notes delta + **character evolution** |
| Refresh chapter summary | **No** (one-shot) | After segments / Save | Assembled chapter prose | Updated chapter summary |

---

## 7. UX surfaces

| Screen | Role |
|--------|------|
| Intake | Working title, logline, tone, rating only |
| Cast | Name, nicknames, role, personality, relationships |
| Outline | Chapters: title, purpose, chapter summary (plan + optional refresh from prose) |
| Chapter workspace | Beat list + selected beat editor; **working read** = all segments appended |
| Full story / Manuscript | **Saved chapters only**, outline order, each chapter = assembled segments |
| Continuity | Rolling notes + **character evolution** (as of last saved chapter); one-shot after Save |

**Primary actions:** Plan beats → Write this segment → (auto/assist) Segment summary → next. **Save chapter** when ready for Full story + Continuity.

---

## 8. Locked decisions

| Topic | Decision |
|-------|----------|
| Save vs working view | Working chapter shows all segments appended; Full story only after **Save chapter** |
| Continuity | Updates **after Save chapter**; **one-shot**; produces rolling notes **and character evolution** |
| Character evolution | Per cast member “as of end of chapter N”; stored in Continuity; fed into Beat-plan + Write segment |
| Cast relationships | Essential free-text field on each cast member |
| Scene card | **Dropped** |
| Chapter summary | Planned up front for beats; **refresh-from-prose** assist included |
| Next-segment context | **Prior segment summaries only** — no prior segment prose; seams OK under active user management |
| Cross-chapter context | Rolling notes + character evolution in Beat-plan and Write packs (Apply Continuity after Save before later chapters) |
| Write vs plan chat | Write segment packs **do not** use beat-plan chat history |
| Intake / Cast | **Replace** with new essentials only; remove old fields |
| Existing data | **Throwaway** — wipe/replace on implement; no migration |
| Personality | Free text (baseline); evolution is Continuity |
| Legacy whole-chapter write | **Drop** — not in UI |
| Multi-step process cost | Accepted — required given local model limits |
| Smooth joins pass | Not required for v1 |
| Paste full chapter / split | Deferred |

---

## 9. Acceptance criteria (updated)

1. Intake with only title, logline, tone, rating is enough to proceed.  
2. Cast supports name, nicknames, role, personality, **relationships**.  
3. Outline supports title, purpose, chapter summary; partial lists; AI Apply; reorder; **refresh summary from prose**.  
4. Chapter has ordered beats; AI can propose beats from **chapter summary** (+ character evolution / rolling notes); insert/reorder.  
5. User writes **one segment** at a time; working chapter view shows all segments appended.  
6. After each segment, a **segment summary** is saved and used for the next segment write.  
7. Write segment pack includes character evolution + rolling notes when present; no plan chat history; within-chapter prior = **segment summaries only**.  
8. Full story shows a chapter **only after Save chapter**.  
9. Continuity one-shot after Save chapter updates rolling notes **and character evolution**.  
10. No scene card; no legacy whole-chapter write button.  
11. Old Intake/Cast/Outline-extra fields and existing story data are not preserved across the cutover.

---

## 10. Non-goals (this pass)

- Multi-user / cloud  
- Replacing encryption  
- Full world bible  
- One-shot whole-novel generation  
- Scene card  
- Legacy whole-chapter write  
- Migrating or preserving pre-cutover stories / field kits  

---

## 11. Alignment checklist

- [x] Essentials for Intake / Cast / Outline (§4)  
- [x] Cast includes **relationships**; Continuity includes **character evolution** (§4.2, §4.5)  
- [x] Beat entity includes segment summary (§4.4)  
- [x] Working chapter vs Full story vs Continuity timing (§5)  
- [x] Scene card clarified and dropped (§3, §4.4)  
- [x] Chapter summary = plan-up-front + refresh-from-prose (§4.3, §6.7b)  
- [x] AI field packs defined (§6); Beat-plan/Write get evolution + rolling notes  
- [x] Write segment excludes plan chat history; within-chapter = summaries only  
- [x] Intake/Cast replaced; data throwaway; legacy whole-chapter dropped  
- [x] Acceptance criteria (§9)  

**Desktop mocks:** [`ui-mocks/index.html`](../ui-mocks/index.html) + [`ui-mocks/story-builder-ux-notes.md`](../ui-mocks/story-builder-ux-notes.md) — approved.  
**Mobile mocks:** [`ui-mocks/mobile/`](../ui-mocks/mobile/) + [`ui-mocks/mobile/ux-notes.md`](../ui-mocks/mobile/ux-notes.md) — approved.  
**Build handoff:** [`../story-builder-segment-impl-handoff.md`](../story-builder-segment-impl-handoff.md) (paste prompt for implementer).

---

## 12. Traceability — current → proposed

| Current | Proposed |
|---------|----------|
| Intake many essentials | Title, logline, tone, rating |
| Cast: goal/pressure/voice/POV/who’s-who… | Name, nicknames, role, personality, **relationships** |
| Continuity notes only | Rolling notes + **character evolution** after Save |
| Outline: purpose + turn (+ …) | Title, purpose, **chapter summary** (plan) |
| Scene card + beats blob | Ordered beat/segment rows (no scene card) |
| Write whole chapter | Write one segment; append in chapter view |
| Draft pack + plan chat history | Segment pack + **prior segment summaries** |
| Manuscript anytime after draft save chapter | Full story only after **Save chapter** |
| Continuity after save chapter | Same timing — after Save chapter |
| Existing stories / old field kits | **Wipe on cutover** — no migration |
