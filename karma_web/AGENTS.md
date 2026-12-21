# karma_web: FastAPI application, DB integration and workflow pipeline.

Owner lane: Lane B
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `__init__.py`, `api.py`, `auth.py`, `autoscore.py`, `config.py`, `db.py`, `demo.py`, `deps.py`, `errors.py`, `main.py`, `migrate.py`, `pdfs.py`, `processing.py`, `purge.py`, `reading.py`, `schemas.py`, `scheme_flow.py`, `schemes_io.py`, `shadow_store.py`, `spa.py`, `state.py`, `storage.py`, `uploads.py`, `views.py`, `workspace_ops.py`, `xlsx.py`, `migrations/`, `routers/`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Authorization is server-side. Booklet writes use state.execute and audited writes. Do not hold write locks during model inference.

- App settings, engine, session factory and jobs live on app state; tests build multiple apps per process. Exam deletion keeps a SQLite backup unless the admin opts out.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
