"""Greenfield wipe of pre-segment (schema v1) story vaults."""

from __future__ import annotations

import shutil
from pathlib import Path

from app import config
from app.db.registry import Registry
from app.ops_log import ops_log


CUTOVER_MARKER = "schema_cutover_v2.done"


def cutover_marker_path() -> Path:
    return config.STORY_DATA_DIR / CUTOVER_MARKER


def wipe_pre_segment_stories(*, force: bool = False) -> dict:
    """
    On first run after SCHEMA_VERSION=2, delete all registry stories and vault files.
    Pre-cutover content is throwaway — no migration.
    """
    marker = cutover_marker_path()
    if marker.exists() and not force:
        return {"wiped": False, "reason": "already_done"}

    config.ensure_data_dirs()
    registry = Registry()
    rows = registry.list_stories(include_inactive=True)
    removed = 0
    for rec in rows:
        path = registry.absolute_db_path(rec)
        sidecar = path.with_suffix(".vault.json")
        try:
            if path.exists():
                path.unlink()
            if sidecar.exists():
                sidecar.unlink()
            removed += 1
        except OSError:
            pass

    # Clear registry table entirely
    with registry._connect() as conn:
        conn.execute("DELETE FROM stories")
        conn.commit()

    # Best-effort: remove orphan files under stories/
    stories_dir = config.STORIES_DIR
    if stories_dir.exists():
        for p in stories_dir.iterdir():
            if p.is_file() and (
                p.suffix == ".sqlite" or p.name.endswith(".vault.json")
            ):
                try:
                    p.unlink()
                except OSError:
                    pass

    marker.write_text(
        f"schema_version={config.SCHEMA_VERSION}\n",
        encoding="utf-8",
    )
    ops_log(
        event="cutover",
        msg="pre_segment_stories_wiped",
        ok=True,
        removed=removed,
    )
    return {"wiped": True, "removed": removed}
