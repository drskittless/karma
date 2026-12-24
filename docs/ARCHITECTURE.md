# Architecture

Rubrica is a modular monolith: a pure rules library, a FastAPI shell around it, local reading models and a React SPA. The API and document worker share SQLite, which admits one writer at a time. Models run on CPU.

## Layers

| Layer | Path | Role |
|---|---|---|
| Rules | `karma/` | Pure Python, no web or database imports. `access.py` (roles and permissions), `audit.py` (hash-chained log), `domain.py`, `capture/reconcile.py` (booklet reconciliation), `marking/` (scheme, workspace, totals), `scoring/` (maths checks, LaTeX to linear text, shadow proposals), `export.py`, `paths.py` (data locations) |
| Web shell | `karma_web/` | FastAPI app (`main.py`; `create_app` in `api.py`, which only wires settings, engine, jobs, error handlers, CORS and the routers) |
| Readers | `karma_ml/hwr/` | PP-OCRv5 ONNX page reader and TexTeller maths reader (`recognizers.py`); weights verified against `MANIFEST.tsv` before load |
| Frontend | `frontend/` | React + TypeScript + Vite + Tailwind SPA; role checks mirrored in `src/lib/auth.tsx` |
| Experiments | `research/` | Nothing in `karma*` imports it |

## karma_web modules

- `api.py` (48 lines) is only `create_app`. All 74 `/api` routes live in `routers/`: `system`, `auth`, `users`, `exams`, `schemes`, `documents`, `capture`, `marking`, `machine`, `results` (see API.md for the route map). `spa.py` mounts the built frontend last, only when `frontend/dist` exists.
- `deps.py` (session, current user, `need`, assignment checks), `errors.py` (exception to HTTP mapping), `schemas.py` (request models), `views.py` (response shaping).
- `state.py`: command replay. Accepted commands are stored as `operations` rows and replayed in `seq` order to rebuild a booklet's `BookletState`; SQLite serializes command and audit transactions across processes.
- `processing.py`: document job pipeline (render, orientation, quality, page reading, question-marker suggestions, maths line pass).
- `jobs.py`: durable SQLite queue, bounded retry and worker supervision. Mode set by `KARMA_JOB_MODE`. A job has three attempts: a worker that crashes uses one, a normal server shutdown does not (the supervisor returns the attempt of the job it stopped, holding the worker lock). The worker ignores Ctrl+C, so only the supervisor stops it. The document worker and the API each load their own copy of a reading model when both need it, so memory use can double, and the busy lock does not span the two processes. Reader status is also per process: `/api/health` and `/api/admin/readers` report the API process only, not the document worker.
- `reading.py`: reader loading and status (PP-OCRv5, TexTeller); a missing or mismatched model degrades to "unavailable", never a crash.
- `autoscore.py`: machine draft scores per scheme step. Drafts are never marks; the teacher's decision is. It also runs auto-marking (per exam, off by default), which records its marks in the command log as `system:auto-mark`; a teacher can override them.
- `marking_queue.py`: auto-marking runs in the background, one answer at a time, after the region is committed. `KARMA_AUTO_MARKER` picks `fake` (default) or `real` (`marking_service.QuestionService`, new for every attempt; off by default because accuracy is uncalibrated; maths and MCQ only, others are referred). A busy reader is tried three times, a missing one refers at once. If the answer's context changes during marking it is evaluated again (at most three passes); a teacher's mark, referral, blank or removal wins. It runs on a thread in the API process in both `process` and `thread` job modes. The queue is in memory: a restart loses it and the question stays pending. While a booklet is un-released (any page rescanned), its queued answers are dropped and stay pending for the teacher. A workspace operation on the question after its region was confirmed also drops it. A hung model read blocks the queue, but teachers can still mark.
- `db.py` (SQLAlchemy models), `migrate.py` + `migrations/` (Alembic), `auth.py` (password hashing, session tokens), `storage.py` (content-addressed files), `pdfs.py`, `schemes_io.py`, `xlsx.py`, `purge.py`, `demo.py`, `config.py`.

## Roles (karma/access.py)

Exactly three: ADMIN, TEACHER, SCANNER. Every route checks one named action on the server.

- ADMIN: `configure`, `manage_users`, `upload_reference`, `activate_scheme`, `request_rescan`, `view_answer_key`, `review_answers` (read), `view_stats`, `publish_results`, `export_results`, `view_audit`, `manage_settings`. Never marks.
- TEACHER: `capture`, `confirm_blank`, `release`, `request_rescan`, `view_answer_key`, `initiate_ai`, `review_answers`, `mark`, `relink`, `refer`, `adjudicate`, `sign_off`, `view_stats`. Cannot publish or configure.
- SCANNER: `capture`, `confirm_blank`, `release`, `rescan`. Never sees the answer key, scheme, marks or results.

Teachers and scanners reach only exams assigned to them (`exam_assignments`); admins see all.

## Data flow

exam (admin) -> question paper and answer key upload -> scheme draft, validation, activation -> scan or upload booklet (PDF/images) -> processing job (render, orient, quality, read) -> reconcile (barcode, order, checksums, completeness; conflicts quarantined) -> release -> teacher starts marking (regions drawn or suggestions accepted, transcriptions, step decisions; optional machine drafts) -> totals recomputed from step decisions -> teacher sign-off -> admin publishes (or returns) -> results and exports.

Rescans supersede earlier pages and invalidate dependent marks. Ambiguity is never scored zero; OR questions are never silently maximised.

## Integrity

- Event-sourced booklet state: `operations` is the source of truth, replayed deterministically.
- Audit: every state change appends an entry whose hash chains to the previous one (`karma/audit.py`, table `audit_entries`); the chain is verified after reload.
- Single-writer SQLite (WAL); concurrent edits are guarded by `expected_revision` on commands.
- Files are stored by SHA-256 under `<KARMA_APP_DIR>/storage`, outside the repository.
