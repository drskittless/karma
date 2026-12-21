# karma_web/migrations: Alembic database migration chain.

Owner: Lane B (parthmehrotra-py), exclusive.
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `env.py`, `script.py.mako`, `versions/`

## Public API
- None; run through `karma_web.migrate.upgrade`.

## Depends on
- Alembic and `karma_web/db.py` metadata.

## Invariants
- Never edit applied migrations. Add one head, implement downgrade, verify on a scratch DB (also downgrade one revision then upgrade). Never point checks at live data.

## Test
- `uv run --frozen python scripts/check_migrations.py`

## Last verified
- 2026-12-22; owner checked against ownership list.
