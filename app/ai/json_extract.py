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


def _close_truncated_json_object(raw: str) -> Optional[str]:
    """Best-effort close for model output cut off mid-string / mid-object."""
    start = raw.find("{")
    if start < 0:
        return None
    s = raw[start:]
    in_str = False
    esc = False
    stack: list[str] = []
    for ch in s:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            stack.append("}")
        elif ch == "[":
            stack.append("]")
        elif ch in "}]":
            if stack and stack[-1] == ch:
                stack.pop()
    candidate = s
    if in_str:
        candidate += '"'
    candidate = re.sub(r",\s*$", "", candidate.rstrip())
    while stack:
        candidate += stack.pop()
    try:
        json.loads(candidate)
        return candidate
    except json.JSONDecodeError:
        # Trailing commas before closers
        cleaned = re.sub(r",\s*([}\]])", r"\1", candidate)
        try:
            json.loads(cleaned)
            return cleaned
        except json.JSONDecodeError:
            return None


def parse_json_object(text: str) -> dict[str, Any]:
    raw = _strip_fences(text)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Try to find first {...}
        m = re.search(r"\{[\s\S]*\}", raw)
        candidates = []
        if m:
            candidates.append(m.group(0))
        closed = _close_truncated_json_object(raw)
        if closed:
            candidates.append(closed)
        data = None
        for cand in candidates:
            try:
                data = json.loads(cand)
                break
            except json.JSONDecodeError:
                continue
        if data is None:
            raise ExtractError("invalid_json")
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


def _normalize_intake_rating(value: str) -> str:
    """Models often return 'R' / 'PG-13'; schema requires lowercase enum tokens."""
    raw = (value or "").strip()
    compact = re.sub(r"[\s_]+", "", raw.lower())
    aliases = {
        "g": "pg",
        "pg": "pg",
        "pg13": "pg13",
        "pg-13": "pg13",
        "r": "r",
        "ratedr": "r",
        "r-rated": "r",
        "rrated": "r",
        "ma": "r",
        "mature": "r",
        "nc17": "explicit",
        "nc-17": "explicit",
        "explicit": "explicit",
        "x": "explicit",
    }
    return aliases.get(compact, raw.lower() if raw.lower() in ("pg", "pg13", "r", "explicit") else raw)


def _coerce(value: Any, spec: dict, key: str) -> Any:
    t = spec.get("type")
    if t == "string":
        if value is None:
            return ""
        if not isinstance(value, str):
            value = str(value)
        if key == "rating" and "enum" in spec:
            value = _normalize_intake_rating(value)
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
            # Models often use legacy keys or omit op — normalize before validate.
            raw = dict(ch)
            if "summary" not in raw:
                for alt in ("chapter_summary", "turn", "hook"):
                    if raw.get(alt):
                        raw["summary"] = raw[alt]
                        break
            op = (raw.get("op") or "").strip().lower()
            if op in ("add", "create", "new", "append", ""):
                raw["op"] = "insert"
            elif op in ("edit", "patch", "replace"):
                raw["op"] = "update"
            # Drop unknown keys before schema check
            for drop in ("chapter_summary", "turn", "hook", "pov", "subplot_tags"):
                raw.pop(drop, None)
            cleaned.append(_validate_against(props, raw))
        return {"chapters": cleaned}
    if name == "CastPatch":
        # Accept common aliases when the model uses cast/people instead of characters.
        if "characters" not in data:
            for alt in ("cast", "people", "members"):
                if isinstance(data.get(alt), list):
                    data = {**data, "characters": data[alt]}
                    break
        props = schema["properties"]["characters"]["items"]

        def _normalize_cast_op(raw: dict[str, Any]) -> dict[str, Any]:
            item = dict(raw)
            op = (item.get("op") or "").strip().lower()
            if op in ("add", "create", "new", "append", "insert", ""):
                item["op"] = "insert"
            elif op in ("edit", "patch", "replace", "update"):
                item["op"] = "update"
            else:
                item["op"] = "insert"
            return item

        # Bare single character object (models often omit characters[] wrapper).
        if "characters" not in data and any(
            k in data for k in ("name", "op", "personality", "role", "nicknames")
        ):
            one = _validate_against(props, _normalize_cast_op(data))
            if _looks_like_multi_person_cast_sheet(one):
                raise ExtractError(
                    "multi_person_sheet",
                    "Cast extract mashed several people into one sheet",
                )
            return {"characters": [one]}
        characters = data.get("characters")
        if not isinstance(characters, list):
            raise ExtractError("bad_type", "characters")
        cleaned = []
        for ch in characters:
            if not isinstance(ch, dict):
                raise ExtractError("bad_type", "characters")
            cleaned.append(_validate_against(props, _normalize_cast_op(ch)))
        # One array item that clearly describes many people → force a retry.
        if len(cleaned) == 1 and _looks_like_multi_person_cast_sheet(cleaned[0]):
            raise ExtractError(
                "multi_person_sheet",
                "Cast extract mashed several people into one characters[] item",
            )
        return {"characters": cleaned}
    return _validate_against(schema, data)


def _looks_like_multi_person_cast_sheet(sheet: dict[str, Any]) -> bool:
    """Heuristic: one sheet whose name/body clearly enumerates several people."""
    name = (sheet.get("name") or "").strip()
    body = "\n".join(
        str(sheet.get(k) or "")
        for k in ("nicknames", "role", "personality", "relationships")
    )
    # "Jake Briggs, Lila Soren, Mia Chen"
    if name.count(",") >= 2:
        return True
    if re.search(r"\band\b", name, re.I) and len(re.findall(r"[A-Z][a-z]+", name)) >= 3:
        return True
    # Numbered cast dump inside a single field
    if len(re.findall(r"(?m)^\s*\d+[\).:-]\s+\S+", body)) >= 2:
        return True
    # Repeated "Name:" / "Name —" labels (case-sensitive — avoid matching "- Bullet text")
    if len(re.findall(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\s*[:：—–]", body)) >= 2:
        return True
    return False


def repair_json_text(text: str) -> Optional[str]:
    """Best-effort: extract / close outermost JSON object."""
    try:
        obj = parse_json_object(text)
        return json.dumps(obj, ensure_ascii=False)
    except ExtractError:
        closed = _close_truncated_json_object(_strip_fences(text))
        if not closed:
            return None
        try:
            obj = json.loads(closed)
            if isinstance(obj, dict):
                return json.dumps(obj, ensure_ascii=False)
        except json.JSONDecodeError:
            return None
        return None


RETRY_USER = (
    "Your previous reply was not valid JSON for this job. "
    "Return ONLY a single complete JSON object matching the schema. "
    "For CastPatch wrap people in {\"characters\":[...]} — never a bare person object. "
    "For BeatPlan each brief must be rich (multi-line / bulleted details from the chat), "
    "not a single vague sentence. "
    "No markdown, no commentary, do not truncate."
)
