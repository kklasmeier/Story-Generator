"""Password → Argon2id KEK → wrap/unwrap DEK."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app import config
from app.crypto.envelopes import KEY_LEN, NONCE_LEN, wipe_bytes


@dataclass
class VaultMaterial:
    kdf_salt: bytes
    kdf_params: dict[str, Any]
    key_envelope: bytes
    dek: bytearray  # caller must wipe when done creating session
    crypto_version: int


def default_kdf_params() -> dict[str, Any]:
    return {
        "alg": "argon2id",
        "time_cost": config.ARGON2_TIME_COST,
        "memory_cost": config.ARGON2_MEMORY_COST_KIB,
        "parallelism": config.ARGON2_PARALLELISM,
        "hash_len": config.ARGON2_HASH_LEN,
    }


def derive_kek(password: str, salt: bytes, params: dict[str, Any]) -> bytearray:
    if params.get("alg") != "argon2id":
        raise ValueError("unsupported KDF")
    raw = hash_secret_raw(
        secret=password.encode("utf-8"),
        salt=salt,
        time_cost=int(params["time_cost"]),
        memory_cost=int(params["memory_cost"]),
        parallelism=int(params["parallelism"]),
        hash_len=int(params["hash_len"]),
        type=Type.ID,
    )
    return bytearray(raw)


def wrap_data_key(kek: bytes | bytearray, dek: bytes | bytearray) -> bytes:
    """Wrap DEK with KEK using AES-GCM. Layout: nonce|ct+tag (no alg byte; vault-local)."""
    nonce = os.urandom(NONCE_LEN)
    aes = AESGCM(bytes(kek))
    ct = aes.encrypt(nonce, bytes(dek), b"story-builder-dek-wrap-v1")
    return nonce + ct


def unwrap_data_key(kek: bytes | bytearray, envelope: bytes) -> bytearray:
    if len(envelope) < NONCE_LEN + 16:
        raise ValueError("key envelope too short")
    nonce = envelope[:NONCE_LEN]
    ct = envelope[NONCE_LEN:]
    aes = AESGCM(bytes(kek))
    try:
        dek = aes.decrypt(nonce, ct, b"story-builder-dek-wrap-v1")
    except Exception as exc:  # wrong password / corrupt
        raise PermissionError("wrong password") from exc
    if len(dek) != KEY_LEN:
        raise PermissionError("wrong password")
    return bytearray(dek)


def create_vault_material(password: str) -> VaultMaterial:
    salt = os.urandom(16)
    params = default_kdf_params()
    kek = derive_kek(password, salt, params)
    dek = bytearray(os.urandom(KEY_LEN))
    try:
        envelope = wrap_data_key(kek, dek)
    finally:
        wipe_bytes(kek)
    return VaultMaterial(
        kdf_salt=salt,
        kdf_params=params,
        key_envelope=envelope,
        dek=dek,
        crypto_version=config.CRYPTO_VERSION,
    )


def unlock_data_key(
    password: str,
    *,
    kdf_salt: bytes,
    kdf_params_json: str | bytes,
    key_envelope: bytes,
) -> bytearray:
    if isinstance(kdf_params_json, bytes):
        params = json.loads(kdf_params_json.decode("utf-8"))
    else:
        params = json.loads(kdf_params_json)
    kek = derive_kek(password, kdf_salt, params)
    try:
        return unwrap_data_key(kek, key_envelope)
    finally:
        wipe_bytes(kek)


def sqlcipher_key_pragma(dek: bytes | bytearray) -> str:
    """Raw key hex form for SQLCipher PRAGMA key."""
    return f"x'{bytes(dek).hex()}'"
