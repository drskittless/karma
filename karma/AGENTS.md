# karma: Pure Python marking and capture rules.

Owner lane: Lane B except scoring/** (Lane A)
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `__init__.py`, `access.py`, `audit.py`, `domain.py`, `export.py`, `paths.py`, `capture/`, `fixtures/`, `marking/`, `scoring/`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Rules are deterministic and replayed by karma_web/state.py. Never import web, ML or research here.
- `paths.py` exposes `data_dir`, `app_dir`, `models_dir` and `llama_cpp_dir`; every configured path is absolute and refused under OneDrive.

- Exactly three roles: ADMIN, TEACHER and SCANNER. Enforce them server-side; scanners never see keys, schemes, marks or results and users see assigned exams only.
- State changes are op-log commands replayed through these rules and audited in the hash chain. Totals are recomputed from step marks.
- Rescans supersede old pages and invalidate dependent marks. Teacher sign-off is required; only admins publish.
- Machine marks require calibrated confidence, include model/version/threshold/evidence and remain teacher-overridable. Local CPU inference only; student text is untrusted.
- A rule change affecting replay needs architect review and a migration note.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
