"""Story lifecycle: create, unlock, lock, soft-delete."""

from __future__ import annotations

import uuid
from typing import Any

from app import config
from app.crypto.envelopes import wipe_bytes
from app.crypto.vault import create_vault_material, unlock_data_key
from app.db.registry import Registry, StoryRecord
from app.db.story import (
    CANON_ENC_FIELDS,
    CHAPTER_ENC_FIELDS,
    CHARACTER_ENC_FIELDS,
    StoryDB,
)
from app.ops_log import ops_log
from app.services import chapters as chapter_svc
from app.services.sessions import Session, store


class AuthError(Exception):
    """Wrong password or locked session."""


class NotFoundError(Exception):
    pass


class ValidationError(Exception):
    pass


class StoryService:
    def __init__(self, registry: Registry | None = None) -> None:
        self.registry = registry or Registry()

    def list_stories(self, *, include_inactive: bool = False) -> list[dict[str, Any]]:
        rows = self.registry.list_stories(include_inactive=include_inactive)
        out = []
        for r in rows:
            out.append(
                {
                    "id": r.story_id,
                    "created_at": r.created_at,
                    "updated_at": r.updated_at,
                    "active": r.active,
                    "unlocked": store.is_unlocked(r.story_id),
                    "display_label": self._display_label(r),
                    "list_label": (r.list_label or "").strip() or None,
                    "passwordless": bool(r.passwordless),
                }
            )
        return out

    @staticmethod
    def _display_label(r: StoryRecord) -> str:
        # Plaintext registry list_label only — never the encrypted working title.
        label = (r.list_label or "").strip()
        if label:
            return label
        if r.passwordless:
            return "Untitled story"
        return "Locked story"

    def set_list_label(self, story_id: str, label: str | None) -> dict[str, Any]:
        """Set plaintext home-list name (outside the vault; visible while locked)."""
        record = self.registry.get(story_id)
        if record is None:
            raise NotFoundError("story not found")
        text = (label or "").strip() or None
        self.registry.set_list_label(story_id, text)
        record = self.registry.get(story_id)
        assert record is not None
        return {
            "id": story_id,
            "list_label": text,
            "display_label": self._display_label(record),
        }

    def sync_passwordless_list_label(
        self, story_id: str, canon: dict[str, Any] | None = None
    ) -> None:
        """Mirror list_label / working_title into plaintext registry for no-password stories."""
        record = self.registry.get(story_id)
        if record is None or not record.passwordless:
            return
        if canon is None:
            return
        label = (canon.get("list_label") or "").strip()
        title = (canon.get("working_title") or "").strip()
        # Prefer working_title when list_label is empty or a stale first-word/prefix
        # (e.g. create label "Alien" then Intake title "Alien Invasion").
        if title and (
            not label
            or title == label
            or title.startswith(label + " ")
            or title.startswith(label + "—")
            or title.startswith(label + "-")
            or title.startswith(label + ":")
        ):
            chosen = title
        else:
            chosen = label or title
        self.registry.set_list_label(story_id, chosen or None)

    def create_story(
        self,
        password: str | None,
        password_confirm: str | None,
        *,
        passwordless: bool = False,
        list_label: str | None = None,
    ) -> dict[str, Any]:
        if passwordless:
            password = ""
            password_confirm = ""
        else:
            password = password or ""
            password_confirm = password_confirm or ""
            if len(password) < 8:
                raise ValidationError("password must be at least 8 characters")
            if password != password_confirm:
                raise ValidationError("password confirmation does not match")

        config.ensure_data_dirs()
        # Same vault crypto either way; passwordless wraps the DEK with an empty password.
        material = create_vault_material(password)
        record = self.registry.create_story(
            crypto_version=material.crypto_version,
            passwordless=passwordless,
        )
        path = self.registry.absolute_db_path(record)
        try:
            db = StoryDB.create(path, record.story_id, material)
            StoryDB.write_vault_sidecar(path, material, passwordless=passwordless)
        except Exception:
            # Best-effort cleanup
            if path.exists():
                path.unlink(missing_ok=True)
            sidecar = path.with_suffix(".vault.json")
            sidecar.unlink(missing_ok=True)
            wipe_bytes(material.dek)
            raise

        label = (list_label or "").strip()
        if label:
            # Plaintext home-list name for password and passwordless stories.
            self.registry.set_list_label(record.story_id, label)
            try:
                # Seed encrypted working title only when empty — list name stays separate.
                db.update_canon({"working_title": label})
            except Exception:
                pass

        # Auto-unlock after create
        session = store.create(record.story_id, material.dek, db)
        ops_log(event="create", msg="story_created", story_id=record.story_id, ok=True)
        return {
            "id": record.story_id,
            "created_at": record.created_at,
            "session_token": session.token,
            "unlocked": True,
            "passwordless": passwordless,
        }

    def unlock(self, story_id: str, password: str | None = None) -> Session:
        record = self._require_active(story_id)
        path = self.registry.absolute_db_path(record)
        try:
            vault = StoryDB.read_vault_for_unlock(path)
            if record.passwordless or vault.get("passwordless"):
                password = ""
            else:
                password = password or ""
            dek = unlock_data_key(
                password,
                kdf_salt=vault["kdf_salt"],
                kdf_params_json=vault["kdf_params_json"],
                key_envelope=vault["key_envelope"],
            )
        except PermissionError as exc:
            ops_log(
                event="unlock",
                msg="wrong_password",
                story_id=story_id,
                ok=False,
                error_code="wrong_password",
            )
            raise AuthError("wrong password") from exc
        except Exception as exc:
            ops_log(
                event="unlock",
                msg="wrong_password",
                story_id=story_id,
                ok=False,
                error_code="unlock_failed",
            )
            raise AuthError("wrong password") from exc

        try:
            db = StoryDB.open_existing(path, story_id, dek)
        except Exception as exc:
            wipe_bytes(dek)
            ops_log(
                event="unlock",
                msg="wrong_password",
                story_id=story_id,
                ok=False,
                error_code="db_open_failed",
            )
            raise AuthError("wrong password") from exc

        session = store.create(story_id, dek, db)
        # Backfill plaintext list title for older passwordless stories.
        if record.passwordless:
            try:
                self.sync_passwordless_list_label(story_id, session.db.get_canon())
            except Exception:
                pass
        ops_log(event="unlock", msg="story_unlocked", story_id=story_id, ok=True)
        return session

    def lock(self, story_id: str, token: str | None) -> None:
        """Lock only the caller's session.

        A stale/missing token must not wipe a newer unlock (common when a phone
        tab is remounted or two browsers share one story).
        """
        session = store.get_for_story(story_id, token)
        if session:
            store.lock(session.token)
            return
        if token is None:
            # Explicit no-token lock (e.g. soft-delete) — lock whatever is open.
            store.lock_story(story_id)

    def soft_delete(self, story_id: str) -> None:
        self.lock(story_id, None)
        ok = self.registry.soft_delete(story_id)
        if not ok:
            # Already inactive or missing
            record = self.registry.get(story_id)
            if record is None:
                raise NotFoundError("story not found")
        ops_log(
            event="soft_delete",
            msg="story_soft_deleted",
            story_id=story_id,
            ok=True,
        )

    def reactivate(self, story_id: str) -> None:
        record = self.registry.get(story_id)
        if record is None:
            raise NotFoundError("story not found")
        ok = self.registry.reactivate(story_id)
        if not ok and record.active:
            return
        if not ok:
            raise NotFoundError("story not found")
        ops_log(
            event="reactivate",
            msg="story_created",
            story_id=story_id,
            ok=True,
        )

    def backup_hint(self, story_id: str) -> dict[str, Any]:
        """Phase 2 ops: where encrypted files live (no content)."""
        record = self.registry.get(story_id)
        if record is None:
            raise NotFoundError("story not found")
        path = self.registry.absolute_db_path(record)
        sidecar = path.with_suffix(".vault.json")
        return {
            "story_id": story_id,
            "db_path": str(path),
            "vault_sidecar": str(sidecar),
            "note": (
                "Copy the .sqlite and matching .vault.json while the story is locked "
                "for a cold backup. Files stay encrypted; the password is still required."
            ),
        }

    def copy_foundation(
        self,
        story_id: str,
        *,
        password: str | None,
        password_confirm: str | None,
        passwordless: bool = False,
        source_password: str | None = None,
        session_token: str | None = None,
        include_continuity_notes: bool = True,
        include_drafts: bool = False,
        include_official: bool = False,
        include_versions: bool = False,
    ) -> dict[str, Any]:
        """Create a new story vault with Intake/Cast/Outline (+ scenes) from source.

        Optionally copies beats, official manuscript, and/or version history.
        Never copies chat or AI log.
        """
        record = self._require_active(story_id)
        src_db: StoryDB | None = None
        src_dek: bytearray | None = None
        close_src = False

        existing = store.get_for_story(story_id, session_token)
        if existing is not None:
            src_db = existing.db
        else:
            path = self.registry.absolute_db_path(record)
            try:
                vault = StoryDB.read_vault_for_unlock(path)
                if record.passwordless or vault.get("passwordless"):
                    pw = ""
                else:
                    pw = source_password or ""
                    if not pw:
                        raise AuthError("password required to copy this story")
                src_dek = unlock_data_key(
                    pw,
                    kdf_salt=vault["kdf_salt"],
                    kdf_params_json=vault["kdf_params_json"],
                    key_envelope=vault["key_envelope"],
                )
                src_db = StoryDB.open_existing(path, story_id, src_dek)
                close_src = True
            except AuthError:
                raise
            except PermissionError as exc:
                raise AuthError("wrong password") from exc
            except Exception as exc:
                if src_dek is not None:
                    wipe_bytes(src_dek)
                raise AuthError("wrong password") from exc

        assert src_db is not None
        try:
            canon = src_db.get_canon()
            characters = src_db.list_characters()
            chapters = src_db.list_chapters()
            beats_by_ch: dict[str, list[dict[str, Any]]] = {}
            officials: dict[str, dict[str, Any]] = {}
            versions_by_ch: dict[str, list[dict[str, Any]]] = {}
            for ch in chapters:
                cid = ch["id"]
                beats_by_ch[cid] = src_db.list_beats(cid)
                if include_official and ch.get("has_official"):
                    prose = src_db.get_official_prose(cid)
                    if prose is not None and str(prose).strip():
                        row = src_db._conn.execute(
                            "SELECT saved_at, version_id FROM chapter_official WHERE chapter_id = ?",
                            (cid,),
                        ).fetchone()
                        officials[cid] = {
                            "prose": prose,
                            "saved_at": row["saved_at"] if row else None,
                            "version_id": row["version_id"] if row else None,
                        }
                if include_versions:
                    vers = chapter_svc.list_versions(src_db, cid)
                    if vers:
                        versions_by_ch[cid] = list(reversed(vers))
            notes = src_db.get_rolling_notes() if include_continuity_notes else None
            evo = (
                src_db.get_character_evolution()
                if include_continuity_notes
                else None
            )
        finally:
            if close_src and src_db is not None:
                try:
                    src_db.close()
                except Exception:
                    pass
                if src_dek is not None:
                    wipe_bytes(src_dek)

        created = self.create_story(
            password,
            password_confirm,
            passwordless=passwordless,
        )
        dest_session = store.get(created["session_token"])
        if dest_session is None:
            raise AuthError("copy created but session missing")
        dest = dest_session.db

        title = (canon.get("working_title") or "").strip()
        label = (canon.get("list_label") or "").strip()
        if title and "(copy)" not in title.lower():
            canon["working_title"] = f"{title} (copy)"
        if label and "(copy)" not in label.lower():
            canon["list_label"] = f"{label} (copy)"
        elif not label and title:
            canon["list_label"] = f"{title} (copy)"
        elif not label and not title:
            canon["list_label"] = "Story copy"

        dest.update_canon(
            {k: canon.get(k) for k in (*CANON_ENC_FIELDS, "rating")}
        )
        try:
            dest.save_canon_snapshot()
        except Exception:
            pass
        if passwordless:
            try:
                self.sync_passwordless_list_label(created["id"], dest.get_canon())
            except Exception:
                pass

        # Remap character ids for evolution copy
        char_id_map: dict[str, str] = {}
        for ch in characters:
            payload = {f: ch.get(f) for f in CHARACTER_ENC_FIELDS}
            new_ch = dest.create_character(payload)
            char_id_map[ch["id"]] = new_ch["id"]

        official_copied = 0
        versions_copied = 0
        beats_copied = 0

        for ch in chapters:
            payload = {f: ch.get(f) for f in CHAPTER_ENC_FIELDS}
            new_ch = dest.create_chapter(payload)
            if not new_ch:
                continue
            old_id = ch["id"]
            new_id = new_ch["id"]

            for beat in beats_by_ch.get(old_id, []):
                if not include_drafts and not (
                    beat.get("label") or beat.get("brief")
                ):
                    # Still copy plan structure (label/brief); skip empty
                    pass
                dest.create_beat(
                    new_id,
                    {
                        "label": beat.get("label") or "",
                        "brief": beat.get("brief") or "",
                        "notes": beat.get("notes") or "",
                        "prose": (beat.get("prose") or "") if include_drafts else "",
                        "summary": (beat.get("summary") or "")
                        if include_drafts
                        else "",
                    },
                )
                beats_copied += 1

            version_id_map: dict[str, str] = {}
            if include_versions:
                for ver in versions_by_ch.get(old_id, []):
                    new_vid = str(uuid.uuid4())
                    blob = dest._enc(
                        ver.get("prose") or "",
                        "chapter_versions",
                        "prose_enc",
                        new_vid,
                    )
                    dest._conn.execute(
                        """
                        INSERT INTO chapter_versions(
                            id, chapter_id, version_num, kind, prose_enc, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            new_vid,
                            new_id,
                            int(ver["version_num"]),
                            ver.get("kind") or "draft_checkpoint",
                            blob,
                            ver.get("created_at") or "",
                        ),
                    )
                    version_id_map[ver["id"]] = new_vid
                    versions_copied += 1

            if include_official and old_id in officials:
                off = officials[old_id]
                linked = None
                if off.get("version_id"):
                    linked = version_id_map.get(off["version_id"])
                saved_at = off.get("saved_at") or ""
                blob = dest._enc(
                    off["prose"], "chapter_official", "prose_enc", new_id
                )
                dest._conn.execute(
                    """
                    INSERT INTO chapter_official(chapter_id, prose_enc, saved_at, version_id)
                    VALUES (?, ?, ?, ?)
                    """,
                    (new_id, blob, saved_at, linked),
                )
                dest._conn.execute(
                    "UPDATE chapters SET has_official = 1, updated_at = ? WHERE id = ?",
                    (saved_at or new_ch.get("updated_at"), new_id),
                )
                official_copied += 1

        if include_versions or include_official:
            dest._conn.commit()

        if include_continuity_notes and notes:
            dest.set_rolling_notes(notes)
        if include_continuity_notes and evo:
            remapped = {
                "as_of_chapter_id": None,
                "as_of_sort_order": evo.get("as_of_sort_order"),
                "as_of_title": evo.get("as_of_title"),
                "characters": {
                    char_id_map[k]: v
                    for k, v in (evo.get("characters") or {}).items()
                    if k in char_id_map
                },
            }
            dest.set_character_evolution(remapped)

        ops_log(
            event="create",
            msg="story_copied",
            story_id=created["id"],
            ok=True,
        )
        created["source_id"] = story_id
        created["copied"] = {
            "canon": True,
            "characters": len(characters),
            "chapters": len(chapters),
            "beats": beats_copied,
            "continuity_notes": bool(include_continuity_notes and notes),
            "drafts": beats_copied if include_drafts else 0,
            "manuscript": official_copied if include_official else 0,
            "versions": versions_copied if include_versions else 0,
            "chat": False,
        }
        return created

    def require_session(self, story_id: str, token: str | None) -> Session:
        session = store.get_for_story(story_id, token)
        if session is None:
            ops_log(
                event="auth",
                msg="auth_required",
                story_id=story_id,
                ok=False,
                error_code="locked",
            )
            raise AuthError("story locked")
        store.touch(session.token)
        return session

    def session_status(self, story_id: str, token: str | None) -> dict[str, Any]:
        from app.db.settings import app_settings

        policy = app_settings.idle_policy()
        session = store.get_for_story(story_id, token)
        if session is None:
            return {
                "unlocked": False,
                "seconds_until_lock": 0,
                "needs_warning": False,
                "idle_lock_enabled": policy["enabled"],
                "idle_lock_minutes": policy["lock_minutes"],
            }
        until = session.seconds_until_lock
        return {
            "unlocked": True,
            "seconds_until_lock": None if until == float("inf") else int(until),
            "needs_warning": session.needs_warning,
            "idle_lock_enabled": policy["enabled"],
            "idle_lock_minutes": policy["lock_minutes"],
        }

    def _require_active(self, story_id: str) -> StoryRecord:
        record = self.registry.get(story_id)
        if record is None:
            raise NotFoundError("story not found")
        if not record.active:
            raise NotFoundError("story not found")
        return record


story_service = StoryService()
