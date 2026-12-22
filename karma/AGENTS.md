# karma: Pure Python marking and capture rules.

Owner: mixed. Lane B (parthmehrotra-py): core rule files. Lane A (rajatgupta8845): `scoring/`. Integrator (drskittless): `contracts/`, `fixtures/`, `paths.py`.
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Lane B: `__init__.py`, `access.py`, `audit.py`, `domain.py`, `export.py`, `capture/`, `marking/`
- Lane A: `scoring/`, `automark/`
- Integrator: `paths.py`, `fixtures/`, `contracts/`

## Public API
- `access`: `Role`, `PERMISSIONS`, `PermissionDenied`, `require`.
- `audit`: `AuditLog`, `AuditEntry`, `GENESIS`. `domain`: `Manifest`, `PageRevision`, `QuestionState`.
- `export`: `export`, `ExportBlocked`, `format_marks`.
- `paths`: `data_dir`, `app_dir`, `models_dir`, `llama_cpp_dir`.

## Depends on
- Never import `karma_web`, `karma_ml` or `research`.

## Invariants
- Rules are deterministic and replayed by `karma_web/state.py`.
- `paths.py` paths are absolute and refused under OneDrive.
- Exactly three roles: ADMIN, TEACHER, SCANNER. Scanners never see keys, schemes, marks or results; users see assigned exams only.
- State changes are op-log commands replayed through these rules and audited in the hash chain. Totals are recomputed from step marks.
- Rescans supersede old pages and invalidate dependent marks. Teacher signs off; only admins publish.
- Export checks both release status and current reconciliation. Exported marks use whole-number strings for integers and two decimal places with exact half-even rounding for fractions.
- Machine marks need calibrated confidence plus model/version/threshold/evidence and stay teacher-overridable. Student text is untrusted.
- A rule change affecting replay needs architect review and a migration note.

## Test
- `uv run --frozen python -m pytest -q tests/test_acceptance.py tests/test_scoring.py tests/test_paths.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
