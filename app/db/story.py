"""Per-story SQLCipher database + encrypted field CRUD (segment workflow v2)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import sqlcipher3

from app import config
from app.crypto.envelopes import decrypt_field, encrypt_field
from app.crypto.vault import VaultMaterial, sqlcipher_key_pragma


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


CANON_ENC_FIELDS = (
    "working_title",
    "list_label",
    "logline",
    "tone",
)

CHARACTER_ENC_FIELDS = (
    "name",
    "nicknames",
    "role",
    "personality",
    "relationships",
)

CHAPTER_ENC_FIELDS = (
    "title",
    "purpose",
    "summary",
    "setup",  # writer chapter-setup brief (Plan beats → fuels AI beat proposals)
)

BEAT_ENC_FIELDS = (
    "label",
    "brief",
    "notes",
    "prose",
    "summary",
)


class StoryDB:
    def __init__(self, path: Path, dek: bytes | bytearray, story_id: str) -> None:
        self.path = path
        self.story_id = story_id
        self._dek = dek
        self._conn = self._open(path, dek)

    @staticmethod
    def _open(path: Path, dek: bytes | bytearray) -> sqlcipher3.Connection:
        conn = sqlcipher3.connect(str(path), check_same_thread=False)
        conn.execute(f"PRAGMA key = \"{sqlcipher_key_pragma(dek)}\"")
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        conn.row_factory = sqlcipher3.Row
        return conn

    @classmethod
    def create(
        cls, path: Path, story_id: str, material: VaultMaterial
    ) -> "StoryDB":
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise FileExistsError(str(path))
        db = cls(path, material.dek, story_id)
        db._init_schema(material)
        return db

    @classmethod
    def open_existing(
        cls, path: Path, story_id: str, dek: bytes | bytearray
    ) -> "StoryDB":
        if not path.exists():
            raise FileNotFoundError(str(path))
        db = cls(path, dek, story_id)
        ver = db.get_schema_version()
        if ver != config.SCHEMA_VERSION:
            db.close()
            raise RuntimeError(
                f"incompatible_schema:{ver}:expected:{config.SCHEMA_VERSION}"
            )
        db._ensure_beat_notes_column()
        db._ensure_chapter_setup_column()
        return db

    def _ensure_beat_notes_column(self) -> None:
        """Additive column for writer fine-point notes (not in write packs)."""
        cols = {
            r[1] for r in self._conn.execute("PRAGMA table_info(chapter_beats)").fetchall()
        }
        if "notes_enc" not in cols:
            self._conn.execute(
                "ALTER TABLE chapter_beats ADD COLUMN notes_enc BLOB"
            )
            self._conn.commit()

    def _ensure_chapter_setup_column(self) -> None:
        """Additive column for chapter setup brief on Plan beats."""
        cols = {
            r[1] for r in self._conn.execute("PRAGMA table_info(chapters)").fetchall()
        }
        if "setup_enc" not in cols:
            self._conn.execute(
                "ALTER TABLE chapters ADD COLUMN setup_enc BLOB"
            )
            self._conn.commit()

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass

    def get_schema_version(self) -> int:
        row = self._conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is None:
            return 0
        try:
            return int(row["value"])
        except (TypeError, ValueError):
            return 0

    def _enc(
        self,
        plaintext: str | None,
        table: str,
        column: str,
        row_id: str,
    ) -> bytes | None:
        if plaintext is None:
            return None
        return encrypt_field(
            self._dek,
            plaintext,
            story_id=self.story_id,
            table=table,
            column=column,
            row_id=row_id,
        )

    def _dec(
        self, blob: bytes | None, table: str, column: str, row_id: str
    ) -> str | None:
        return decrypt_field(
            self._dek,
            blob,
            story_id=self.story_id,
            table=table,
            column=column,
            row_id=row_id,
        )

    def _init_schema(self, material: VaultMaterial) -> None:
        c = self._conn
        c.executescript(
            """
            CREATE TABLE meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE vault (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                kdf_salt BLOB NOT NULL,
                kdf_params_json TEXT NOT NULL,
                key_envelope BLOB NOT NULL,
                crypto_version INTEGER NOT NULL
            );
            CREATE TABLE story_canon (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                working_title_enc BLOB,
                list_label_enc BLOB,
                logline_enc BLOB,
                tone_enc BLOB,
                rating TEXT,
                canon_saved_at TEXT,
                canon_snapshot_enc BLOB,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE characters (
                id TEXT PRIMARY KEY,
                sort_order INTEGER NOT NULL,
                name_enc BLOB,
                nicknames_enc BLOB,
                role_enc BLOB,
                personality_enc BLOB,
                relationships_enc BLOB,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE chapters (
                id TEXT PRIMARY KEY,
                sort_order INTEGER NOT NULL,
                title_enc BLOB,
                purpose_enc BLOB,
                summary_enc BLOB,
                setup_enc BLOB,
                has_official INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE chapter_beats (
                id TEXT PRIMARY KEY,
                chapter_id TEXT NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
                sort_order INTEGER NOT NULL,
                label_enc BLOB,
                brief_enc BLOB,
                notes_enc BLOB,
                prose_enc BLOB,
                summary_enc BLOB,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE chapter_official (
                chapter_id TEXT PRIMARY KEY REFERENCES chapters(id) ON DELETE CASCADE,
                prose_enc BLOB,
                saved_at TEXT NOT NULL,
                version_id TEXT
            );
            CREATE TABLE chapter_versions (
                id TEXT PRIMARY KEY,
                chapter_id TEXT NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
                version_num INTEGER NOT NULL,
                kind TEXT NOT NULL,
                prose_enc BLOB,
                created_at TEXT NOT NULL
            );
            CREATE TABLE continuity (
                story_id TEXT PRIMARY KEY,
                rolling_notes_enc BLOB,
                character_evolution_enc BLOB,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE chat_threads (
                id TEXT PRIMARY KEY,
                scope TEXT NOT NULL,
                chapter_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE chat_messages (
                id TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content_enc BLOB,
                created_at TEXT NOT NULL
            );
            CREATE TABLE ai_interactions (
                id TEXT PRIMARY KEY,
                thread_id TEXT,
                chapter_id TEXT,
                job_type TEXT NOT NULL,
                model TEXT,
                created_at TEXT NOT NULL,
                latency_ms INTEGER,
                ttft_ms INTEGER,
                prompt_tokens INTEGER,
                completion_tokens INTEGER,
                ok INTEGER NOT NULL,
                error_code TEXT,
                options_json TEXT,
                request_enc BLOB,
                response_enc BLOB
            );
            """
        )
        now = _utcnow()
        c.execute(
            "INSERT INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(config.SCHEMA_VERSION),),
        )
        c.execute(
            "INSERT INTO meta(key, value) VALUES ('story_id', ?)",
            (self.story_id,),
        )
        c.execute(
            """
            INSERT INTO vault(id, kdf_salt, kdf_params_json, key_envelope, crypto_version)
            VALUES (1, ?, ?, ?, ?)
            """,
            (
                material.kdf_salt,
                json.dumps(material.kdf_params),
                material.key_envelope,
                material.crypto_version,
            ),
        )
        c.execute(
            "INSERT INTO story_canon(id, updated_at) VALUES (1, ?)",
            (now,),
        )
        c.execute(
            "INSERT INTO continuity(story_id, updated_at) VALUES (?, ?)",
            (self.story_id, now),
        )
        c.commit()
        self._ensure_beat_notes_column()

    def read_vault_row(self) -> dict[str, Any]:
        row = self._conn.execute("SELECT * FROM vault WHERE id = 1").fetchone()
        if row is None:
            raise RuntimeError("vault missing")
        return dict(row)

    @staticmethod
    def read_vault_for_unlock(path: Path) -> dict[str, Any]:
        sidecar = path.with_suffix(".vault.json")
        if not sidecar.exists():
            raise FileNotFoundError(f"missing vault sidecar: {sidecar}")
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        return {
            "kdf_salt": bytes.fromhex(data["kdf_salt_hex"]),
            "kdf_params_json": json.dumps(data["kdf_params"]),
            "key_envelope": bytes.fromhex(data["key_envelope_hex"]),
            "crypto_version": data["crypto_version"],
            "passwordless": bool(data.get("passwordless", False)),
        }

    @staticmethod
    def write_vault_sidecar(
        path: Path, material: VaultMaterial, *, passwordless: bool = False
    ) -> None:
        sidecar = path.with_suffix(".vault.json")
        payload = {
            "kdf_salt_hex": material.kdf_salt.hex(),
            "kdf_params": material.kdf_params,
            "key_envelope_hex": material.key_envelope.hex(),
            "crypto_version": material.crypto_version,
            "passwordless": bool(passwordless),
        }
        sidecar.write_text(json.dumps(payload), encoding="utf-8")

    # --- Canon ---

    def get_canon(self) -> dict[str, Any]:
        row = self._conn.execute(
            "SELECT * FROM story_canon WHERE id = 1"
        ).fetchone()
        assert row is not None
        out: dict[str, Any] = {
            "rating": row["rating"],
            "canon_saved_at": row["canon_saved_at"],
            "updated_at": row["updated_at"],
        }
        for field in CANON_ENC_FIELDS:
            out[field] = self._dec(
                row[f"{field}_enc"], "story_canon", f"{field}_enc", "1"
            )
        return out

    def update_canon(self, patch: dict[str, Any]) -> dict[str, Any]:
        current = self.get_canon()
        allowed = (*CANON_ENC_FIELDS, "rating")
        merged = {**current, **{k: v for k, v in patch.items() if k in allowed}}
        now = _utcnow()
        cols = []
        vals: list[Any] = []
        for field in CANON_ENC_FIELDS:
            cols.append(f"{field}_enc = ?")
            vals.append(
                self._enc(merged.get(field), "story_canon", f"{field}_enc", "1")
            )
        cols.append("rating = ?")
        vals.append(merged.get("rating"))
        cols.append("updated_at = ?")
        vals.append(now)
        self._conn.execute(
            f"UPDATE story_canon SET {', '.join(cols)} WHERE id = 1",
            vals,
        )
        self._conn.commit()
        return self.get_canon()

    def save_canon_snapshot(self) -> dict[str, Any]:
        canon = self.get_canon()
        snapshot = json.dumps(
            {k: canon.get(k) for k in (*CANON_ENC_FIELDS, "rating")},
            ensure_ascii=False,
        )
        now = _utcnow()
        blob = self._enc(snapshot, "story_canon", "canon_snapshot_enc", "1")
        self._conn.execute(
            """
            UPDATE story_canon
            SET canon_snapshot_enc = ?, canon_saved_at = ?, updated_at = ?
            WHERE id = 1
            """,
            (blob, now, now),
        )
        self._conn.commit()
        return self.get_canon()

    def get_canon_snapshot(self) -> Optional[dict[str, Any]]:
        row = self._conn.execute(
            "SELECT canon_snapshot_enc FROM story_canon WHERE id = 1"
        ).fetchone()
        if not row or not row["canon_snapshot_enc"]:
            return None
        raw = self._dec(
            row["canon_snapshot_enc"], "story_canon", "canon_snapshot_enc", "1"
        )
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None

    # --- Characters ---

    def list_characters(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM characters ORDER BY sort_order ASC"
        ).fetchall()
        return [self._character_from_row(r) for r in rows]

    def get_character(self, character_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute(
            "SELECT * FROM characters WHERE id = ?", (character_id,)
        ).fetchone()
        if row is None:
            return None
        return self._character_from_row(row)

    def create_character(self, data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data or {}
        cid = str(uuid.uuid4())
        now = _utcnow()
        max_order = self._conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) FROM characters"
        ).fetchone()[0]
        sort_order = int(max_order) + 1
        enc = {
            f: self._enc(data.get(f), "characters", f"{f}_enc", cid)
            for f in CHARACTER_ENC_FIELDS
        }
        self._conn.execute(
            """
            INSERT INTO characters (
                id, sort_order, name_enc, nicknames_enc, role_enc,
                personality_enc, relationships_enc, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cid,
                sort_order,
                enc["name"],
                enc["nicknames"],
                enc["role"],
                enc["personality"],
                enc["relationships"],
                now,
                now,
            ),
        )
        self._conn.commit()
        return self.get_character(cid)  # type: ignore[return-value]

    def update_character(
        self, character_id: str, patch: dict[str, Any]
    ) -> Optional[dict[str, Any]]:
        current = self.get_character(character_id)
        if current is None:
            return None
        merged = {**current, **patch}
        now = _utcnow()
        enc = {
            f: self._enc(merged.get(f), "characters", f"{f}_enc", character_id)
            for f in CHARACTER_ENC_FIELDS
        }
        self._conn.execute(
            """
            UPDATE characters SET
                name_enc=?, nicknames_enc=?, role_enc=?,
                personality_enc=?, relationships_enc=?, updated_at=?
            WHERE id=?
            """,
            (
                enc["name"],
                enc["nicknames"],
                enc["role"],
                enc["personality"],
                enc["relationships"],
                now,
                character_id,
            ),
        )
        self._conn.commit()
        return self.get_character(character_id)

    def delete_character(self, character_id: str) -> bool:
        cur = self._conn.execute(
            "DELETE FROM characters WHERE id = ?", (character_id,)
        )
        self._conn.commit()
        return cur.rowcount > 0

    def _character_from_row(self, row: Any) -> dict[str, Any]:
        cid = row["id"]
        out: dict[str, Any] = {
            "id": cid,
            "sort_order": row["sort_order"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for field in CHARACTER_ENC_FIELDS:
            out[field] = self._dec(
                row[f"{field}_enc"], "characters", f"{field}_enc", cid
            )
        return out

    def find_character_id_by_name(self, name: str) -> Optional[str]:
        needle = (name or "").strip().lower()
        if not needle:
            return None
        for ch in self.list_characters():
            if (ch.get("name") or "").strip().lower() == needle:
                return ch["id"]
        return None

    # --- Chapters / outline ---

    def list_chapters(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM chapters ORDER BY sort_order ASC"
        ).fetchall()
        out = [self._chapter_from_row(r) for r in rows]
        for ch in out:
            ch["has_writing"] = self.chapter_has_writing(ch["id"])
        return out

    def get_chapter(self, chapter_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute(
            "SELECT * FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        if row is None:
            return None
        ch = self._chapter_from_row(row)
        ch["has_writing"] = self.chapter_has_writing(chapter_id)
        return ch

    def chapter_has_writing(self, chapter_id: str) -> bool:
        """True if Saved to Manuscript or any beat has segment prose."""
        row = self._conn.execute(
            "SELECT has_official FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        if row is None:
            return False
        if row["has_official"]:
            return True
        for beat in self.list_beats(chapter_id):
            if (beat.get("prose") or "").strip():
                return True
        return False

    def create_chapter(
        self, data: dict[str, Any] | None = None, *, after_sort: int | None = None
    ) -> dict[str, Any]:
        data = data or {}
        cid = str(uuid.uuid4())
        now = _utcnow()
        if after_sort is None:
            max_order = self._conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) FROM chapters"
            ).fetchone()[0]
            sort_order = int(max_order) + 1
        else:
            self._conn.execute(
                "UPDATE chapters SET sort_order = sort_order + 1 WHERE sort_order > ?",
                (after_sort,),
            )
            sort_order = after_sort + 1
        enc = {
            f: self._enc(data.get(f), "chapters", f"{f}_enc", cid)
            for f in CHAPTER_ENC_FIELDS
        }
        self._conn.execute(
            """
            INSERT INTO chapters (
                id, sort_order, title_enc, purpose_enc, summary_enc, setup_enc,
                has_official, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                cid,
                sort_order,
                enc["title"],
                enc["purpose"],
                enc["summary"],
                enc["setup"],
                now,
                now,
            ),
        )
        self._conn.commit()
        self._renumber_chapters()
        return self.get_chapter(cid)  # type: ignore[return-value]

    def update_chapter(
        self, chapter_id: str, patch: dict[str, Any]
    ) -> Optional[dict[str, Any]]:
        current = self.get_chapter(chapter_id)
        if current is None:
            return None
        merged = {**current, **patch}
        now = _utcnow()
        enc = {
            f: self._enc(merged.get(f), "chapters", f"{f}_enc", chapter_id)
            for f in CHAPTER_ENC_FIELDS
        }
        self._conn.execute(
            """
            UPDATE chapters SET
                title_enc=?, purpose_enc=?, summary_enc=?, setup_enc=?, updated_at=?
            WHERE id=?
            """,
            (
                enc["title"],
                enc["purpose"],
                enc["summary"],
                enc["setup"],
                now,
                chapter_id,
            ),
        )
        self._conn.commit()
        return self.get_chapter(chapter_id)

    def delete_chapter(self, chapter_id: str) -> bool:
        if self.get_chapter(chapter_id) is None:
            return False
        if self.chapter_has_writing(chapter_id):
            raise ValueError("chapter_has_writing")
        self._conn.execute(
            "DELETE FROM chat_messages WHERE thread_id IN "
            "(SELECT id FROM chat_threads WHERE chapter_id = ?)",
            (chapter_id,),
        )
        self._conn.execute(
            "DELETE FROM chat_threads WHERE chapter_id = ?", (chapter_id,)
        )
        for table in (
            "chapter_beats",
            "chapter_official",
            "chapter_versions",
        ):
            self._conn.execute(
                f"DELETE FROM {table} WHERE chapter_id = ?", (chapter_id,)
            )
        cur = self._conn.execute(
            "DELETE FROM chapters WHERE id = ?", (chapter_id,)
        )
        self._conn.commit()
        if cur.rowcount > 0:
            self._renumber_chapters()
            return True
        return False

    def reorder_chapters(self, ordered_ids: list[str]) -> list[dict[str, Any]]:
        for i, cid in enumerate(ordered_ids, start=1):
            self._conn.execute(
                "UPDATE chapters SET sort_order = ? WHERE id = ?", (i, cid)
            )
        self._conn.commit()
        return self.list_chapters()

    def _renumber_chapters(self) -> None:
        rows = self._conn.execute(
            "SELECT id FROM chapters ORDER BY sort_order ASC"
        ).fetchall()
        for i, row in enumerate(rows, start=1):
            self._conn.execute(
                "UPDATE chapters SET sort_order = ? WHERE id = ?",
                (i, row["id"]),
            )
        self._conn.commit()

    def _chapter_from_row(self, row: Any) -> dict[str, Any]:
        cid = row["id"]
        out: dict[str, Any] = {
            "id": cid,
            "sort_order": row["sort_order"],
            "has_official": bool(row["has_official"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for field in CHAPTER_ENC_FIELDS:
            key = f"{field}_enc"
            # Older DBs may lack setup_enc until migrate; treat missing as empty.
            try:
                blob = row[key]
            except (IndexError, KeyError):
                out[field] = ""
                continue
            out[field] = self._dec(blob, "chapters", key, cid)
        return out

    # --- Beats / segments ---

    def list_beats(self, chapter_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT * FROM chapter_beats
            WHERE chapter_id = ?
            ORDER BY sort_order ASC
            """,
            (chapter_id,),
        ).fetchall()
        return [self._beat_from_row(r) for r in rows]

    def get_beat(self, beat_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute(
            "SELECT * FROM chapter_beats WHERE id = ?", (beat_id,)
        ).fetchone()
        if row is None:
            return None
        return self._beat_from_row(row)

    def create_beat(
        self,
        chapter_id: str,
        data: dict[str, Any] | None = None,
        *,
        after_sort: int | None = None,
    ) -> dict[str, Any]:
        if self.get_chapter(chapter_id) is None:
            raise ValueError("chapter not found")
        data = data or {}
        bid = str(uuid.uuid4())
        now = _utcnow()
        if after_sort is None:
            max_order = self._conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) FROM chapter_beats WHERE chapter_id = ?",
                (chapter_id,),
            ).fetchone()[0]
            sort_order = int(max_order) + 1
        else:
            self._conn.execute(
                """
                UPDATE chapter_beats SET sort_order = sort_order + 1
                WHERE chapter_id = ? AND sort_order > ?
                """,
                (chapter_id, after_sort),
            )
            sort_order = after_sort + 1
        enc = {
            f: self._enc(data.get(f), "chapter_beats", f"{f}_enc", bid)
            for f in BEAT_ENC_FIELDS
        }
        self._conn.execute(
            """
            INSERT INTO chapter_beats (
                id, chapter_id, sort_order, label_enc, brief_enc, notes_enc,
                prose_enc, summary_enc, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                bid,
                chapter_id,
                sort_order,
                enc["label"],
                enc["brief"],
                enc["notes"],
                enc["prose"],
                enc["summary"],
                now,
                now,
            ),
        )
        self._conn.commit()
        self._renumber_beats(chapter_id)
        return self.get_beat(bid)  # type: ignore[return-value]

    def update_beat(
        self, beat_id: str, patch: dict[str, Any]
    ) -> Optional[dict[str, Any]]:
        current = self.get_beat(beat_id)
        if current is None:
            return None
        merged = {**current, **patch}
        now = _utcnow()
        enc = {
            f: self._enc(merged.get(f), "chapter_beats", f"{f}_enc", beat_id)
            for f in BEAT_ENC_FIELDS
        }
        self._conn.execute(
            """
            UPDATE chapter_beats SET
                label_enc=?, brief_enc=?, notes_enc=?, prose_enc=?, summary_enc=?, updated_at=?
            WHERE id=?
            """,
            (
                enc["label"],
                enc["brief"],
                enc["notes"],
                enc["prose"],
                enc["summary"],
                now,
                beat_id,
            ),
        )
        self._conn.commit()
        return self.get_beat(beat_id)

    def delete_beat(self, beat_id: str) -> bool:
        beat = self.get_beat(beat_id)
        if beat is None:
            return False
        chapter_id = beat["chapter_id"]
        cur = self._conn.execute(
            "DELETE FROM chapter_beats WHERE id = ?", (beat_id,)
        )
        self._conn.commit()
        if cur.rowcount > 0:
            self._renumber_beats(chapter_id)
            return True
        return False

    def reorder_beats(
        self, chapter_id: str, ordered_ids: list[str]
    ) -> list[dict[str, Any]]:
        for i, bid in enumerate(ordered_ids, start=1):
            self._conn.execute(
                """
                UPDATE chapter_beats SET sort_order = ?
                WHERE id = ? AND chapter_id = ?
                """,
                (i, bid, chapter_id),
            )
        self._conn.commit()
        return self.list_beats(chapter_id)

    @staticmethod
    def _beat_has_writing(beat: dict[str, Any] | None) -> bool:
        if not beat:
            return False
        return bool(
            (beat.get("prose") or "").strip() or (beat.get("summary") or "").strip()
        )

    def replace_beats(
        self, chapter_id: str, beats: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Apply an AI beat list.

        Never deletes beats that already have segment prose or a segment summary.
        Matches existing rows by beat_id, then label, then position — so "add more
        beats" without ids updates in place instead of wiping written segments.
        """
        if self.get_chapter(chapter_id) is None:
            raise ValueError("chapter not found")
        existing_list = self.list_beats(chapter_id)
        existing = {b["id"]: b for b in existing_list}
        unused: dict[str, dict[str, Any]] = dict(existing)
        now = _utcnow()

        def _claim(bid: str) -> dict[str, Any] | None:
            return unused.pop(bid, None)

        # Resolve each AI row → existing id (or None = insert).
        resolved: list[tuple[dict[str, Any], str | None]] = []
        for i, item in enumerate(beats):
            bid = (item.get("beat_id") or item.get("id") or "").strip() or None
            if bid and bid in unused:
                _claim(bid)
                resolved.append((item, bid))
                continue
            label_key = (item.get("label") or "").strip().casefold()
            matched: str | None = None
            if label_key:
                for eid, eb in unused.items():
                    if (eb.get("label") or "").strip().casefold() == label_key:
                        matched = eid
                        break
            if matched:
                _claim(matched)
                resolved.append((item, matched))
                continue
            # Positional fallback: only claim EMPTY slots (never remap a written beat
            # just because it shares an index with a newly proposed row).
            if i < len(existing_list):
                cand = existing_list[i]["id"]
                if cand in unused and not self._beat_has_writing(unused[cand]):
                    _claim(cand)
                    resolved.append((item, cand))
                    continue
            resolved.append((item, None))

        # Written beats the AI omitted — keep them (append after AI order).
        orphans = [
            b for b in existing_list
            if b["id"] in unused and self._beat_has_writing(b)
        ]
        # Empty unused beats may be removed.
        for bid, prev in list(unused.items()):
            if self._beat_has_writing(prev):
                continue
            self._conn.execute("DELETE FROM chapter_beats WHERE id = ?", (bid,))
            unused.pop(bid, None)

        sort_i = 0

        def _write_update(bid: str, item: dict[str, Any], prev: dict[str, Any], order: int) -> None:
            label = item.get("label") if item.get("label") is not None else prev.get("label")
            brief = item.get("brief") if item.get("brief") is not None else prev.get("brief")
            # Never let Apply clear prose/summary; notes only if explicitly sent.
            prose = item["prose"] if "prose" in item else prev.get("prose")
            summary = item["summary"] if "summary" in item else prev.get("summary")
            notes_val = item["notes"] if "notes" in item else prev.get("notes")
            enc = {
                "label": self._enc(label or "", "chapter_beats", "label_enc", bid),
                "brief": self._enc(brief or "", "chapter_beats", "brief_enc", bid),
                "notes": self._enc(notes_val or "", "chapter_beats", "notes_enc", bid),
                "prose": self._enc(prose or "", "chapter_beats", "prose_enc", bid),
                "summary": self._enc(summary or "", "chapter_beats", "summary_enc", bid),
            }
            self._conn.execute(
                """
                UPDATE chapter_beats SET
                    sort_order=?, label_enc=?, brief_enc=?, notes_enc=?,
                    prose_enc=?, summary_enc=?, updated_at=?
                WHERE id=?
                """,
                (
                    order,
                    enc["label"],
                    enc["brief"],
                    enc["notes"],
                    enc["prose"],
                    enc["summary"],
                    now,
                    bid,
                ),
            )

        for item, bid in resolved:
            sort_i += 1
            if bid and bid in existing:
                _write_update(bid, item, existing[bid], sort_i)
            else:
                new_id = str(uuid.uuid4())
                label = item.get("label") or ""
                brief = item.get("brief") or ""
                notes = item.get("notes") or ""
                enc = {
                    f: self._enc(item.get(f) or "", "chapter_beats", f"{f}_enc", new_id)
                    for f in BEAT_ENC_FIELDS
                }
                enc["label"] = self._enc(label, "chapter_beats", "label_enc", new_id)
                enc["brief"] = self._enc(brief, "chapter_beats", "brief_enc", new_id)
                enc["notes"] = self._enc(notes, "chapter_beats", "notes_enc", new_id)
                self._conn.execute(
                    """
                    INSERT INTO chapter_beats (
                        id, chapter_id, sort_order, label_enc, brief_enc, notes_enc,
                        prose_enc, summary_enc, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id,
                        chapter_id,
                        sort_i,
                        enc["label"],
                        enc["brief"],
                        enc["notes"],
                        enc["prose"],
                        enc["summary"],
                        now,
                        now,
                    ),
                )

        for prev in orphans:
            sort_i += 1
            self._conn.execute(
                "UPDATE chapter_beats SET sort_order = ?, updated_at = ? WHERE id = ?",
                (sort_i, now, prev["id"]),
            )

        self._conn.commit()
        return self.list_beats(chapter_id)

    def _renumber_beats(self, chapter_id: str) -> None:
        rows = self._conn.execute(
            """
            SELECT id FROM chapter_beats
            WHERE chapter_id = ?
            ORDER BY sort_order ASC
            """,
            (chapter_id,),
        ).fetchall()
        for i, row in enumerate(rows, start=1):
            self._conn.execute(
                "UPDATE chapter_beats SET sort_order = ? WHERE id = ?",
                (i, row["id"]),
            )
        self._conn.commit()

    def _beat_from_row(self, row: Any) -> dict[str, Any]:
        bid = row["id"]
        out: dict[str, Any] = {
            "id": bid,
            "chapter_id": row["chapter_id"],
            "sort_order": row["sort_order"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        keys = set(row.keys()) if hasattr(row, "keys") else set()
        for field in BEAT_ENC_FIELDS:
            col = f"{field}_enc"
            if keys and col not in keys:
                out[field] = ""
                continue
            out[field] = self._dec(
                row[col], "chapter_beats", col, bid
            )
        return out

    def assemble_working_prose(self, chapter_id: str) -> str:
        parts = []
        for beat in self.list_beats(chapter_id):
            prose = (beat.get("prose") or "").strip()
            if prose:
                parts.append(prose)
        return "\n\n".join(parts)

    def prior_segment_summaries(
        self, chapter_id: str, before_beat_id: str
    ) -> list[dict[str, Any]]:
        """Summaries for beats before the given beat (reading order)."""
        out = []
        for beat in self.list_beats(chapter_id):
            if beat["id"] == before_beat_id:
                break
            out.append(
                {
                    "sort_order": beat["sort_order"],
                    "label": beat.get("label") or "",
                    "summary": beat.get("summary") or "",
                }
            )
        return out

    # --- Official / continuity ---

    def get_official_prose(self, chapter_id: str) -> Optional[str]:
        row = self._conn.execute(
            "SELECT prose_enc FROM chapter_official WHERE chapter_id = ?",
            (chapter_id,),
        ).fetchone()
        if row is None:
            return None
        return self._dec(row["prose_enc"], "chapter_official", "prose_enc", chapter_id)

    def get_rolling_notes(self) -> Optional[str]:
        row = self._conn.execute(
            "SELECT rolling_notes_enc FROM continuity WHERE story_id = ?",
            (self.story_id,),
        ).fetchone()
        if row is None:
            return None
        return self._dec(
            row["rolling_notes_enc"], "continuity", "rolling_notes_enc", self.story_id
        )

    def set_rolling_notes(self, notes: str) -> dict[str, Any]:
        now = _utcnow()
        blob = self._enc(notes, "continuity", "rolling_notes_enc", self.story_id)
        self._conn.execute(
            """
            UPDATE continuity SET rolling_notes_enc = ?, updated_at = ?
            WHERE story_id = ?
            """,
            (blob, now, self.story_id),
        )
        self._conn.commit()
        return {"rolling_notes": notes, "updated_at": now}

    def get_character_evolution(self) -> dict[str, Any]:
        row = self._conn.execute(
            "SELECT character_evolution_enc, updated_at FROM continuity WHERE story_id = ?",
            (self.story_id,),
        ).fetchone()
        empty = {
            "as_of_chapter_id": None,
            "as_of_sort_order": None,
            "as_of_title": None,
            "characters": {},
            "updated_at": row["updated_at"] if row else None,
        }
        if row is None or not row["character_evolution_enc"]:
            return empty
        raw = self._dec(
            row["character_evolution_enc"],
            "continuity",
            "character_evolution_enc",
            self.story_id,
        )
        if not raw:
            return empty
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                return empty
            chars = data.get("characters") or {}
            if not isinstance(chars, dict):
                chars = {}
            return {
                "as_of_chapter_id": data.get("as_of_chapter_id"),
                "as_of_sort_order": data.get("as_of_sort_order"),
                "as_of_title": data.get("as_of_title"),
                "characters": {str(k): str(v) if v is not None else "" for k, v in chars.items()},
                "updated_at": row["updated_at"],
            }
        except json.JSONDecodeError:
            return empty

    def set_character_evolution(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = _utcnow()
        clean = {
            "as_of_chapter_id": payload.get("as_of_chapter_id"),
            "as_of_sort_order": payload.get("as_of_sort_order"),
            "as_of_title": payload.get("as_of_title"),
            "characters": payload.get("characters") or {},
        }
        blob = self._enc(
            json.dumps(clean, ensure_ascii=False),
            "continuity",
            "character_evolution_enc",
            self.story_id,
        )
        self._conn.execute(
            """
            UPDATE continuity SET character_evolution_enc = ?, updated_at = ?
            WHERE story_id = ?
            """,
            (blob, now, self.story_id),
        )
        self._conn.commit()
        return self.get_character_evolution()

    def get_continuity(self) -> dict[str, Any]:
        return {
            "rolling_notes": self.get_rolling_notes() or "",
            "character_evolution": self.get_character_evolution(),
        }

    # Compatibility aliases used during cutover by older call sites
    def get_chapter_summary(self, chapter_id: str) -> Optional[str]:
        ch = self.get_chapter(chapter_id)
        return (ch or {}).get("summary")

    def set_chapter_summary(self, chapter_id: str, summary: str) -> dict[str, Any]:
        result = self.update_chapter(chapter_id, {"summary": summary})
        return {
            "chapter_id": chapter_id,
            "summary": summary,
            "updated_at": (result or {}).get("updated_at"),
        }


    # --- Chat threads / messages ---

    def get_or_create_thread(
        self, scope: str, chapter_id: str | None = None
    ) -> dict[str, Any]:
        if scope == "chapter":
            if not chapter_id:
                raise ValueError("chapter_id required for chapter scope")
            row = self._conn.execute(
                """
                SELECT * FROM chat_threads
                WHERE scope = ? AND chapter_id = ?
                """,
                (scope, chapter_id),
            ).fetchone()
        else:
            row = self._conn.execute(
                """
                SELECT * FROM chat_threads
                WHERE scope = ? AND chapter_id IS NULL
                """,
                (scope,),
            ).fetchone()
        if row:
            return dict(row)
        tid = str(uuid.uuid4())
        now = _utcnow()
        self._conn.execute(
            """
            INSERT INTO chat_threads(id, scope, chapter_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (tid, scope, chapter_id if scope == "chapter" else None, now, now),
        )
        self._conn.commit()
        return {
            "id": tid,
            "scope": scope,
            "chapter_id": chapter_id if scope == "chapter" else None,
            "created_at": now,
            "updated_at": now,
        }

    def list_messages(self, thread_id: str, limit: int = 12) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT * FROM chat_messages
            WHERE thread_id = ?
            ORDER BY created_at ASC
            """,
            (thread_id,),
        ).fetchall()
        # keep last `limit`
        rows = rows[-limit:] if limit else rows
        out = []
        for row in rows:
            mid = row["id"]
            out.append(
                {
                    "id": mid,
                    "thread_id": thread_id,
                    "role": row["role"],
                    "content": self._dec(
                        row["content_enc"], "chat_messages", "content_enc", mid
                    )
                    or "",
                    "created_at": row["created_at"],
                }
            )
        return out

    def add_message(self, thread_id: str, role: str, content: str) -> dict[str, Any]:
        mid = str(uuid.uuid4())
        now = _utcnow()
        blob = self._enc(content, "chat_messages", "content_enc", mid)
        self._conn.execute(
            """
            INSERT INTO chat_messages(id, thread_id, role, content_enc, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (mid, thread_id, role, blob, now),
        )
        self._conn.execute(
            "UPDATE chat_threads SET updated_at = ? WHERE id = ?",
            (now, thread_id),
        )
        self._conn.commit()
        return {
            "id": mid,
            "thread_id": thread_id,
            "role": role,
            "content": content,
            "created_at": now,
        }

    def clear_messages(self, thread_id: str) -> int:
        cur = self._conn.execute(
            "DELETE FROM chat_messages WHERE thread_id = ?", (thread_id,)
        )
        self._conn.execute(
            "UPDATE chat_threads SET updated_at = ? WHERE id = ?",
            (_utcnow(), thread_id),
        )
        self._conn.commit()
        return int(cur.rowcount)

    def handoff_chat(
        self,
        *,
        from_scope: str,
        to_scope: str,
        from_chapter_id: str | None = None,
        to_chapter_id: str | None = None,
        limit: int = 24,
    ) -> dict[str, Any]:
        """
        Seed target thread with a carry-forward note + recent source messages.
        Keeps §7 pack isolation (each job still only uses THIS thread's history).
        """
        src = self.get_or_create_thread(from_scope, from_chapter_id)
        dst = self.get_or_create_thread(to_scope, to_chapter_id)
        existing = self.list_messages(dst["id"], limit=1)
        if existing:
            return {
                "seeded": False,
                "reason": "target_not_empty",
                "thread": dst,
                "messages": self.list_messages(dst["id"], limit=50),
            }
        src_msgs = self.list_messages(src["id"], limit=limit)
        if not src_msgs:
            return {
                "seeded": False,
                "reason": "source_empty",
                "thread": dst,
                "messages": [],
            }
        lines = []
        for m in src_msgs:
            who = "You" if m["role"] == "user" else "AI"
            lines.append(f"{who}: {m['content']}")
        transcript = "\n\n".join(lines)
        header = (
            f"(Carried forward from {from_scope}.)\n"
            f"Use this prior conversation as context for {to_scope}. "
            f"Do not re-ask what is already decided unless clarifying.\n\n"
            f"---\n{transcript}\n---"
        )
        self.add_message(dst["id"], "user", header)
        self.add_message(
            dst["id"],
            "assistant",
            f"Got it — I’ll continue from your {from_scope} discussion into {to_scope}.",
        )
        return {
            "seeded": True,
            "thread": dst,
            "messages": self.list_messages(dst["id"], limit=50),
        }

    # --- AI interactions ---

    def record_ai_interaction(
        self,
        *,
        job_type: str,
        model: str,
        request_payload: str,
        response_text: str,
        ok: bool,
        thread_id: str | None = None,
        chapter_id: str | None = None,
        latency_ms: int | None = None,
        ttft_ms: int | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        error_code: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> str:
        iid = str(uuid.uuid4())
        now = _utcnow()
        req = self._enc(request_payload, "ai_interactions", "request_enc", iid)
        resp = self._enc(response_text, "ai_interactions", "response_enc", iid)
        self._conn.execute(
            """
            INSERT INTO ai_interactions (
                id, thread_id, chapter_id, job_type, model, created_at,
                latency_ms, ttft_ms, prompt_tokens, completion_tokens,
                ok, error_code, options_json, request_enc, response_enc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                iid,
                thread_id,
                chapter_id,
                job_type,
                model,
                now,
                latency_ms,
                ttft_ms,
                prompt_tokens,
                completion_tokens,
                1 if ok else 0,
                error_code,
                json.dumps(options or {}),
                req,
                resp,
            ),
        )
        self._conn.commit()
        return iid

    def list_ai_interactions(
        self, *, thread_id: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        if thread_id:
            rows = self._conn.execute(
                """
                SELECT * FROM ai_interactions
                WHERE thread_id = ?
                ORDER BY created_at DESC LIMIT ?
                """,
                (thread_id, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT * FROM ai_interactions
                ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        out = []
        for row in rows:
            iid = row["id"]
            out.append(
                {
                    "id": iid,
                    "thread_id": row["thread_id"],
                    "chapter_id": row["chapter_id"],
                    "job_type": row["job_type"],
                    "model": row["model"],
                    "created_at": row["created_at"],
                    "latency_ms": row["latency_ms"],
                    "ttft_ms": row["ttft_ms"],
                    "prompt_tokens": row["prompt_tokens"],
                    "completion_tokens": row["completion_tokens"],
                    "ok": bool(row["ok"]),
                    "error_code": row["error_code"],
                    "options_json": row["options_json"],
                    "request": self._dec(
                        row["request_enc"], "ai_interactions", "request_enc", iid
                    ),
                    "response": self._dec(
                        row["response_enc"], "ai_interactions", "response_enc", iid
                    ),
                }
            )
        return out

    def record_stub_ai_interaction(
        self, *, job_type: str, request_text: str, response_text: str
    ) -> str:
        return self.record_ai_interaction(
            job_type=job_type,
            model="stub",
            request_payload=request_text,
            response_text=response_text,
            ok=True,
            latency_ms=1,
        )
