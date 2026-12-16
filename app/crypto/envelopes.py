"""AES-256-GCM field envelopes (alg_ver=1)."""

from __future__ import annotations

import os
import struct
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ALG_VER = 1
NONCE_LEN = 12
KEY_LEN = 32


def wipe_bytes(buf: bytearray | memoryview | None) -> None:
    """Best-effort zeroize of mutable key material."""
    if buf is None:
        return
    for i in range(len(buf)):
        buf[i] = 0


def build_aad(story_id: str, table: str, column: str, row_id: str) -> bytes:
    return f"{story_id}|{table}|{column}|{row_id}".encode("utf-8")


def encrypt_field(
    dek: bytes | bytearray,
    plaintext: str | bytes | None,
    *,
    story_id: str,
    table: str,
    column: str,
    row_id: str,
) -> Optional[bytes]:
    """
    Envelope layout (binary):
      alg_ver:u8 | nonce:12 | ciphertext||tag
    Empty optional fields → empty envelope (alg_ver + nonce + empty ct).
    None → NULL (caller stores SQL NULL).
    """
    if plaintext is None:
        return None
    if isinstance(plaintext, str):
        data = plaintext.encode("utf-8")
    else:
        data = plaintext

    if len(dek) != KEY_LEN:
        raise ValueError("DEK must be 32 bytes")

    nonce = os.urandom(NONCE_LEN)
    aad = build_aad(story_id, table, column, row_id)
    aes = AESGCM(bytes(dek))
    ct = aes.encrypt(nonce, data, aad)
    return struct.pack("B", ALG_VER) + nonce + ct


def decrypt_field(
    dek: bytes | bytearray,
    blob: bytes | None,
    *,
    story_id: str,
    table: str,
    column: str,
    row_id: str,
) -> Optional[str]:
    if blob is None:
        return None
    if len(blob) < 1 + NONCE_LEN:
        raise ValueError("envelope too short")
    alg_ver = blob[0]
    if alg_ver != ALG_VER:
        raise ValueError(f"unsupported alg_ver={alg_ver}")
    nonce = blob[1 : 1 + NONCE_LEN]
    ct = blob[1 + NONCE_LEN :]
    aad = build_aad(story_id, table, column, row_id)
    aes = AESGCM(bytes(dek))
    pt = aes.decrypt(nonce, ct, aad)
    return pt.decode("utf-8")
