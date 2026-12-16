"""Per-story SQLCipher database + encrypted field CRUD."""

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
    "genre",
    "tone",
    "pov",
    "setting",
    "must_haves",
    "hard_nos",
    "themes",
    "ending_intention",
    "comps",
    "style_notes",
    "style_rules",
)

CHARACTER_ENC_FIELDS = (
    "name",
    "role",
    "goal",
    "pressure",
    "voice",
    "whos_who",
    "appearance",
    "secret",
    "arc",
    "relationships",
)

CHAPTER_ENC_FIELDS = (
    "title",
    "pov_name",
    "purpose",
    "turn",
    "hook",
    "subplot_tags",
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
        # Fail closed if wrong key / corrupt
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
        return cls(path, dek, story_id)

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass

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
                genre_enc BLOB,
                tone_enc BLOB,
                pov_enc BLOB,
                tense TEXT,
                rating TEXT,
                setting_enc BLOB,
                must_haves_enc BLOB,
                hard_nos_enc BLOB,
                themes_enc BLOB,
                ending_intention_enc BLOB,
                comps_enc BLOB,
                style_notes_enc BLOB,
                style_rules_enc BLOB,
                canon_saved_at TEXT,
                canon_snapshot_enc BLOB,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE characters (
                id TEXT PRIMARY KEY,
                sort_order INTEGER NOT NULL,
                name_enc BLOB,
                role_enc BLOB,
                goal_enc BLOB,
                pressure_enc BLOB,
                voice_enc BLOB,
                pov_eligible INTEGER NOT NULL DEFAULT 0,
                whos_who_enc BLOB,
                appearance_enc BLOB,
                secret_enc BLOB,
                arc_enc BLOB,
                relationships_enc BLOB,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE chapters (
                id TEXT PRIMARY KEY,
                sort_order INTEGER NOT NULL,
                title_enc BLOB,
                pov_name_enc BLOB,
                purpose_enc BLOB,
                turn_enc BLOB,
                hook_enc BLOB,
                subplot_tags_enc BLOB,
                has_official INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE chapter_scene (
                chapter_id TEXT PRIMARY KEY REFERENCES chapters(id) ON DELETE CASCADE,
                place_enc BLOB,
                goal_enc BLOB,
                obstacle_enc BLOB,
                pov_enc BLOB,
                time_enc BLOB,
                beats_enc BLOB,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE chapter_draft (
                chapter_id TEXT PRIMARY KEY REFERENCES chapters(id) ON DELETE CASCADE,
                prose_enc BLOB,
                updated_at TEXT NOT NULL,
                word_count INTEGER NOT NULL DEFAULT 0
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
                updated_at TEXT NOT NULL
            );
            CREATE TABLE chapter_summaries (
                chapter_id TEXT PRIMARY KEY REFERENCES chapters(id) ON DELETE CASCADE,
                summary_enc BLOB,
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
            """
            INSERT INTO story_canon(id, updated_at) VALUES (1, ?)
            """,
            (now,),
        )
        c.execute(
            """
            INSERT INTO continuity(story_id, updated_at) VALUES (?, ?)
            """,
            (self.story_id, now),
        )
        c.commit()

    def read_vault_row(self) -> dict[str, Any]:
        row = self._conn.execute("SELECT * FROM vault WHERE id = 1").fetchone()
        if row is None:
            raise RuntimeError("vault missing")
        return dict(row)

    @staticmethod
    def read_vault_for_unlock(path: Path) -> dict[str, Any]:
        """
        Open with a throwaway key attempt is wrong — vault params must be readable
        before DEK unwrap. We store vault inside SQLCipher, so we need password
        first to open… Chicken-and-egg.

        Resolution: store a small plaintext sidecar OR open SQLCipher with a
        password-derived key directly.

        Phase-1 approach: SQLCipher key = DEK; vault row holds salt/params/envelope.
        To unlock we need salt/params without DEK → sidecar file next to DB.
        """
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
            "tense": row["tense"],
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
        merged = {**current, **{k: v for k, v in patch.items() if k in (
            *CANON_ENC_FIELDS, "tense", "rating"
        )}}
        now = _utcnow()
        cols = []
        vals: list[Any] = []
        for field in CANON_ENC_FIELDS:
            cols.append(f"{field}_enc = ?")
            vals.append(
                self._enc(merged.get(field), "story_canon", f"{field}_enc", "1")
            )
        cols.append("tense = ?")
        vals.append(merged.get("tense"))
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
            {k: canon.get(k) for k in (*CANON_ENC_FIELDS, "tense", "rating")},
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
                id, sort_order, name_enc, role_enc, goal_enc, pressure_enc,
                voice_enc, pov_eligible, whos_who_enc, appearance_enc,
                secret_enc, arc_enc, relationships_enc, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cid,
                sort_order,
                enc["name"],
                enc["role"],
                enc["goal"],
                enc["pressure"],
                enc["voice"],
                1 if data.get("pov_eligible") else 0,
                enc["whos_who"],
                enc["appearance"],
                enc["secret"],
                enc["arc"],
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
                name_enc=?, role_enc=?, goal_enc=?, pressure_enc=?,
                voice_enc=?, pov_eligible=?, whos_who_enc=?, appearance_enc=?,
                secret_enc=?, arc_enc=?, relationships_enc=?, updated_at=?
            WHERE id=?
            """,
            (
                enc["name"],
                enc["role"],
                enc["goal"],
                enc["pressure"],
                enc["voice"],
                1 if merged.get("pov_eligible") else 0,
                enc["whos_who"],
                enc["appearance"],
                enc["secret"],
                enc["arc"],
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
            "pov_eligible": bool(row["pov_eligible"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for field in CHARACTER_ENC_FIELDS:
            out[field] = self._dec(
                row[f"{field}_enc"], "characters", f"{field}_enc", cid
            )
        return out

    # --- Chapters / outline ---

    def list_chapters(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM chapters ORDER BY sort_order ASC"
        ).fetchall()
        return [self._chapter_from_row(r) for r in rows]

    def get_chapter(self, chapter_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute(
            "SELECT * FROM chapters WHERE id = ?", (chapter_id,)
        ).fetchone()
        if row is None:
            return None
        return self._chapter_from_row(row)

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
            # Insert after after_sort: shift following chapters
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
                id, sort_order, title_enc, pov_name_enc, purpose_enc,
                turn_enc, hook_enc, subplot_tags_enc, has_official,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                cid,
                sort_order,
                enc["title"],
                enc["pov_name"],
                enc["purpose"],
                enc["turn"],
                enc["hook"],
                enc["subplot_tags"],
                now,
                now,
            ),
        )
        self._conn.execute(
            "INSERT INTO chapter_scene(chapter_id, updated_at) VALUES (?, ?)",
            (cid, now),
        )
        self._conn.execute(
            """
            INSERT INTO chapter_draft(chapter_id, updated_at, word_count)
            VALUES (?, ?, 0)
            """,
            (cid, now),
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
                title_enc=?, pov_name_enc=?, purpose_enc=?, turn_enc=?,
                hook_enc=?, subplot_tags_enc=?, updated_at=?
            WHERE id=?
            """,
            (
                enc["title"],
                enc["pov_name"],
                enc["purpose"],
                enc["turn"],
                enc["hook"],
                enc["subplot_tags"],
                now,
                chapter_id,
            ),
        )
        self._conn.commit()
        return self.get_chapter(chapter_id)

    def delete_chapter(self, chapter_id: str) -> bool:
        # Explicit cascade (SQLCipher may not enforce FK without PRAGMA)
        self._conn.execute(
            "DELETE FROM chat_messages WHERE thread_id IN "
            "(SELECT id FROM chat_threads WHERE chapter_id = ?)",
            (chapter_id,),
        )
        self._conn.execute(
            "DELETE FROM chat_threads WHERE chapter_id = ?", (chapter_id,)
        )
        for table in (
            "chapter_scene",
            "chapter_draft",
            "chapter_official",
            "chapter_versions",
            "chapter_summaries",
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
            out[field] = self._dec(
                row[f"{field}_enc"], "chapters", f"{field}_enc", cid
            )
        return out

    # --- Canon snapshot ---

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

    def find_character_id_by_name(self, name: str) -> Optional[str]:
        needle = (name or "").strip().lower()
        if not needle:
            return None
        for ch in self.list_characters():
            if (ch.get("name") or "").strip().lower() == needle:
                return ch["id"]
        return None

    # --- Scene / draft / official / continuity ---

    def get_scene(self, chapter_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute(
            "SELECT * FROM chapter_scene WHERE chapter_id = ?", (chapter_id,)
        ).fetchone()
        if row is None:
            return None
        out = {"chapter_id": chapter_id, "updated_at": row["updated_at"]}
        for field in ("place", "goal", "obstacle", "pov", "time", "beats"):
            out[field] = self._dec(
                row[f"{field}_enc"], "chapter_scene", f"{field}_enc", chapter_id
            )
        return out

    def update_scene(
        self, chapter_id: str, patch: dict[str, Any]
    ) -> Optional[dict[str, Any]]:
        current = self.get_scene(chapter_id)
        if current is None:
            return None
        merged = {**current, **patch}
        now = _utcnow()
        self._conn.execute(
            """
            UPDATE chapter_scene SET
                place_enc=?, goal_enc=?, obstacle_enc=?, pov_enc=?,
                time_enc=?, beats_enc=?, updated_at=?
            WHERE chapter_id=?
            """,
            (
                self._enc(merged.get("place"), "chapter_scene", "place_enc", chapter_id),
                self._enc(merged.get("goal"), "chapter_scene", "goal_enc", chapter_id),
                self._enc(
                    merged.get("obstacle"), "chapter_scene", "obstacle_enc", chapter_id
                ),
                self._enc(merged.get("pov"), "chapter_scene", "pov_enc", chapter_id),
                self._enc(merged.get("time"), "chapter_scene", "time_enc", chapter_id),
                self._enc(merged.get("beats"), "chapter_scene", "beats_enc", chapter_id),
                now,
                chapter_id,
            ),
        )
        self._conn.commit()
        return self.get_scene(chapter_id)

    def get_draft(self, chapter_id: str) -> Optional[str]:
        row = self._conn.execute(
            "SELECT prose_enc FROM chapter_draft WHERE chapter_id = ?",
            (chapter_id,),
        ).fetchone()
        if row is None:
            return None
        return self._dec(row["prose_enc"], "chapter_draft", "prose_enc", chapter_id)

    def set_draft(self, chapter_id: str, prose: str) -> dict[str, Any]:
        now = _utcnow()
        words = len((prose or "").split())
        blob = self._enc(prose, "chapter_draft", "prose_enc", chapter_id)
        self._conn.execute(
            """
            INSERT INTO chapter_draft(chapter_id, prose_enc, updated_at, word_count)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chapter_id) DO UPDATE SET
                prose_enc=excluded.prose_enc,
                updated_at=excluded.updated_at,
                word_count=excluded.word_count
            """,
            (chapter_id, blob, now, words),
        )
        self._conn.commit()
        return {"chapter_id": chapter_id, "word_count": words, "updated_at": now}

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

    def get_chapter_summary(self, chapter_id: str) -> Optional[str]:
        row = self._conn.execute(
            "SELECT summary_enc FROM chapter_summaries WHERE chapter_id = ?",
            (chapter_id,),
        ).fetchone()
        if row is None:
            return None
        return self._dec(
            row["summary_enc"], "chapter_summaries", "summary_enc", chapter_id
        )

    def set_chapter_summary(self, chapter_id: str, summary: str) -> dict[str, Any]:
        now = _utcnow()
        blob = self._enc(summary, "chapter_summaries", "summary_enc", chapter_id)
        self._conn.execute(
            """
            INSERT INTO chapter_summaries(chapter_id, summary_enc, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(chapter_id) DO UPDATE SET
                summary_enc=excluded.summary_enc,
                updated_at=excluded.updated_at
            """,
            (chapter_id, blob, now),
        )
        self._conn.commit()
        return {"chapter_id": chapter_id, "summary": summary, "updated_at": now}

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
