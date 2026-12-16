# Phase 0 — Schema (SQLCipher per story)

**Normative for Phase 1.** One encrypted SQLite file per story on **piOther** (path TBD, e.g. `data/stories/{story_id}.sqlite`).

**Convention**
- `enc_*` = authenticated ciphertext envelope (see `crypto-and-logging.md`)
- Plaintext columns must not reveal story content (ids, order, timestamps, flags, crypto params, non-secret settings copies are ok)

---

## App-level registry (optional small DB or plaintext index)

If a separate `app.sqlite` (or JSON) lists stories for the locked story list:

| Column | Type | Notes |
|--------|------|-------|
| story_id | UUID PK | |
| created_at / updated_at | ISO timestamptz | |
| active | INTEGER | 1=active, 0=inactive (soft delete) |
| inactivated_at | nullable | |
| list_label_enc | BLOB nullable | Optional encrypted list label; UI shows “Locked story” until unlock |
| db_path | TEXT | Relative path to story SQLCipher file |
| crypto_version | INTEGER | |

No passwords stored. Unlock opens the story file with user password → data key.

---

## Per-story database

### `meta`
| Column | Notes |
|--------|-------|
| key | e.g. `schema_version`, `story_id` |
| value | plaintext string |

### `vault`
| Column | Notes |
|--------|-------|
| kdf_salt | BLOB |
| kdf_params_json | plaintext (argon2id/scrypt params) |
| key_envelope | BLOB — data key wrapped by password-derived key |
| crypto_version | INTEGER |

### `story_canon`
Single-row (or key/value) essentials + Save canon marker.

| Column | Notes |
|--------|-------|
| working_title_enc | |
| list_label_enc | optional |
| logline_enc | markdown |
| genre_enc | |
| tone_enc | |
| pov_enc | |
| tense | plaintext enum ok: `past` \| `present` \| `mixed` — or encrypt if preferred |
| rating | plaintext enum ok: `pg` \| `pg13` \| `r` \| `explicit` — or encrypt |
| setting_enc | |
| must_haves_enc | |
| hard_nos_enc | |
| themes_enc | optional |
| ending_intention_enc | optional |
| comps_enc | optional |
| style_notes_enc | optional |
| style_rules_enc | §9 defaults + overrides |
| canon_saved_at | nullable timestamptz — last **Save canon** |
| canon_snapshot_enc | BLOB — frozen pack blob used as `canon` slice (updated on Save canon) |
| updated_at | |

Autosave writes field columns; **Save canon** refreshes `canon_snapshot_enc` + `canon_saved_at`.

### `characters`
| Column | Notes |
|--------|-------|
| id | UUID PK |
| sort_order | INTEGER plaintext |
| name_enc | |
| role_enc | |
| goal_enc | |
| pressure_enc | |
| voice_enc | |
| pov_eligible | INTEGER 0/1 plaintext ok |
| whos_who_enc | |
| appearance_enc | optional |
| secret_enc | optional |
| arc_enc | optional |
| relationships_enc | optional |
| created_at / updated_at | |

### `chapters`
| Column | Notes |
|--------|-------|
| id | UUID PK |
| sort_order | INTEGER plaintext — **outline order** (renumber on reorder) |
| title_enc | |
| pov_name_enc | |
| purpose_enc | |
| turn_enc | |
| hook_enc | optional |
| subplot_tags_enc | optional |
| has_official | INTEGER 0/1 — true after Save chapter / import |
| created_at / updated_at | |

Display number = `sort_order` (1-based in UI).

### `chapter_scene`
One row per chapter (Plan stage).

| Column | Notes |
|--------|-------|
| chapter_id | PK/FK |
| place_enc | |
| goal_enc | |
| obstacle_enc | |
| pov_enc | |
| time_enc | |
| beats_enc | markdown / structured list as markdown |
| updated_at | |

### `chapter_draft`
Live working prose (autosave).

| Column | Notes |
|--------|-------|
| chapter_id | PK/FK |
| prose_enc | |
| updated_at | |
| word_count | INTEGER plaintext ok (approx) |

### `chapter_official`
Manuscript text after Save chapter / import.

| Column | Notes |
|--------|-------|
| chapter_id | PK/FK |
| prose_enc | |
| saved_at | |
| version_id | FK → chapter_versions (the official snapshot) |

### `chapter_versions`
| Column | Notes |
|--------|-------|
| id | UUID PK |
| chapter_id | FK |
| version_num | INTEGER monotonic per chapter |
| kind | `official` \| `draft_checkpoint` plaintext |
| prose_enc | |
| created_at | |

### `continuity`
| Column | Notes |
|--------|-------|
| story_id | singleton |
| rolling_notes_enc | |
| updated_at | |

### `chapter_summaries`
| Column | Notes |
|--------|-------|
| chapter_id | PK/FK |
| summary_enc | markdown / bullets |
| updated_at | |

### `chat_threads`
| Column | Notes |
|--------|-------|
| id | UUID PK |
| scope | `intake` \| `cast` \| `outline` \| `continuity` \| `chapter` |
| chapter_id | nullable FK — required when scope=`chapter` |
| created_at / updated_at | |

Unique: one thread per `(scope)` for non-chapter; one per `(scope, chapter_id)` for chapter.

### `chat_messages`
| Column | Notes |
|--------|-------|
| id | UUID PK |
| thread_id | FK |
| role | `user` \| `assistant` |
| content_enc | |
| created_at | |

No system rows required in DB (system is compiled per call).

### `ai_interactions`
| Column | Notes |
|--------|-------|
| id | UUID PK |
| thread_id | FK nullable |
| chapter_id | nullable |
| job_type | see jobs-and-prompts.md |
| model | plaintext |
| created_at | |
| latency_ms | |
| ttft_ms | nullable — time to first token |
| prompt_tokens / completion_tokens | nullable |
| ok | INTEGER |
| error_code | nullable plaintext |
| options_json | non-secret options (num_ctx, temperature, …) |
| request_enc | full messages/pack sent |
| response_enc | raw model output |

### `settings_local` (may live in app DB, not story file)
| Column | Notes |
|--------|-------|
| ollama_base_url | plaintext |
| ollama_model | plaintext |
| tts_base_url | plaintext |
| updated_at | |

Idle lock duration fixed at 30 minutes in code (§14) — display-only in UI.

---

## Delete / reorder semantics

| Action | Effect |
|--------|--------|
| Soft-delete story | `active=0` on registry; file retained |
| Delete chapter | Remove chapter row + scene, draft, official, versions, summary; renumber `sort_order`; drop chapter chat thread + messages (or cascade) |
| Remove character | Delete character row |
| Reorder chapters | Update `sort_order` only; Manuscript follows |

---

## Schema version

`meta.schema_version = 1` at Phase 1 ship. Migrations later bump this.
