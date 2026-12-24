#!/usr/bin/env python3
"""
Rebuild Continuity by replaying each Saved chapter through continuity_update,
auto-Applying after every chapter, and printing how notes/evolution grow.

Requires Ollama (same settings as the app). Writes a markdown report under
./continuity_rebuild_out/<story_id>/ by default.

Usage (on the data host, usually piOther / .148):

  cd /home/pi/story_generator   # or the SSHFS mount path
  .venv/bin/python scripts/rebuild_continuity.py
  # or:
  STORY_ID=… STORY_PASSWORD='…' .venv/bin/python scripts/rebuild_continuity.py --reset

Options:
  --reset          Clear rolling notes + evolution before replay (default)
  --keep           Keep existing Continuity and only walk chapters (merge path)
  --dry-run        Run AI proposals but do not Apply / do not write Continuity
  --from-chapter N Start at outline sort_order N (inclusive)
  --to-chapter N   Stop at outline sort_order N (inclusive)
  --story-id ID    Skip the picker
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import re
import sys
import textwrap
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.ai.continuity_names import enrich_continuity_new_characters  # noqa: E402
from app.ai.jobs import apply_parsed, run_chat_job  # noqa: E402
from app.crypto.envelopes import wipe_bytes  # noqa: E402
from app.crypto.vault import unlock_data_key  # noqa: E402
from app.db.registry import Registry  # noqa: E402
from app.db.settings import app_settings  # noqa: E402
from app.db.story import StoryDB  # noqa: E402


CONTINUITY_MSG = (
    "Update Continuity as of the end of this saved chapter. "
    "rolling_notes must keep prior facts and ADD concrete inventory, places, "
    "first meetings, and what people last discussed or did — not emotion-only lines. "
    "Include new_characters for anyone introduced who is not already on Cast. "
    "Return JSON ContinuityUpdate."
)


def _safe(name: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", (name or "").strip())[:80] or "x"


def _open_story(sqlite_path: Path, story_id: str, password: str | None) -> StoryDB:
    vault = StoryDB.read_vault_for_unlock(sqlite_path)
    if vault.get("passwordless"):
        password = ""
    dek = unlock_data_key(
        password or "",
        kdf_salt=vault["kdf_salt"],
        kdf_params_json=vault["kdf_params_json"],
        key_envelope=vault["key_envelope"],
    )
    return StoryDB.open_existing(sqlite_path, story_id, dek)


def _display_name(record) -> str:
    """Plaintext list name from registry — never opens the vault."""
    label = (record.list_label or "").strip()
    if label:
        return label
    if record.passwordless:
        return "Untitled story"
    return "Locked story (no list name yet)"


def _pick_story(stories_dir: Path) -> str:
    registry = Registry()
    records = registry.list_stories(include_inactive=True)
    # Prefer registry order; append any orphan sqlite files not in registry.
    by_id = {r.story_id: r for r in records}
    files = sorted(stories_dir.glob("*.sqlite"))
    ordered: list[tuple[str, Path, Any]] = []
    for r in records:
        path = stories_dir / f"{r.story_id}.sqlite"
        if path.is_file():
            ordered.append((r.story_id, path, r))
    for p in files:
        if p.stem not in by_id:
            ordered.append((p.stem, p, None))
    if not ordered:
        raise SystemExit(f"No stories in {stories_dir}")

    print("Stories (list name is plaintext; encrypted working title needs unlock):")
    for i, (sid, path, rec) in enumerate(ordered, start=1):
        size = path.stat().st_size
        if rec is None:
            name = "Unknown (not in registry)"
            flags = ""
        else:
            name = _display_name(rec)
            bits = []
            if not rec.active:
                bits.append("inactive")
            if rec.passwordless:
                bits.append("no password")
            else:
                bits.append("password")
            flags = f" · {', '.join(bits)}" if bits else ""
        print(f"  {i}) {name}")
        print(f"      id={sid}{flags}  ({size} bytes)")
    choice = input("Pick number (or paste story id): ").strip()
    if choice.isdigit() and 1 <= int(choice) <= len(ordered):
        return ordered[int(choice) - 1][0]
    return choice


def _snap(db: StoryDB) -> dict[str, Any]:
    evo = db.get_character_evolution()
    name_by_id = {c["id"]: (c.get("name") or c["id"][:8]) for c in db.list_characters()}
    chars = evo.get("characters") or {}
    labeled = {
        name_by_id.get(cid, cid[:8]): (text or "")
        for cid, text in chars.items()
    }
    return {
        "rolling_notes": db.get_rolling_notes() or "",
        "as_of": evo.get("as_of_title")
        or (
            f"Ch {evo['as_of_sort_order']}" if evo.get("as_of_sort_order") else None
        ),
        "evolution": labeled,
        "cast_names": sorted(name_by_id.values()),
    }


def _fmt_block(title: str, body: str) -> str:
    body = (body or "").rstrip() or "(empty)"
    return f"### {title}\n\n```\n{body}\n```\n"


def _fmt_evo(evo: dict[str, str]) -> str:
    if not evo:
        return "(none)"
    lines = []
    for name in sorted(evo.keys()):
        text = (evo[name] or "").strip() or "(empty)"
        lines.append(f"- **{name}:** {text}")
    return "\n".join(lines)


def _print_step(header: str, before: dict[str, Any], after: dict[str, Any], *, created: list[str]) -> None:
    print()
    print("=" * 72)
    print(header)
    print("=" * 72)
    print("\n--- Rolling notes (after) ---")
    print(textwrap.shorten(after["rolling_notes"].replace("\n", " · "), width=500, placeholder="…")
          if after["rolling_notes"] else "(empty)")
    print(f"\nNotes length: {len(before['rolling_notes'])} → {len(after['rolling_notes'])} chars")
    print("\n--- Character evolution (after) ---")
    for name, text in sorted(after["evolution"].items()):
        prev = (before["evolution"].get(name) or "").strip()
        mark = "NEW" if name not in before["evolution"] else ("upd" if text != prev else "same")
        short = textwrap.shorten((text or "").replace("\n", " "), width=120, placeholder="…")
        print(f"  [{mark}] {name}: {short}")
    if created:
        print("\n--- New cast created ---")
        for n in created:
            print(f"  + {n}")


async def _run_one_chapter(
    db: StoryDB,
    *,
    story_id: str,
    chapter: dict[str, Any],
    dry_run: bool,
) -> dict[str, Any]:
    before = _snap(db)
    parsed = None
    error = None
    async for item in run_chat_job(
        db,
        job_type="continuity_update",
        message=CONTINUITY_MSG,
        story_id=story_id,
        chapter_id=chapter["id"],
        persist_chat=False,
    ):
        if item.get("event") == "status":
            phase = item.get("phase") or ""
            detail = item.get("detail") or ""
            if phase in ("connecting", "loading_model", "generating", "applying"):
                print(f"  … {phase}{(': ' + detail) if detail else ''}", flush=True)
        if item.get("event") == "done":
            parsed = item.get("parsed")
        if item.get("event") == "error":
            error = item.get("error_code") or item.get("detail") or "error"

    created_names: list[str] = []
    if error:
        return {
            "ok": False,
            "error": error,
            "before": before,
            "after": before,
            "parsed": None,
            "created": [],
        }

    if not parsed:
        return {
            "ok": False,
            "error": "no_parsed_json",
            "before": before,
            "after": before,
            "parsed": None,
            "created": [],
        }

    # Backstop: pull names like Fifi / Susan from prose if the model omitted them.
    parsed = enrich_continuity_new_characters(db, chapter["id"], parsed)
    ai_new = [
        str(item.get("name") or "")
        for item in (parsed.get("new_characters") or [])
        if isinstance(item, dict) and item.get("name")
    ]
    if ai_new:
        print(f"  new_characters → {', '.join(ai_new)}")

    if dry_run:
        # Preview only — show what would be applied without writing.
        after_preview = {
            "rolling_notes": (parsed.get("rolling_notes") or "").strip() or before["rolling_notes"],
            "as_of": chapter.get("title") or f"Ch {chapter.get('sort_order')}",
            "evolution": dict(before["evolution"]),
            "cast_names": before["cast_names"],
        }
        for item in parsed.get("character_evolution") or []:
            if not isinstance(item, dict):
                continue
            who = (item.get("name") or item.get("character_id") or "?").strip()
            after_preview["evolution"][who] = item.get("evolution") or ""
        for item in parsed.get("new_characters") or []:
            if isinstance(item, dict) and item.get("name"):
                created_names.append(str(item["name"]))
        return {
            "ok": True,
            "error": None,
            "before": before,
            "after": after_preview,
            "parsed": parsed,
            "created": created_names,
            "dry_run": True,
        }

    result = apply_parsed(
        db,
        story_id=story_id,
        job_type="continuity_update",
        parsed=parsed,
        chapter_id=chapter["id"],
    )
    after = _snap(db)
    created_ids = result.get("created_ids") or []
    name_by_id = {c["id"]: c.get("name") or c["id"][:8] for c in db.list_characters()}
    created_names = [name_by_id.get(cid, cid[:8]) for cid in created_ids]
    return {
        "ok": True,
        "error": None,
        "before": before,
        "after": after,
        "parsed": parsed,
        "created": created_names,
        "dry_run": False,
    }


async def async_main(args: argparse.Namespace) -> int:
    config.ensure_data_dirs()
    stories_dir = config.STORIES_DIR
    story_id = args.story_id or os.environ.get("STORY_ID") or _pick_story(stories_dir)
    live = stories_dir / f"{story_id}.sqlite"
    if not live.is_file():
        print(f"Missing live DB: {live}", file=sys.stderr)
        return 1

    password = args.password
    if password is None:
        password = os.environ.get("STORY_PASSWORD")
    if password is None:
        password = getpass.getpass("Story password (blank if passwordless): ")

    settings = app_settings.get()
    print(f"Ollama: {settings.get('ollama_base_url')} · model={settings.get('ollama_model')}")
    print(f"Story:  {live}")

    db = _open_story(live, story_id, password or None)
    dek = db._dek
    out = Path(
        args.out
        or os.environ.get("CONTINUITY_REBUILD_OUT")
        or str(ROOT / "continuity_rebuild_out" / story_id)
    )
    out.mkdir(parents=True, exist_ok=True)
    report_path = out / f"rebuild_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    report: list[str] = [
        f"# Continuity rebuild — `{story_id}`",
        f"Generated: {datetime.now().isoformat(timespec='seconds')}",
        f"Mode: {'dry-run (no writes)' if args.dry_run else 'auto-apply'}"
        + ("; reset Continuity first" if args.reset and not args.dry_run else ""),
        "",
    ]

    try:
        chapters = [
            c
            for c in db.list_chapters()
            if c.get("has_official")
        ]
        if args.from_chapter is not None:
            chapters = [c for c in chapters if (c.get("sort_order") or 0) >= args.from_chapter]
        if args.to_chapter is not None:
            chapters = [c for c in chapters if (c.get("sort_order") or 0) <= args.to_chapter]

        if not chapters:
            print("No Saved chapters to replay (has_official).", file=sys.stderr)
            return 1

        print(f"Replaying {len(chapters)} saved chapter(s)…")
        for c in chapters:
            title = c.get("title") or "Untitled"
            print(f"  · Ch {c.get('sort_order')}: {title}")

        if args.reset and not args.dry_run:
            print("\nResetting Continuity (empty notes + empty evolution)…")
            db.set_rolling_notes("")
            db.set_character_evolution(
                {
                    "as_of_chapter_id": None,
                    "as_of_sort_order": None,
                    "as_of_title": None,
                    "characters": {},
                }
            )
            report.append("Reset Continuity to empty before replay.\n")

        start = _snap(db)
        report.append(_fmt_block("Starting rolling notes", start["rolling_notes"]))
        report.append("### Starting evolution\n\n" + _fmt_evo(start["evolution"]) + "\n")

        failures = 0
        for c in chapters:
            label = f"Chapter {c.get('sort_order')}: {c.get('title') or 'Untitled'}"
            print(f"\n>>> Running continuity_update for {label}", flush=True)
            step = await _run_one_chapter(
                db, story_id=story_id, chapter=c, dry_run=args.dry_run
            )
            if not step["ok"]:
                failures += 1
                msg = f"FAILED: {step['error']}"
                print(msg)
                report.append(f"## {label}\n\n**{msg}**\n")
                continue

            _print_step(
                label + (" [dry-run]" if args.dry_run else " [applied]"),
                step["before"],
                step["after"],
                created=step["created"],
            )
            report.append(f"## {label}\n")
            if args.dry_run:
                report.append("_Dry-run — Continuity DB not modified._\n")
            report.append(
                _fmt_block("Rolling notes after this chapter", step["after"]["rolling_notes"])
            )
            report.append(
                "### Character evolution after this chapter\n\n"
                + _fmt_evo(step["after"]["evolution"])
                + "\n"
            )
            if step["created"]:
                report.append(
                    "### New cast created\n\n"
                    + "\n".join(f"- {n}" for n in step["created"])
                    + "\n"
                )
            # Persist per-chapter snapshot for diffing
            snap_file = out / f"after_ch{int(c.get('sort_order') or 0):02d}_{_safe(c.get('title') or '')}.md"
            snap_file.write_text(
                "\n".join(
                    [
                        f"# After {label}",
                        "",
                        _fmt_block("Rolling notes", step["after"]["rolling_notes"]),
                        "### Evolution\n",
                        _fmt_evo(step["after"]["evolution"]),
                        "",
                    ]
                ),
                encoding="utf-8",
            )

        final = _snap(db)
        report.append("---\n")
        report.append(_fmt_block("Final rolling notes", final["rolling_notes"]))
        report.append("### Final evolution\n\n" + _fmt_evo(final["evolution"]) + "\n")
        report_path.write_text("\n".join(report), encoding="utf-8")
        print(f"\nReport written to {report_path}")
        if failures:
            print(f"Finished with {failures} chapter failure(s).", file=sys.stderr)
            return 2
        print("Done.")
        return 0
    finally:
        try:
            db.close()
        except Exception:
            pass
        wipe_bytes(dek if isinstance(dek, bytearray) else None)


def main() -> int:
    p = argparse.ArgumentParser(description="Rebuild Continuity chapter-by-chapter via Ollama.")
    p.add_argument("--story-id", default=None, help="Story UUID (stem of .sqlite)")
    p.add_argument("--password", default=None, help="Story password (prefer STORY_PASSWORD env)")
    p.add_argument(
        "--reset",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Clear Continuity before replay (default: yes)",
    )
    p.add_argument(
        "--keep",
        action="store_true",
        help="Shortcut for --no-reset (keep existing Continuity)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Propose Continuity updates without Applying",
    )
    p.add_argument("--from-chapter", type=int, default=None, help="First sort_order to include")
    p.add_argument("--to-chapter", type=int, default=None, help="Last sort_order to include")
    p.add_argument("--out", default=None, help="Output directory for the markdown report")
    args = p.parse_args()
    if args.keep:
        args.reset = False
    return asyncio.run(async_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
