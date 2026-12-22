# Database

SQLAlchemy 2 models in `karma_web/db.py`; schema changes by Alembic (`karma_web/migrations/`). Default store is SQLite at `<KARMA_APP_DIR>/karma.db` (WAL, single writer); `KARMA_DATABASE_URL` overrides.

## Tables

| Table | Purpose |
|---|---|
| `users` | Accounts: username, display name, password salt and hash, role (admin, teacher, scanner), active flag, `needs_review` and `review_note` (set by the role migration) |
| `session_tokens` | Login tokens with expiry (`KARMA_SESSION_HOURS`) |
| `files` | Content-addressed uploaded files: `sha256` (key), `path`, `mime`, `size`, `original_name`, `created_at` |
| `exams` | Examinations: set ID, class, subject, session, marks, AI-suggestion setting, auto-mark setting, review threshold, reader route, closed state, demo flag |
| `documents` | One uploaded PDF (answer booklet, question paper or answer key) with processing status and counters |
| `document_jobs` | One pending or running job per document. Stores attempts and whether to repeat processing after a rescan. Crashes use an attempt; normal shutdowns do not. The worker is another process, so code that reads rows it writes and then writes (audit chain, documents, pages, machine scores) takes the database write lock (`state.begin_write`) before reading |
| `document_pages` | Per page revision: rendered image, oriented working copy, extracted text with boxes, quality |
| `region_suggestions` | Candidate answer regions from question numbers read on a page; inert until a teacher accepts |
| `schemes` | Versioned marking schemes per exam (unique exam + version), status `draft`, `reviewed` or `signed` (`signed` is the active scheme; the API reports it as active) |
| `booklets` | Answer booklets: `booklet_id`, `exam_id`, `source_pdf_sha`, `roll_number`, `page_count`, `created_by`, `created_at`. Capture, release and sign-off state is not stored here: it comes from replaying `operations`, and `exports` holds the signed-off result rows |
| `operations` | Accepted commands, replayed in `seq` order to rebuild booklet state (source of truth) |
| `audit_entries` | Hash-chained audit log, stored verbatim |
| `regions` | Answer regions drawn on a page revision (page fractions 0..1) |
| `transcriptions` | Append-only text per region: teacher-confirmed or raw machine reading |
| `shadow_proposals` | Hidden machine proposals, shown only when the exam's AI suggestions setting is on |
| `exam_assignments` | Which teachers and scanners may work on an exam |
| `rescan_requests` | Requests for a page rescan, completed by a scanner |
| `question_remarks` | Append-only teacher remarks per question per booklet |
| `machine_scores` | Machine draft score per scheme step; never a mark |
| `exports` | Finalised/published result rows per booklet |

## Alembic chain (oldest first)

| Revision | Purpose |
|---|---|
| `18bdf75538f8` | Initial schema |
| `ef610e0089da` | Documents, document pages, region suggestions; demo flag on exams |
| `5f02b72ed917` | Gate-4 revocation columns (later superseded) |
| `cfcc7bf55069` | Exam close: closed_by, closed_reason, closed_at |
| `fe07b0398aa4` | Three roles (data migration: examiner and moderator become teacher, unknown roles are disabled and flagged); new tables `exam_assignments`, `question_remarks`, `rescan_requests`; `document_pages.quality`; `booklets.roll_number`; exam metadata and AI-setting columns; `exports` published_* and returned_* columns; `users.needs_review` and `review_note`; every active teacher and scanner is assigned to every existing exam |
| `69b09e3945bb` | Machine scores table; per-exam review threshold |
| `4395aaeaa186` | Per-sheet page count on booklets |
| `a27e0fe7a251` | Exam reader route and maths line storage |
| `b3c91d4e7a52` | Drop the legacy `gate4` table |
| `407a1f63ac24` | `document_pages.maths_attempts` (maths retry counter) and `maths_incomplete` (a stored maths line is missing, blank or zero confidence; machine scores also go to the teacher when a tried read did not finish or an answer's pages were only partly read) |
| `1419ea5596ec` | Per-exam auto-mark setting, off by default |
| `23c6ac3b488d` | Create the durable document queue and import queued or interrupted documents (current head) |

## Migrating

    python -m karma_web.migrate                      # upgrade to head (also run by start_karma.ps1)
    python -m karma_web.migrate revision "message"   # autogenerate a new revision (developers)

A SQLite database behind head is copied to `karma.db.bak-<rev>-<time>` before upgrading.

Try a new migration on a scratch `KARMA_APP_DIR` first, never on real data.

Downgrade has no command-line entry (there is no `alembic.ini`). Step back one revision on a scratch copy with:

    & $py -c "import sys; from alembic import command; from karma_web.migrate import _config; command.downgrade(_config(sys.argv[1]), '-1')" "sqlite:///$env:KARMA_APP_DIR/karma.db"

Then run `python -m karma_web.migrate` to upgrade again.

Rule: never edit an applied migration; add a new revision. Keep `db.py` and the chain in step.
