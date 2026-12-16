# Security Policy

## What this app protects

Story Builder is a **local-first** fiction workshop. Story content (canon, cast, outline, drafts, chat, AI logs, continuity) lives in **per-story SQLCipher databases**. Passwords wrap a data encryption key (DEK) with Argon2id; the app does not store your password.

**Forgotten password = unrecoverable.** There is no reset, email recovery, or backdoor.

## What is *not* encrypted on disk

| Item | Location | Notes |
|------|----------|--------|
| Story registry metadata | `data/app.sqlite` | Unencrypted index of story IDs / paths (list labels may be encrypted) |
| App settings | same registry DB | Ollama / TTS URLs, model name |
| Ops logs | process stdout | Content-allowlisted — **must never** contain prompts, prose, or passwords |

## Trust boundary

- **App + encrypted DBs** run on your machine (e.g. a home Pi).
- **Ollama** (LLM) and **Kokoro** (TTS) typically run on a LAN PC. While generating or speaking, those processes see **plaintext in memory** for that request. That is inherent to local inference.
- Prefer the **backend TTS proxy** (browser → app → Kokoro), not browser → Kokoro direct.
- Default deployment assumes a **trusted home LAN** (HTTP OK). Use TLS / VPN if the network is not trusted.

## Reporting a vulnerability

If you find a security issue in this repository (crypto misuse, content leaking into logs, auth bypass, etc.):

1. Prefer a **private** report (GitHub Security Advisory if enabled, or direct contact with the maintainer).
2. Do **not** open a public issue that includes passwords, vault files, or story excerpts.
3. Include: affected version / commit, reproduction steps, and impact.

## Safe handling of data directories

- Never commit `data/`, `*.db`, `*.sqlite`, or `*.vault.json` (see `.gitignore`).
- Backups should copy the **entire** encrypted story file set (DB + vault sidecar) as opaque blobs — do not decrypt to back up.
- Soft-delete marks stories inactive; it is not a secure wipe.

## Dependency notes

Runtime crypto depends on **SQLCipher** (`sqlcipher3`) and **argon2-cffi** / **cryptography**. Install those from trusted sources on the host that runs the app.
