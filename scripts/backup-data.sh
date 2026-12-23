#!/usr/bin/env bash
# Daily Story Builder data backup (registry + encrypted story vaults).
# Retains the newest STORY_BACKUP_KEEP dated copies (default 10).
set -euo pipefail

ROOT="${STORY_ROOT:-/home/pi/story_generator}"
DATA="${STORY_DATA_DIR:-$ROOT/data}"
DEST_ROOT="${STORY_BACKUP_DIR:-$ROOT/backups}"
KEEP="${STORY_BACKUP_KEEP:-10}"
STAMP="${STORY_BACKUP_STAMP:-$(date +%Y-%m-%d)}"
DEST="$DEST_ROOT/$STAMP"
LOG="$DEST_ROOT/backup.log"

mkdir -p "$DEST_ROOT"

if [[ ! -d "$DATA" ]]; then
  echo "$(date -Is) ERROR: data dir missing: $DATA" | tee -a "$LOG" >&2
  exit 1
fi

tmpdir="$DEST_ROOT/.tmp-$STAMP.$$"
rm -rf "$tmpdir"
mkdir -p "$tmpdir"

# Copy sealed blobs as-is (app registry + per-story SQLCipher + vault sidecars).
if command -v rsync >/dev/null 2>&1; then
  rsync -a --delete "$DATA/" "$tmpdir/"
else
  cp -a "$DATA/." "$tmpdir/"
fi

rm -rf "$DEST"
mv "$tmpdir" "$DEST"

# Prune older dated folders; keep newest $KEEP.
mapfile -t stamps < <(find "$DEST_ROOT" -mindepth 1 -maxdepth 1 -type d -name '????-??-??' -printf '%f\n' | sort -r)
if ((${#stamps[@]} > KEEP)); then
  for old in "${stamps[@]:KEEP}"; do
    rm -rf "$DEST_ROOT/$old"
  done
fi

bytes=$(du -sb "$DEST" 2>/dev/null | awk '{print $1}')
count=$(find "$DEST" -type f | wc -l)
kept=$(find "$DEST_ROOT" -mindepth 1 -maxdepth 1 -type d -name '????-??-??' | wc -l)
echo "$(date -Is) ok dest=$DEST files=$count bytes=$bytes retained=$kept keep=$KEEP" >> "$LOG"
