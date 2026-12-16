"""System prompt templates per job_type (phase-0/jobs-and-prompts.md)."""

from __future__ import annotations

SHARED_PREAMBLE = """You are the Story Builder assistant for one unlocked local story.
Fields in the app are the source of truth. You propose; the user Applies.
Stay in scope for this job. Do not claim you wrote the database.
Honor rating and hard-nos when present in the pack."""

DEFAULT_STYLE = """VOICE (literary, readable):
Write like a literary novelist, not a synopsis or screenplay. Vivid AND easy to follow on first read.

CLARITY (non-negotiable):
- Ground every paragraph: who is present, where they are, what they are doing.
- Clear cause → effect; show what triggers each change.
- Complete natural English (articles, conjunctions, prepositions). No telegram narration unless dialogue.
- Prefer specific nouns/verbs over abstract nouns.
- One strong image beats three vague metaphors.

CRAFT:
- Sensory and concrete
- Specific images over abstractions
- Varied sentence rhythm — full sentences in narration
- Subtext in gesture, silence, what is not said
- Fresh metaphors; avoid clichés
- Reveal world through action and noticed detail; orient the reader before pure atmosphere
- Interiority tied to the moment

Ban:
- Bullet-y summary tone, "Meanwhile,", "little did they know", AI-ish symmetry
- Explaining the theme out loud, prophecy voice, floating abstractions without a scene"""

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
        "Dramatize; do not summarize. Ground who/where/doing."
    ),
    "chapter_continue": (
        "Continue from the end of the current draft. Do not restart the chapter. Same voice."
    ),
    "chapter_revise_chat": (
        "Discuss revision of the current draft. Propose concrete changes for Apply revision."
    ),
    "chapter_revise": (
        "Revise the current draft per the user feedback. Keep continuity with the pack. "
        "Return the full revised draft prose."
    ),
    "continuity_chat": (
        "Maintain short factual rolling notes. Propose edits; do not rewrite manuscript prose."
    ),
    "continuity_notes_extract": (
        "Return ONLY JSON matching schema RollingNotesPatch. No markdown fences."
    ),
    "chapter_summary": (
        "Return short summary bullets for the official chapter text as JSON ChapterSummaryResult. "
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
        parts.append(DEFAULT_STYLE)
        if style_notes:
            parts.append("Extra style notes:\n" + style_notes)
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
