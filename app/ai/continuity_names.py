"""Deterministic person-name hints for Continuity (backstop when the model skips new_characters)."""

from __future__ import annotations

import re
from typing import Any

from app.db.story import StoryDB

# Common false positives in Title Case prose.
_STOP = frozenset(
    {
        "the",
        "a",
        "an",
        "and",
        "or",
        "but",
        "so",
        "if",
        "as",
        "at",
        "by",
        "for",
        "from",
        "in",
        "into",
        "of",
        "on",
        "to",
        "with",
        "without",
        "he",
        "she",
        "they",
        "we",
        "you",
        "i",
        "it",
        "his",
        "her",
        "their",
        "our",
        "your",
        "my",
        "me",
        "him",
        "them",
        "this",
        "that",
        "these",
        "those",
        "there",
        "here",
        "when",
        "where",
        "what",
        "who",
        "why",
        "how",
        "yes",
        "no",
        "ok",
        "okay",
        "oh",
        "ah",
        "wow",
        "hey",
        "hi",
        "hello",
        "bye",
        "goodbye",
        "thanks",
        "please",
        "sorry",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "today",
        "tonight",
        "tomorrow",
        "yesterday",
        "finally",
        "suddenly",
        "meanwhile",
        "later",
        "after",
        "before",
        "then",
        "next",
        "chapter",
        "beat",
        "scene",
        "guess",
        "what",
        "just",
        "know",
        "ever",
        "back",
        "school",
        "across",
        "town",
        "special",
        "antique",
        "store",
        "called",
    }
)

_STRONG = [
    re.compile(
        r"(?:Hey|Hi|Hello|Bye|Goodbye|See you later),?\s+([A-Z][a-z]{1,20})\b",
        re.M,
    ),
    re.compile(
        r"(?:my|his|her|their)\s+(?:old\s+)?(?:high[- ]school\s+)?"
        r"(?:best\s+)?(?:friend|girlfriend|boyfriend|wife|husband|ex|"
        r"sister|brother|mom|dad|mother|father|neighbor|classmate|boss|"
        r"teacher|coworker)\s*,?\s+([A-Z][a-z]{1,20})\b",
        re.I | re.M,
    ),
    re.compile(
        r"\b(?:friend|girlfriend|boyfriend|wife|husband|ex|sister|brother|"
        r"classmate|neighbor)\s+([A-Z][a-z]{1,20})\b",
        re.M,
    ),
    re.compile(
        r"\b(?:visit(?:ing)?|meet(?:ing)?|see(?:ing)?)\s+"
        r"(?:my\s+)?(?:old\s+)?(?:high[- ]school\s+)?"
        r"(?:girlfriend|boyfriend|friend|ex)\s*,?\s+([A-Z][a-z]{1,20})\b",
        re.I | re.M,
    ),
    re.compile(r"\b(?:called|named)\s+([A-Z][a-z]{1,20})\b", re.M),
    re.compile(
        r"\b([A-Z][a-z]{1,20})'s\s+(?:Secrets|Place|Shop|Store|House)\b",
        re.M,
    ),
]

_WEAK = [
    re.compile(
        r"\b([A-Z][a-z]{1,20})(?:'s)?\s+"
        r"(?:eyes|voice|smile|hand|hands|arms|mind|lips|cheek|cheeks)\b",
        re.M,
    ),
    re.compile(
        r"\b([A-Z][a-z]{1,20})\s+"
        r"(?:said|asked|replied|answered|smiled|turned|giggled|laughed|"
        r"whispered|nodded|shrugged|grinned|sighed|muttered|promised|"
        r"wondered|owned|owns)\b",
        re.M,
    ),
]


def _cast_name_keys(db: StoryDB) -> set[str]:
    keys: set[str] = set()
    for c in db.list_characters():
        name = (c.get("name") or "").strip()
        if name:
            keys.add(name.lower())
            parts = name.split()
            if parts:
                keys.add(parts[0].lower())
        for nick in re.split(r"[,;/|]", c.get("nicknames") or ""):
            n = nick.strip()
            if n:
                keys.add(n.lower())
    return keys


def _context_around(text: str, start: int, end: int, radius: int = 90) -> str:
    a = max(0, start - radius)
    b = min(len(text), end + radius)
    return " ".join(text[a:b].split())[:240]


def _clean_name(raw: str) -> str | None:
    name = (raw or "").strip()
    if len(name) < 2 or len(name) > 24:
        return None
    if not name[0].isupper() or not name[1:].islower():
        return None
    key = name.lower()
    if key in _STOP:
        return None
    return name


def extract_new_people_from_prose(
    prose: str, *, known_names: set[str]
) -> list[dict[str, str]]:
    """Return candidate {name, first_met, role} not in known_names."""
    if not (prose or "").strip():
        return []
    text = prose.replace("\r\n", "\n")
    known = {k.lower() for k in known_names}

    strong: dict[str, tuple[str, str]] = {}
    weak_count: dict[str, int] = {}
    weak_meta: dict[str, tuple[str, str]] = {}

    for rx in _STRONG:
        for m in rx.finditer(text):
            name = _clean_name(m.group(1))
            if not name or name.lower() in known:
                continue
            key = name.lower()
            strong.setdefault(key, (name, _context_around(text, m.start(), m.end())))

    for rx in _WEAK:
        for m in rx.finditer(text):
            name = _clean_name(m.group(1))
            if not name or name.lower() in known:
                continue
            key = name.lower()
            weak_count[key] = weak_count.get(key, 0) + 1
            weak_meta.setdefault(
                key, (name, _context_around(text, m.start(), m.end()))
            )

    out: list[dict[str, str]] = []
    for key, (name, ctx) in strong.items():
        out.append({"name": name, "role": _guess_role(ctx), "first_met": ctx})
    for key, count in weak_count.items():
        if key in strong or count < 2:
            continue
        name, ctx = weak_meta[key]
        out.append({"name": name, "role": _guess_role(ctx), "first_met": ctx})
    return out


def _guess_role(ctx: str) -> str:
    low = (ctx or "").lower()
    if "girlfriend" in low:
        return "old high school girlfriend" if "school" in low or "high" in low else "girlfriend"
    if "best friend" in low:
        return "best friend"
    if "friend" in low:
        return "friend"
    if "secrets" in low or "antique" in low or "store" in low or "shop" in low:
        return "shop owner"
    return ""


def enrich_continuity_new_characters(
    db: StoryDB,
    chapter_id: str | None,
    parsed: dict[str, Any],
) -> dict[str, Any]:
    """Merge prose-derived people into ContinuityUpdate.new_characters before Apply."""
    if not isinstance(parsed, dict) or not chapter_id:
        return parsed

    prose = ""
    ch = db.get_chapter(chapter_id)
    if ch and ch.get("has_official"):
        prose = db.get_official_prose(chapter_id) or ""
    if not (prose or "").strip():
        prose = db.assemble_working_prose(chapter_id) or ""

    known = _cast_name_keys(db)
    existing_new = parsed.get("new_characters")
    if not isinstance(existing_new, list):
        existing_new = []
    already = {
        str(item.get("name") or "").strip().lower()
        for item in existing_new
        if isinstance(item, dict) and item.get("name")
    }
    known |= already

    found = extract_new_people_from_prose(prose, known_names=known)
    if not found:
        parsed["new_characters"] = existing_new
        return parsed

    merged = list(existing_new)
    for item in found:
        key = item["name"].lower()
        if key in already or db.find_character_id_by_name(item["name"]):
            continue
        merged.append(item)
        already.add(key)

    notes = (parsed.get("rolling_notes") or "").strip()
    note_l = notes.lower()
    extras: list[str] = []
    for item in merged:
        name = item["name"]
        if name.lower() in note_l:
            continue
        first = (item.get("first_met") or "").strip()
        if first:
            extras.append(f"- First appearance of {name}: {first}")
        else:
            extras.append(f"- {name} appears in this chapter (not previously on Cast).")
    if extras:
        block = "New people / first meetings:\n" + "\n".join(extras)
        parsed["rolling_notes"] = (notes + "\n\n" + block).strip() if notes else block

    parsed["new_characters"] = merged
    return parsed
