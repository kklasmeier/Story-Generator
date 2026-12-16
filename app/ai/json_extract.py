"""Validate → retry once → optional repair. Never write unparsed output into fields."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from app.ai.prompts import JSON_SCHEMAS, SCHEMA_FOR_JOB


class ExtractError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        super().__init__(detail or code)


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    return t.strip()


def parse_json_object(text: str) -> dict[str, Any]:
    raw = _strip_fences(text)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Try to find first {...}
        m = re.search(r"\{[\s\S]*\}", raw)
        if not m:
            raise ExtractError("invalid_json")
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError as exc:
            raise ExtractError("invalid_json") from exc
    if not isinstance(data, dict):
        raise ExtractError("not_object")
    return data


def _validate_against(schema: dict, data: dict[str, Any]) -> dict[str, Any]:
    """Lightweight schema check (types + enums + required)."""
    props = schema.get("properties") or {}
    required = schema.get("required") or []
    additional = schema.get("additionalProperties", True)

    for key in required:
        if key not in data:
            raise ExtractError("missing_required", key)

    out: dict[str, Any] = {}
    for key, value in data.items():
        if key not in props:
            if additional is False:
                continue  # drop unknown rather than fail hard on repair
            continue
        spec = props[key]
        out[key] = _coerce(value, spec, key)
    for key in required:
        if key not in out:
            raise ExtractError("missing_required", key)
    return out


def _coerce(value: Any, spec: dict, key: str) -> Any:
    t = spec.get("type")
    if t == "string":
        if value is None:
            return ""
        if not isinstance(value, str):
            value = str(value)
        if "enum" in spec and value not in spec["enum"]:
            raise ExtractError("bad_enum", key)
        return value
    if t == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in ("true", "false"):
            return value.lower() == "true"
        raise ExtractError("bad_type", key)
    if t == "array":
        if not isinstance(value, list):
            raise ExtractError("bad_type", key)
        item_spec = spec.get("items") or {"type": "string"}
        return [_coerce(v, item_spec, key) for v in value]
    if t == "object":
        if not isinstance(value, dict):
            raise ExtractError("bad_type", key)
        return _validate_against(spec, value)
    return value


def validate_job_json(job_type: str, text: str) -> dict[str, Any]:
    name = SCHEMA_FOR_JOB.get(job_type)
    if not name:
        raise ExtractError("not_json_job")
    schema = JSON_SCHEMAS[name]
    data = parse_json_object(text)
    # nested array items for OutlinePatch
    if name == "OutlinePatch":
        props = schema["properties"]["chapters"]["items"]
        chapters = data.get("chapters")
        if not isinstance(chapters, list):
            raise ExtractError("bad_type", "chapters")
        cleaned = []
        for ch in chapters:
            if not isinstance(ch, dict):
                raise ExtractError("bad_type", "chapters")
            cleaned.append(_validate_against(props, ch))
        return {"chapters": cleaned}
    if name == "CastPatch":
        # Legacy: a single CastSheetPatch object (no characters[]) → one update op.
        # Apply resolves character_id (selected sheet / name match) or creates if none.
        if "characters" not in data:
            sheet = _validate_against(JSON_SCHEMAS["CastSheetPatch"], data)
            return {"characters": [{"op": "update", **sheet}]}
        props = schema["properties"]["characters"]["items"]
        characters = data.get("characters")
        if not isinstance(characters, list):
            raise ExtractError("bad_type", "characters")
        cleaned = []
        for ch in characters:
            if not isinstance(ch, dict):
                raise ExtractError("bad_type", "characters")
            cleaned.append(_validate_against(props, ch))
        return {"characters": cleaned}
    return _validate_against(schema, data)


def repair_json_text(text: str) -> Optional[str]:
    """Best-effort: extract outermost JSON object."""
    try:
        obj = parse_json_object(text)
        return json.dumps(obj, ensure_ascii=False)
    except ExtractError:
        return None


RETRY_USER = (
    "Your previous reply was not valid JSON for this job. "
    "Return ONLY a single JSON object matching the schema. No markdown, no commentary."
)
