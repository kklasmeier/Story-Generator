"""System prompt templates per job_type (phase-0/jobs-and-prompts.md)."""

from __future__ import annotations

SHARED_PREAMBLE = """You are the Story Builder assistant for one unlocked local story.
Fields in the app are the source of truth. You propose; the user Applies.
Stay in scope for this job. Do not claim you wrote the database.
Honor rating and hard-nos when present in the pack."""

DEFAULT_STYLE = """VOICE (concrete, readable):
Write vivid scene prose that is easy to follow on first read — not synopsis, screenplay, or abstract mood essay.
Every sentence must be imaginable as a real continuous moment — bodies, objects, and space stay consistent.
If Extra style notes are present below, they OVERRIDE this default voice and are mandatory.

CLARITY (non-negotiable):
- Ground every paragraph: who is present, where they are, what they are doing / touching / saying.
- Clear cause → effect; show what triggers each change.
- Complete natural English (articles, conjunctions, possessives). Say "her cover-up," not "the cover-up," when it belongs to someone.
- Prefer specific nouns/verbs (tile, steam, towel, hip, laugh) over abstractions (tension, desire, electricity, somehow, the air between them).
- One strong concrete image beats three vague metaphors or stacked innuendo.

PROP & BODY CONTINUITY (non-negotiable):
- Track what each person is wearing and holding. Do not invent a second pair of trunks, an extra towel, or a prop they already put down.
- If they already changed into a swimsuit, they do not "follow with the trunks."
- Clothes come off or go on in a clear order; hands have at most what they can hold.
- After each beat, the reader should know: where is each person, wet/dry, dressed how, holding what.

PHYSICAL SENSE (non-negotiable):
- Actions must be possible in the space (pool, room, doorway). No impossible leaps, slides, or "splash that carries to the far wall" unless the physics is real and clear.
- Diving, racing, pushing, climbing out: show the steps (leave water → stand → dive; or push-off from wall) so the reader can follow.
- Do not invent surreal motion (skipping across water like stones, walking across deep water as if on a sidewalk) unless the story is explicitly magical and the pack says so.
- If a gesture is unclear to you, write a simpler clear action instead.

DIALOGUE:
- People speak in natural phrases and sentences. Avoid staccato 1–2 word ping-pong ("Races." / "Three lengths." / "Again.") unless a character is breathless, angry, or clipped on purpose — and even then mix in fuller lines.
- Dialogue should sound like talk between these people, not stage directions labeled as speech.
- Use speech tags and beats sparingly; prefer action that shows who is speaking.

CRAFT:
- Sensory-first: what skin, fabric, water, tile, breath actually do
- Short paragraphs OK; dialogue-forward when the scene is people talking / playing
- Varied sentence rhythm; full sentences in narration
- Orient in space before atmosphere; interiority tied to the moment

Ban:
- Telegram / synopsis / screenplay voice
- Bullet-y summary tone, "Meanwhile,", "little did they know", AI-ish symmetry
- Explaining the theme out loud, prophecy voice, floating abstractions without a scene
- Paragraphs of stacked innuendo / purple mood with no clear physical action
- Prop teleportation, wardrobe doubles, and physically incoherent action choreography"""

JOB_ADDENDA: dict[str, str] = {
    "intake_chat": (
        "Help fill Intake essentials (logline spine, genre, tone, POV, tense, rating, "
        "setting, must/hard nos). Propose clear field updates the user can Apply."
    ),
    "intake_extract": (
        "Return ONLY JSON matching schema IntakePatch for the Intake essentials. "
        "Omit keys you are not changing. No markdown fences."
    ),
    "cast_chat": (
        "Add/refine cast members. Prefer about 3–6 people. When the cast is empty, propose "
        "every distinct person from the conversation (e.g. Jimmy and the alien). "
        "Propose sheet updates for Apply."
    ),
    "cast_extract": (
        "Return ONLY JSON matching schema CastPatch: {\"characters\":[...]} with one op per person. "
        "Use op \"insert\" for new people (required when the cast list is empty). "
        "Use op \"update\" with character_id for an existing sheet. "
        "Include every distinct person discussed (not only the selected sheet). "
        "No markdown fences."
    ),
    "outline_chat": (
        "Shape the ordered chapter list (purpose + turn). Order is story order. "
        "Propose chapter row updates for Apply."
    ),
    "outline_extract": (
        "Return ONLY JSON matching schema OutlinePatch (list of chapter ops). "
        "No markdown fences."
    ),
    "chapter_plan_chat": (
        "Propose a grounded scene card and 3–7 concrete event beats — not prose."
    ),
    "chapter_plan_extract": (
        "Return ONLY JSON matching schema ChapterPlan (place, goal, obstacle, beats[]). "
        "No markdown fences."
    ),
    "chapter_draft": (
        "Write readable literary prose from the scene card and beats in the pack. "
        "Dramatize; do not summarize. Ground who/where/doing. "
        "Before each new action, silently check wardrobe/props and physical possibility. "
        "Prefer a clear ordinary motion over a flashy impossible one. "
        "Dialogue should sound spoken aloud; avoid one-word exchanges as the default rhythm."
    ),
    "chapter_continue": (
        "Continue from the end of the current draft. Do not restart the chapter. Same voice. "
        "Preserve who is wearing/holding what from the text you are continuing. "
        "Keep physical choreography coherent; natural dialogue."
    ),
    "chapter_revise_chat": (
        "Discuss revision of the current draft. Propose concrete changes for Apply revision. "
        "Flag prop mistakes, impossible physics, and telegraphic dialogue when you see them."
    ),
    "chapter_revise": (
        "Revise the current draft per the user feedback. Keep continuity with the pack. "
        "Fix prop/wardrobe continuity and physically incoherent action. "
        "Normalize unnatural one-word dialogue into speech people would actually say, unless feedback asks otherwise. "
        "Return the full revised draft prose."
    ),
    "chapter_draft_review": (
        "You are reviewing the current chapter draft in the pack. "
        "Check fidelity to scene beats and recent chat direction, prop/wardrobe continuity, "
        "physically coherent action, and natural dialogue. "
        "Return the FULL corrected chapter prose only — no preamble, no bullet critique, no markdown fences. "
        "If the draft is already sound, return it unchanged (still full prose)."
    ),
    "chapter_selection_rewrite": (
        "The user message contains BEFORE context, SELECTED passage, AFTER context, and FEEDBACK. "
        "Rewrite ONLY the SELECTED passage per the feedback. "
        "Use BEFORE/AFTER for continuity (tense, POV, props, who is where) but do NOT rewrite or echo them. "
        "Return only the replacement text for the selection — no preamble, no fences, no labels."
    ),
    "continuity_chat": (
        "Maintain short factual rolling notes. Propose edits; do not rewrite manuscript prose."
    ),
    "continuity_notes_extract": (
        "Return ONLY JSON matching schema RollingNotesPatch. No markdown fences."
    ),
    "chapter_summary": (
        "Return short summary bullets for the official chapter text as JSON ChapterSummaryResult. "
        "Cover the whole chapter as provided (opening through ending) — do not invent an abrupt cutoff. "
        "If the text contains an omission marker, note that the middle was skipped and still summarize both sides. "
        "Do not return full chapter prose. Optional rolling_notes_delta only."
    ),
}

JSON_SCHEMAS: dict[str, dict] = {
    "IntakePatch": {
        "type": "object",
        "properties": {
            "working_title": {"type": "string"},
            "logline": {"type": "string"},
            "genre": {"type": "string"},
            "tone": {"type": "string"},
            "pov": {"type": "string"},
            "tense": {"type": "string", "enum": ["past", "present", "mixed"]},
            "rating": {"type": "string", "enum": ["pg", "pg13", "r", "explicit"]},
            "setting": {"type": "string"},
            "must_haves": {"type": "string"},
            "hard_nos": {"type": "string"},
            "themes": {"type": "string"},
            "ending_intention": {"type": "string"},
            "comps": {"type": "string"},
            "style_notes": {"type": "string"},
        },
        "additionalProperties": False,
    },
    "CastSheetPatch": {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "role": {"type": "string"},
            "goal": {"type": "string"},
            "pressure": {"type": "string"},
            "voice": {"type": "string"},
            "pov_eligible": {"type": "boolean"},
            "whos_who": {"type": "string"},
            "appearance": {"type": "string"},
            "secret": {"type": "string"},
            "arc": {"type": "string"},
            "relationships": {"type": "string"},
        },
        "additionalProperties": False,
    },
    "CastPatch": {
        "type": "object",
        "properties": {
            "characters": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "op": {"type": "string", "enum": ["update", "insert"]},
                        "character_id": {"type": "string"},
                        "name": {"type": "string"},
                        "role": {"type": "string"},
                        "goal": {"type": "string"},
                        "pressure": {"type": "string"},
                        "voice": {"type": "string"},
                        "pov_eligible": {"type": "boolean"},
                        "whos_who": {"type": "string"},
                        "appearance": {"type": "string"},
                        "secret": {"type": "string"},
                        "arc": {"type": "string"},
                        "relationships": {"type": "string"},
                    },
                    "required": ["op"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["characters"],
        "additionalProperties": False,
    },
    "OutlinePatch": {
        "type": "object",
        "properties": {
            "chapters": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "op": {"type": "string", "enum": ["update", "insert"]},
                        "chapter_id": {"type": "string"},
                        "after_chapter_id": {"type": "string"},
                        "title": {"type": "string"},
                        "pov": {"type": "string"},
                        "purpose": {"type": "string"},
                        "turn": {"type": "string"},
                        "hook": {"type": "string"},
                        "subplot_tags": {"type": "string"},
                    },
                    "required": ["op"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["chapters"],
        "additionalProperties": False,
    },
    "ChapterPlan": {
        "type": "object",
        "properties": {
            "place": {"type": "string"},
            "goal": {"type": "string"},
            "obstacle": {"type": "string"},
            "pov": {"type": "string"},
            "time": {"type": "string"},
            "beats": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["place", "goal", "obstacle", "beats"],
        "additionalProperties": False,
    },
    "RollingNotesPatch": {
        "type": "object",
        "properties": {
            "rolling_notes": {"type": "string"},
            "mode": {"type": "string", "enum": ["replace", "append"]},
        },
        "required": ["rolling_notes"],
        "additionalProperties": False,
    },
    "ChapterSummaryResult": {
        "type": "object",
        "properties": {
            "summary_bullets": {"type": "array", "items": {"type": "string"}},
            "rolling_notes_delta": {"type": "string"},
        },
        "required": ["summary_bullets"],
        "additionalProperties": False,
    },
}

SCHEMA_FOR_JOB = {
    "intake_extract": "IntakePatch",
    "cast_extract": "CastPatch",
    "outline_extract": "OutlinePatch",
    "chapter_plan_extract": "ChapterPlan",
    "continuity_notes_extract": "RollingNotesPatch",
    "chapter_summary": "ChapterSummaryResult",
}


def system_prompt(job_type: str, *, include_style: bool = False, style_notes: str | None = None) -> str:
    parts = [SHARED_PREAMBLE, JOB_ADDENDA.get(job_type, "Stay in scope.")]
    if include_style:
        notes = (style_notes or "").strip()
        if notes:
            parts.append(
                "STORY STYLE NOTES (mandatory — override defaults when they conflict):\n"
                + notes
            )
        parts.append(DEFAULT_STYLE)
    schema_name = SCHEMA_FOR_JOB.get(job_type)
    if schema_name:
        import json

        parts.append(
            "JSON schema "
            + schema_name
            + ":\n"
            + json.dumps(JSON_SCHEMAS[schema_name], separators=(",", ":"))
        )
    return "\n\n".join(parts)
