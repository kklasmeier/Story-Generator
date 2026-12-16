# Phase 0 — Job types & prompt templates

Packs MUST follow [`../story-builder-app.md`](../story-builder-app.md) §7 (named slices + MUST INCLUDE/EXCLUDE).  
This file names each `job_type`, output mode, and the **system** obligation. Exact prose may be tuned in Phase 2; obligations are frozen.

---

## Message assembly

```text
system: template(job) + style if prose
context: compiled pack slices (markdown or JSON block)
history: last T messages from THIS thread only
user:   current utterance or button action text
```

Stream when `stream=true` (all chat + draft/revise/continue).

---

## Job catalog

| job_type | Trigger | Thread | Output | `num_ctx` profile |
|----------|---------|--------|--------|-------------------|
| `intake_chat` | Send on Intake | intake | free text | structure |
| `intake_extract` | Apply to essentials | intake | JSON → fields | structure |
| `cast_chat` | Send on Cast | cast | free text | structure |
| `cast_extract` | Apply to selected | cast | JSON → sheet | structure |
| `outline_chat` | Send on Outline | outline | free text | structure |
| `outline_extract` | Apply chapter suggestions | outline | JSON → rows | structure |
| `chapter_plan_chat` | Send on Plan | chapter N | free text | structure |
| `chapter_plan_extract` | Apply plan to form | chapter N | JSON → scene+beats | structure |
| `chapter_draft` | Write draft from beats | chapter N | prose (stream) | **draft** |
| `chapter_continue` | Continue | chapter N | prose (stream) | **draft** |
| `chapter_revise_chat` | Send on Write | chapter N | free text | draft or structure |
| `chapter_revise` | Apply revision | chapter N | prose (stream) | **draft** |
| `continuity_chat` | Send on Continuity | continuity | free text | structure |
| `continuity_notes_extract` | Apply to rolling notes | continuity | JSON → notes | structure |
| `chapter_summary` | Save chapter / Regenerate | continuity* | JSON → summary | structure |

\* `chapter_summary` may set `thread_id` to continuity for AI-log grouping; **default history empty** (§7).

Non-LLM jobs (no Ollama): autosave, Save canon (DB only), Restore version, Delete chapter, soft-delete story, TTS proxy.

---

## Shared system preamble (all jobs)

```text
You are the Story Builder assistant for one unlocked local story.
Fields in the app are the source of truth. You propose; the user Applies.
Stay in scope for this job. Do not claim you wrote the database.
Honor rating and hard-nos when present in the pack.
```

---

## Per-job system addenda (obligations)

### intake_chat / intake_extract
Help fill Intake essentials (logline spine, genre, tone, POV, tense, rating, setting, must/hard nos).  
`intake_extract`: return **only** JSON matching schema `IntakePatch`.

### cast_chat / cast_extract
Add/refine the **selected** character (or propose a new one). Prefer a cast of about 3–6.  
`cast_extract`: JSON `CastSheetPatch` for the selected id/name.

### outline_chat / outline_extract
Shape the ordered chapter list (purpose + turn). Order is story order.  
`outline_extract`: JSON `OutlinePatch` (list of chapter row updates / inserts).

### chapter_plan_chat / chapter_plan_extract
Propose a grounded scene card and 3–7 **concrete event** beats — not prose.  
`chapter_plan_extract`: JSON `ChapterPlan`.

### chapter_draft / chapter_continue / chapter_revise
Include full §9 style block in system.  
Write/continue/revise readable literary prose from the pack.  
`chapter_continue`: do not restart; continue from the draft end.  
`chapter_revise`: apply user feedback to the current draft; keep continuity with pack.

### continuity_chat / continuity_notes_extract
Maintain short factual rolling notes.  
`continuity_notes_extract`: JSON `RollingNotesPatch`.

### chapter_summary
Return short summary bullets for the official chapter text. Optional notes delta.  
JSON `ChapterSummaryResult`. Do not return full chapter prose.

---

## JSON schemas (v1)

### IntakePatch
```json
{
  "working_title": "string?",
  "logline": "string?",
  "genre": "string?",
  "tone": "string?",
  "pov": "string?",
  "tense": "past|present|mixed?",
  "rating": "pg|pg13|r|explicit?",
  "setting": "string?",
  "must_haves": "string?",
  "hard_nos": "string?",
  "themes": "string?",
  "ending_intention": "string?",
  "comps": "string?",
  "style_notes": "string?"
}
```

### CastSheetPatch
```json
{
  "name": "string?",
  "role": "string?",
  "goal": "string?",
  "pressure": "string?",
  "voice": "string?",
  "pov_eligible": "boolean?",
  "whos_who": "string?",
  "appearance": "string?",
  "secret": "string?",
  "arc": "string?",
  "relationships": "string?"
}
```

### OutlinePatch
```json
{
  "chapters": [
    {
      "op": "update|insert",
      "chapter_id": "uuid?",
      "after_chapter_id": "uuid?",
      "title": "string?",
      "pov": "string?",
      "purpose": "string?",
      "turn": "string?",
      "hook": "string?",
      "subplot_tags": "string?"
    }
  ]
}
```

### ChapterPlan
```json
{
  "place": "string",
  "goal": "string",
  "obstacle": "string",
  "pov": "string?",
  "time": "string?",
  "beats": ["concrete event", "..."]
}
```

### RollingNotesPatch
```json
{
  "rolling_notes": "string",
  "mode": "replace|append"
}
```

### ChapterSummaryResult
```json
{
  "summary_bullets": ["...", "..."],
  "rolling_notes_delta": "string?"
}
```

**Validate → retry once (“return only JSON”) → optional repair pass.** Never write unparsed model output into fields.

---

## Pack checklist by job

Copy from app.md §7.3 — compiler must assert excludes. Quick ref:

| job_type | Key includes |
|----------|----------------|
| intake_* | Intake snapshot + intake history |
| cast_* | canon + whos_who + selected sheet + cast history |
| outline_* | canon + whos_who + outline_list + outline history |
| chapter_plan_* | canon + cast + chapter_row + neighbors + rolling_notes + summaries_tail + scene_beats? + chapter history |
| chapter_draft/continue/revise | + style + scene_beats + draft + rolling_notes + summaries_tail + chapter history |
| continuity_* | canon + rolling_notes + summaries_tail + continuity history |
| chapter_summary | official_prose_K + chapter_row + schema; **no** cross-thread history |

---

## Save chapter orchestration (app, not one LLM call)

1. Snapshot official prose → `chapter_versions` kind=`official`  
2. Write `chapter_official` + set `has_official`  
3. Run `chapter_summary` job → `chapter_summaries`  
4. Optionally present `rolling_notes_delta` for Apply  
5. UI may navigate to Manuscript  
