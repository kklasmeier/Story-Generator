# Story Builder — Builder agent environment

Read this before installing deps, running the server, or creating the DB.

## Where you are

| | Host | Path |
|--|------|------|
| Cursor / agent often edits on | **pi5Desktop** (`192.168.1.42`) | `/home/pi/Programming/story_generator` |
| Files + **app runtime** live on | **piOther** (`192.168.1.148`) | `/home/pi/story_generator` |
| Mount | SSHFS | `pi@192.168.1.148:/home/pi/story_generator` → path above on pi5Desktop |

Edits through the mount write to **piOther**. That is intentional.

## What to run where

| Do this on **piOther** | Do **not** do on pi5Desktop as the app host |
|------------------------|-----------------------------------------------|
| `python -m venv`, pip install | Rely on a venv that only exists locally off-mount |
| uvicorn / systemd / long-running API | Bind the production app only to pi5Desktop |
| SQLCipher / story DB files | Put DB on the Windows PC |
| Integration tests that open the DB | Assume `localhost:11434` is Ollama |

Ollama and Kokoro stay on the **PC** (`192.168.1.29`), not on either Pi.

```bash
# From pi5Desktop — shell on the real host
ssh pi@192.168.1.148
cd /home/pi/story_generator
```

```bash
# Confirm mount when working via pi5Desktop workspace
findmnt -T /home/pi/Programming/story_generator
# expect: pi@192.168.1.148:/home/pi/story_generator  fuse.sshfs
```

## Spec pointers

- Full env + stack: [`story-builder-app.md`](./story-builder-app.md) §3  
- UX / UI: [`ui-mocks/`](./ui-mocks/)  
- Context packs: §7 · Ollama wait UX: §8.5 · Locks: §14  
- **Phase 0 freeze:** [`phase-0/`](./phase-0/) (schema, jobs/prompts, budgets, crypto/logging)  
