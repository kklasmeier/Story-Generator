"""Story lifecycle: create, unlock, lock, soft-delete."""

from __future__ import annotations

from typing import Any

from app import config
from app.crypto.envelopes import wipe_bytes
from app.crypto.vault import create_vault_material, unlock_data_key
from app.db.registry import Registry, StoryRecord
from app.db.story import StoryDB
from app.ops_log import ops_log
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
                    "display_label": "Locked story",
                    "passwordless": bool(r.passwordless),
                }
            )
        return out

    def create_story(
        self,
        password: str | None,
        password_confirm: str | None,
        *,
        passwordless: bool = False,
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
        ops_log(event="unlock", msg="story_unlocked", story_id=story_id, ok=True)
        return session

    def lock(self, story_id: str, token: str | None) -> None:
        session = store.get_for_story(story_id, token)
        if session:
            store.lock(session.token)
        else:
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
