# karma_web/migrations/versions: Versioned Alembic migration scripts.

Owner lane: Lane B
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `18bdf75538f8_initial_schema.py`, `4395aaeaa186_per_sheet_page_count.py`, `5f02b72ed917_gate4_revocation.py`, `69b09e3945bb_machine_scores_and_review_threshold.py`, `a27e0fe7a251_exam_reader_and_maths_lines.py`, `b3c91d4e7a52_drop_gate4.py`, `cfcc7bf55069_exam_close.py`, `ef610e0089da_documents_and_processing.py`, `fe07b0398aa4_three_roles_assignments_results.py`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Only append migrations; never rewrite applied revisions. Keep db.py aligned.

- Only append migrations; never rewrite applied revisions. Keep `karma_web/db.py` aligned with the head schema.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
