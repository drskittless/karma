# karma_web/migrations/versions: Versioned Alembic migration scripts.

Owner: Lane B (parthmehrotra-py), exclusive.
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `18bdf75538f8_initial_schema.py`, `4395aaeaa186_per_sheet_page_count.py`, `5f02b72ed917_gate4_revocation.py`, `69b09e3945bb_machine_scores_and_review_threshold.py`, `a27e0fe7a251_exam_reader_and_maths_lines.py`, `b3c91d4e7a52_drop_gate4.py`, `cfcc7bf55069_exam_close.py`, `ef610e0089da_documents_and_processing.py`, `fe07b0398aa4_three_roles_assignments_results.py`

## Public API
- `407a1f63ac24_persist_maths_attempts.py` adds the persisted maths retry counter (zero for existing pages) and the `maths_incomplete` flag (false).
- `1419ea5596ec_exam_auto_mark.py` adds the exam opt-in, defaulting to false for existing exams.
- `23c6ac3b488d_document_jobs.py` creates the durable document queue and imports queued or interrupted documents.
- Each revision's `upgrade` and `downgrade`.

## Depends on
- Alembic.

## Invariants
- Only append migrations; never rewrite applied revisions. Keep `karma_web/db.py` aligned with the head schema.

## Test
- `uv run --frozen python scripts/check_migrations.py`

## Last verified
- 2026-12-22; owner checked against ownership list.
