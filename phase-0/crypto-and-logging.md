# Phase 0 — Crypto envelope & logging policy

Implements app.md §5. Tests required in Phase 1.

---

## SQLCipher

- **One SQLCipher database file per story** on piOther.
- Open only after password unlock; close and wipe keys on Lock / idle lock (30m).
- Page encryption via SQLCipher; **additionally** application-level envelopes for content fields (`enc_*`) so exports/dumps of logical rows stay opaque if misconfigured — Phase 1 may start with SQLCipher-only for speed **or** SQLCipher + envelopes; **locked preference: envelopes for all story content columns** listed in `schema.md`.

---

## Password → keys

1. Per-story random `kdf_salt`
2. **Argon2id** (preferred) with versioned `kdf_params_json`
3. Derive key encryption key (KEK) from password
4. Random **data key** (DEK); store `key_envelope` = wrap(DEK with KEK)
5. Unlock: password → KEK → unwrap DEK → hold DEK in memory only
6. Lock: zero DEK/KEK; refuse API content routes

Forgotten password = unrecoverable. Warn at create.

---

## Field envelope format (`alg_ver = 1`)

Binary or JSON blob stored in `enc_*` columns:

| Field | Size / notes |
|-------|----------------|
| `alg_ver` | uint8 / int = 1 |
| `nonce` | 12–24 bytes (AES-GCM or XChaCha20-Poly1305) |
| `ciphertext` | includes auth tag as required by AEAD |
| `aad` binding | story_id + table + column + row id (when encrypting) |

**Cipher:** AES-256-GCM or XChaCha20-Poly1305 (pick one in Phase 1 and stick).

Empty optional fields: store empty envelope or NULL — be consistent.

---

## Logging policy (ops / server)

### NEVER write to stdout, files, or telemetry
- Passwords, KEKs, DEKs
- Prompt text, completions, chat, canon, prose, summaries, packs
- Decrypted anything

### ALLOWED in ops logs
- timestamp, request id
- `job_type`, story_id (UUID only), chapter_id (UUID only)
- success/fail, `error_code`
- latency_ms, ttft_ms, token **counts**
- HTTP status for Ollama/TTS **without** bodies

### In-app AI log (`ai_interactions`)
- Encrypted `request_enc` / `response_enc` in the **story DB**
- Visible **only while unlocked**
- Not duplicated to ops log files

### TTS
- Same ban: do not log text sent to Kokoro

---

## Phase 1 automated tests (minimum)

1. After create + unlock + write canon: story file on disk contains **no** plaintext logline substring  
2. Ops logger sink: assert prompt/prose strings never appear when running a stubbed “chat” job  
3. Lock then API read → 401/locked; memory DEK cleared (best-effort unit test on vault service)  
4. Wrong password → fail closed  
5. Soft-delete sets inactive; default list hides story  

---

## Config (env on piOther)

```bash
OLLAMA_BASE_URL=http://192.168.1.29:11434
TTS_BASE_URL=http://192.168.1.29:8880
STORY_DATA_DIR=/home/pi/story_generator/data   # example
IDLE_LOCK_MINUTES=30
```

No secrets in git.  
