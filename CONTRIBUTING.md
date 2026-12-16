# Contributing

Thanks for interest in Story Builder. This project is a personal / local-first writing tool; small, focused contributions are welcome.

## Before you start

1. Read [`README.md`](./README.md) (setup) and [`story-builder-app.md`](./story-builder-app.md) (product + pack rules).
2. UX / interaction source of truth: [`ui-mocks/`](./ui-mocks/).
3. Phase-0 freezes: [`phase-0/`](./phase-0/) (schema, jobs, budgets, crypto/logging).
4. If you use a split edit/runtime host, see [`BUILDER.md`](./BUILDER.md).

## Development setup

```bash
git clone <repo-url>
cd story_generator
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
mkdir -p data
uvicorn app.main:app --host 0.0.0.0 --port 8765
```

Point Settings (or env) at your Ollama and optional Kokoro hosts.

## Tests

```bash
source .venv/bin/activate
pytest -q
```

Prefer tests that **do not** require a live Ollama/Kokoro call. Mock network clients when testing TTS or LLM paths.

## Rules of the road

- **Never log story content** (prompts, prose, passwords) — see `app/ops_log.py` and `SECURITY.md`.
- **Never commit** `data/`, vault sidecars, or `.env`.
- Respect **§7 context packs** (MUST INCLUDE / MUST EXCLUDE) when changing AI jobs.
- Keep the **Save model**: field autosave vs **Save canon** / **Save chapter**.
- Match existing UI language (IBM Plex / Source Serif desk look in `app/static`).

## Pull requests

- One concern per PR when possible.
- Describe **why**, not only what.
- Note any UX or crypto behavior changes explicitly.
- Update README / app.md if you change user-facing flows or env vars.

## License

By contributing, you agree your contributions are licensed under the MIT License (`LICENSE`).
