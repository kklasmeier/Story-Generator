#!/usr/bin/env python3
"""
Recover segment prose that Plan-beats Apply may have wiped.

Sources (best → weakest for "I wrote today"):
  1) Live AI log — write_segment / continue / revise responses (encrypted; survive beat deletes)
  2) Morning dated backup under backups/YYYY-MM-DD/ (only if prose existed before that stamp)
  3) Chapter Versions (only if you Saved / restored enough to checkpoint)

Does NOT modify the live story. Writes plaintext files under ./recovery_out/<story_id>/.

Usage (on the data host, usually .148):
  cd /home/pi/story_generator
  .venv/bin/python scripts/recover_lost_segments.py
  # or:
  STORY_ID=1530d3a8-… STORY_PASSWORD='…' .venv/bin/python scripts/recover_lost_segments.py
"""

from __future__ import annotations

import getpass
import os
import re
import sys
from datetime import datetime
from pathlib import Path

# Allow running from repo root without install.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.crypto.vault import unlock_data_key  # noqa: E402
from app.db.story import StoryDB  # noqa: E402
from app.services import chapters as chapter_svc  # noqa: E402

WRITE_JOBS = (
    "write_segment",
    "write_segment_continue",
    "write_segment_revise",
    "write_segment_review",
)


def _safe(name: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", name).strip("_")[:80] or "x"


def _open_story(sqlite_path: Path, story_id: str, password: str | None) -> StoryDB:
    vault = StoryDB.read_vault_for_unlock(sqlite_path)
    # Passwordless vaults unlock with an empty password (same as the app).
    if vault.get("passwordless"):
        password = ""
    dek = unlock_data_key(
        password or "",
        kdf_salt=vault["kdf_salt"],
        kdf_params_json=vault["kdf_params_json"],
        key_envelope=vault["key_envelope"],
    )
    return StoryDB.open_existing(sqlite_path, story_id, dek)


def _dump_ai_log(db: StoryDB, out: Path, *, limit: int = 200) -> int:
    rows = [
        r
        for r in db.list_ai_interactions(limit=limit)
        if r.get("ok") and r.get("job_type") in WRITE_JOBS
    ]
    dest = out / "from_ai_log"
    dest.mkdir(parents=True, exist_ok=True)
    index_lines = ["# Recovered draft responses from AI log", ""]
    for i, row in enumerate(rows, start=1):
        prose = (row.get("response") or "").strip()
        if not prose:
            continue
        stamp = (row.get("created_at") or "unknown").replace(":", "")
        job = row.get("job_type") or "write"
        chap = (row.get("chapter_id") or "nochap")[:8]
        fname = f"{i:03d}_{stamp}_{job}_ch{chap}.txt"
        (dest / fname).write_text(prose + "\n", encoding="utf-8")
        index_lines.append(
            f"- {fname}  ({row.get('created_at')})  job={job}  chars={len(prose)}"
        )
    (dest / "INDEX.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")
    return len(list(dest.glob("*.txt")))


def _dump_beats(db: StoryDB, out: Path, label: str) -> int:
    dest = out / label
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    index = [f"# Beats from {label}", ""]
    for ch in db.list_chapters():
        title = ch.get("title") or "Untitled"
        for b in db.list_beats(ch["id"]):
            prose = (b.get("prose") or "").strip()
            if not prose:
                continue
            n += 1
            blabel = b.get("label") or f"beat{b.get('sort_order')}"
            fname = (
                f"ch{ch['sort_order']:02d}_{_safe(title)}_"
                f"b{b['sort_order']:02d}_{_safe(blabel)}.txt"
            )
            (dest / fname).write_text(prose + "\n", encoding="utf-8")
            index.append(
                f"- {fname}  ({len(prose)} chars)  summary={(b.get('summary') or '')[:80]!r}"
            )
    (dest / "INDEX.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    return n


def _dump_versions(db: StoryDB, out: Path) -> int:
    dest = out / "from_chapter_versions"
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    index = ["# Chapter version checkpoints", ""]
    for ch in db.list_chapters():
        for v in chapter_svc.list_versions(db, ch["id"]):
            ver = chapter_svc.get_version(db, ch["id"], v["id"])
            prose = (ver.get("prose") or "").strip()
            if not prose:
                continue
            n += 1
            fname = (
                f"ch{ch['sort_order']:02d}_v{v.get('version_num')}_"
                f"{_safe(v.get('kind') or 'ver')}.txt"
            )
            (dest / fname).write_text(prose + "\n", encoding="utf-8")
            index.append(f"- {fname}  ({v.get('created_at')})  {len(prose)} chars")
    (dest / "INDEX.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    return n


def main() -> int:
    stories_dir = config.STORIES_DIR
    backups_root = Path(os.environ.get("STORY_BACKUP_DIR", str(ROOT / "backups")))
    story_id = (os.environ.get("STORY_ID") or "").strip()
    if not story_id:
        files = sorted(stories_dir.glob("*.sqlite"))
        if not files:
            print(f"No stories in {stories_dir}", file=sys.stderr)
            return 1
        print("Stories:")
        for i, p in enumerate(files, start=1):
            print(f"  {i}) {p.stem}  ({p.stat().st_size} bytes)")
        choice = input("Pick number (or paste story id): ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(files):
            story_id = files[int(choice) - 1].stem
        else:
            story_id = choice

    live = stories_dir / f"{story_id}.sqlite"
    if not live.is_file():
        print(f"Missing live DB: {live}", file=sys.stderr)
        return 1

    password = os.environ.get("STORY_PASSWORD")
    if password is None:
        password = getpass.getpass("Story password (blank if passwordless): ")

    out = Path(os.environ.get("RECOVERY_OUT", str(ROOT / "recovery_out" / story_id)))
    out.mkdir(parents=True, exist_ok=True)
    print(f"Writing recovery files to {out}")

    live_db = _open_story(live, story_id, password or None)
    try:
        n_ai = _dump_ai_log(live_db, out)
        n_live = _dump_beats(live_db, out, "from_live_beats")
        n_ver = _dump_versions(live_db, out)
    finally:
        live_db.close()

    # Newest dated backup that contains this story.
    n_bak = 0
    bak_used = None
    if backups_root.is_dir():
        stamps = sorted(
            [p for p in backups_root.iterdir() if p.is_dir() and re.match(r"\d{4}-\d{2}-\d{2}$", p.name)],
            reverse=True,
        )
        for stamp in stamps:
            cand = stamp / "stories" / f"{story_id}.sqlite"
            if cand.is_file():
                bak_used = cand
                break
    if bak_used:
        print(f"Opening backup {bak_used}")
        bak_db = _open_story(bak_used, story_id, password or None)
        try:
            n_bak = _dump_beats(bak_db, out, f"from_backup_{bak_used.parent.parent.name}")
        finally:
            bak_db.close()
    else:
        print("No dated backup found for this story (checked backups/YYYY-MM-DD/).")

    summary = out / "README.md"
    summary.write_text(
        "\n".join(
            [
                f"# Recovery dump — {story_id}",
                f"Generated: {datetime.now().isoformat(timespec='seconds')}",
                "",
                f"- AI log draft responses: **{n_ai}** files → `from_ai_log/`",
                f"- Live beats with prose now: **{n_live}** → `from_live_beats/`",
                f"- Chapter versions: **{n_ver}** → `from_chapter_versions/`",
                f"- Backup beats with prose: **{n_bak}**"
                + (f" → `from_backup_{bak_used.parent.parent.name}/`" if bak_used else ""),
                "",
                "## How to restore by hand",
                "1. Open the chapter → Write segments.",
                "2. Pick the matching beat (or re-add the beat label).",
                "3. Paste the recovered `.txt` into the segment field and save.",
                "",
                "AI log files are usually the best source if you drafted today after the morning backup.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(summary.read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
