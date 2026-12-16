# Phase 0 — Spec freeze

**Status:** Started 2026-12-15  
**Parent:** [`../story-builder-app.md`](../story-builder-app.md) (§7 packs, §14 locks, §6.6–6.7)  
**Runtime:** [`../BUILDER.md`](../BUILDER.md) — run app/DB on **piOther**

## Deliverables

| Doc | Contents |
|-----|----------|
| [`schema.md`](./schema.md) | SQLCipher-per-story tables, plaintext vs encrypted, indexes |
| [`jobs-and-prompts.md`](./jobs-and-prompts.md) | Job types, pack refs, system templates, JSON schemas |
| [`token-budgets.md`](./token-budgets.md) | `num_ctx`, slice caps, history cap *T*, sampling defaults |
| [`crypto-and-logging.md`](./crypto-and-logging.md) | Envelope format, KDF, ops-log allowlist, AI-log rules |

## Exit criteria (Phase 0 done)

- [x] Schema covers vault, cast, outline, chapter draft/official, versions, continuity, chat, ai_interactions → `schema.md`
- [x] Every Ollama call maps to a `job_type` with MUST INCLUDE pack from §7 → `jobs-and-prompts.md`
- [x] Budget constants chosen (draft `num_ctx` **16384** recommended) → `token-budgets.md`
- [x] Envelope + logging policy are testable (Phase 1 implements tests) → `crypto-and-logging.md`
- [x] Owner ok to start Phase 1 (vault skeleton on piOther) — Phase 1 reported finished 2026-12-15

## Non-goals for Phase 0

- No running app yet  
- No prompt tuning against live Ollama (that’s Phase 2)  
- No Kokoro wiring (Phase 4; UX already locked)  
