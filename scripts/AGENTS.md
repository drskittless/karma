# scripts: Local setup, check and data tooling.

Owner lane: Integrator
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `build_decision_index.py`, `check.ps1`, `check.sh`, `check_codeowners.py`, `check_context_files.py`, `check_forbidden_files.py`, `check_migrations.py`, `check_models.py`, `demo_reconcile.py`, `extract_cbse.py`, `fetch_data.sh`, `seed_demo.py`, `set_simple_passwords.py`, `start_karma.ps1`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Use env-based paths; scripts must never write data into the repo.

- `set_simple_passwords.py` is local-demo-only, requires `--local-demo`, and must never be used with shared data.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
