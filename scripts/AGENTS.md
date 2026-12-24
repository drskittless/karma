# scripts: Local setup, check and data tooling.

Owner: integrator (drskittless), all scripts.
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Checks: `check.ps1`, `check.sh`, `check_codeowners.py`, `check_context_files.py`, `check_forbidden_files.py`, `check_migrations.py`, `check_models.py`, `build_decision_index.py`
- Helpers: `compare_answers.py` (marks a folder of answer photos and compares with the teacher), `demo_reconcile.py`, `extract_cbse.py`, `fetch_data.sh`, `same_answer.py` (draws made-up answers in many looks and checks that the marks do not change; needs the local models), `seed_demo.py`, `set_simple_passwords.py`, `start_karma.ps1`
- `groundtruth/`: ground-truth validation CLI (Lane A, own `AGENTS.md`).

## Public API
- Command-line entry points only; `check.ps1`/`check.sh` run the full gate.

## Depends on
- Env-based paths from `karma/paths.py`.

## Invariants
- Scripts must never write data into the repo.
- `set_simple_passwords.py` is local-demo-only, requires `--local-demo`, and must never touch shared data.

## Test
- `uv run --frozen python scripts/check_context_files.py`

## Last verified
- 2026-12-22; owner checked against ownership list.
