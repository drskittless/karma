# 01 — Codebase map (first pass, 2026-12-21)

> **Superseded by Phase 1 (2026-12-21).** This map describes `main` @ `5d2113c`. The structure changed: see [../plans/PHASE1_RESULT.md](../plans/PHASE1_RESULT.md) and the repo's `docs/ARCHITECTURE.md`.

Source: four read-only subagents (backend: Sonnet, ML: Sonnet, frontend+tests: Haiku, docs+git: Haiku). No `CLAUDE.md` was read. Repo: `the local KARMA workspace\CBSE` @ `5d2113c` (main).

## 1. What the system is

KARMA is a proof-of-concept for examiner-controlled, on-screen evaluation of CBSE-style answer booklets. Booklets are scanned, reconciled page by page, then marked step-wise by teachers against a versioned marking scheme. Teachers sign off (finalise) and an admin publishes. Machine reading (handwriting OCR and maths recognition) and machine draft scores are **suggestions only** and never write marks on their own.

Architecture: a modular monolith.
- `karma/` is the pure-Python core. It has no DB, and all marking/capture rules live here.
- `karma_web/` is a FastAPI + SQLAlchemy shell. Its state is event-sourced: commands are stored and replayed through the core.
- `karma_ml/` holds the recognition models, training and the bake-off harness.
- `frontend/` is the React SPA.

## 2. Backend core — `karma/` (~1,648 LOC)

| File | Module | Role |
|---|---|---|
| access.py | M01 | Roles ADMIN/TEACHER/SCANNER, `PERMISSIONS`, `require()` |
| domain.py | M02 | Manifest, immutable PageRevision, QuestionState |
| audit.py | M18 | Hash-chained append-only `AuditLog` with `verify()` |
| jobs.py | M23 | 22-line in-memory idempotent job ledger (thin; web uses a thread worker) |
| export.py | M22 | `export()` (blocked if unresolved), `confirm_receipt()` |
| capture/reconcile.py | M05 | `reconcile()`, `BookletCapture` (add/supersede/rescan/blank/release), `ReleaseBlocked` |
| capture/registration.py, ingest.py | M03/M04 | Small helpers (33/36 lines) |
| marking/scheme.py | M11 | Versioned `Scheme`, `ChoiceRule`, fingerprint, `activate()` |
| marking/workspace.py | M15 | Teacher workspace: attempts, decisions, refer/resolve, OR adjudication; op_id idempotency + expected_revision |
| marking/totals.py | M17 | `compute()` totals from authorised increments |
| marking/moderation.py | M16 | Versioned results |
| scoring/maths.py | M12 | Restricted parser + bounded SymPy `verify_step` → EVIDENCED / NOT_EVIDENCED / REFER |
| scoring/latex.py | T031 | Whitelisted LaTeX → linear text |
| scoring/theory.py | M13 | Retrieval + NLI verifier (models injected) |
| scoring/shadow.py | — | Hidden shadow proposals |
| fixtures/ | — | Synthetic test data |

## 3. Web shell — `karma_web/` (~5,605 LOC incl. 8 migrations)

- **api.py (1,909 lines)**: all 75 `/api` routes in one `create_app()`.
- db.py (ORM), **state.py** (command replay under a global `WRITE_LOCK`), auth.py (scrypt, bearer tokens, 12 h sessions), config.py (env settings).
- schemes_io.py (scheme JSON ↔ core, PDF pre-fill), processing.py (PDF job pipeline: render, OCR, orientation, maths pass), reading.py (model loading, 30 s inference lock), autoscore.py (draft MachineScores), vision_marker.py (optional Claude vision marking, off by default).
- shadow_store.py, pdfs.py, storage.py (content-addressed files), xlsx.py (results export), purge.py, migrate.py, demo.py.
- **DB**: SQLite by default (`KARMA_DATABASE_URL` can point elsewhere, but PostgreSQL is untested). Tables include users, session_tokens, files, exams, documents, document_pages, region_suggestions, schemes, booklets, operations, audit_entries, regions, transcriptions, shadow_proposals, exam_assignments, rescan_requests, question_remarks, **gate4 (legacy)**, machine_scores, exports.

### Implemented workflow
1. **Admin** creates the exam, uploads the question paper and scheme PDF, and assigns teachers and scanners.
2. **Admin** drafts the scheme from the PDF, edits it, then activates it (validated: marks per step, total = max marks).
3. **Scanner** uploads the booklet PDF. Pages get sha256 checksums and are processed for OCR, orientation and region suggestions. Blanks, strays and rescans are handled. A rescan supersedes the old page and invalidates dependent marks. Release is blocked until reconciliation passes.
4. **Teacher** starts marking and marks step-wise with evidence. They can refer an answer, adjudicate an OR choice, and accept or reject machine drafts.
5. **Teacher sign-off** runs `export()`, which is blocked while anything is unresolved, and stores the export with a receipt token.
6. **Admin publishes** only if the export is current (otherwise 409), or returns it to the teacher. Results export as XLSX. The exam can then be closed, reopened or purged.

### Running
`python -m karma_web.migrate` then `uvicorn karma_web.main:app --host 127.0.0.1 --port 8000`. Alternatively, `scripts/start_karma.ps1 [-Dev]`. The frontend dev server runs on :5173. Default paths assume `D:\KARMA_ENV` and `D:\KARMA_DATA`, but the actual local paths are under `the local KARMA workspace\`.

## 4. ML — `karma_ml/` (14 files, ~2,562 LOC)

**Wired into the app:**
- **Text lines:** PP-OCRv5 detector + CTC recogniser, run in ONNX Runtime on CPU. Orientation is picked from reads at 0/90/270°.
- **Maths lines:** the TexTeller (1.19 GB) reader, only for exams routed to "maths". Its LaTeX goes through `try_linear`, and the result is stored in `maths_lines`.
- **Draft scoring:** `autoscore.score_booklet` checks each step's auto-check value with SymPy `verify_step`. A confident award needs mean confidence ≥ 0.99 and every token ≥ 0.90. A machine "no award" always goes to the teacher.

**Not wired (experimental or benchmark only):**
- The M07 layout model: SSDLite-MobileNetV3, trained on printed DocLayNet.
- The M13 theory path: MiniLM + DeBERTa-NLI in ONNX.
- TrOCR.
- The bake-off candidates: PaddleOCR-VL and Qwen3-VL-4B via llama.cpp.

**Integrity:** model files are checked by sha256 against `KARMA_DATA/models/MANIFEST.tsv`.

**Bake-off** (40 pages / 417 lines, MathWriting, evaluation only):

| Candidate | CER | Exact | Correction | s/page | RSS |
|---|---|---|---|---|---|
| PP-OCRv5 + TexTeller (chosen) | 0.112 | 0.739 | 0.000 | 16.7 | 2.46 GB |
| Qwen3-VL-4B | 0.086 | 0.619 | 0.065 | 87.0 | 15.3 GB |
| PaddleOCR-VL | 0.129 | 0.619 | 0.016 | 42.4 | 4.2 GB |
| PP-OCRv5 alone | 0.454 | 0.082 | 0.000 | 1.0 | 1.2 GB |

**Calibration:** at the strictest gate, precision is 0.852 with 0.70 coverage. The 0.97 precision target is not reached. **Real student handwriting accuracy is unmeasured.**

## 5. Frontend — `frontend/` (28 files, ~2,465 LOC)

React 19 + React Router 7 + Vite 8 + Tailwind 4 + TypeScript. A single typed client (`src/lib/api.ts`) sends a bearer token stored in sessionStorage. `src/lib/auth.tsx` mirrors the server permission matrix.

| Route | Roles |
|---|---|
| Login | everyone |
| Dashboard | all roles |
| Exam page | — |
| Capture | scanner, teacher |
| Mark / Review / Report | teacher |
| Rescans | teacher, scanner |
| Results | admin, teacher |
| Users, Audit, Settings | admin |

## 6. Tests & stats

| Metric | Value |
|---|---|
| Python tests | 18 files, 165 test functions, 309 collected items |
| **pytest run (2026-12-21)** | **307 passed, 2 skipped, 0 failed (91.7 s)**, KARMA_ENV |
| Frontend tests | 6 vitest files, ~27 tests. Docs report 27 passed; not re-run today |
| Python LOC | karma ~1.6k, karma_web ~5.6k, karma_ml ~2.6k, tests ~2.8k |
| Frontend LOC | ~2.5k src + ~0.4k tests |
| Git | 14 commits, 2026-12-20 → 2026-12-21; Kshitij Chauhan 13, Rajat 1 (initial import); PR #1 merged (TexTeller maths reader) |

## 7. Project records in `docs/` (status per those records)

- **Tasks:** T000–T039 (40). 34 done, 2 blocked, 3 todo, 1 dropped.
  - Open: T021 (handwriting benchmark, needs consented samples), T022 (centre isolation, MFA, encryption), T023 (PostgreSQL), T024 (theory rubric editor), T038 (validation gate before any real exam).
- **Modules:**
  - Done: M02, M03, M04, M05, M11, M15, M17, M18, M22, M23 (in-memory).
  - Partial: M01, M07, M08, M09, M10, M12, M13, M14, M16.
  - Not started: M06, M19, M20, M21. M24 is partly started.
- **Key decisions:** D27 (three roles), D28 (machine drafts reviewed by teacher), D38 (admin auto-activation), D40 (Claude vision marking, off), D41 (PP-OCRv5 + TexTeller).
- **Stale docs:** SESSION.md says nothing is committed, and MEMORY.md says there is no git repository. INSTALL_WINDOWS.md still mentions examiner/Gate 4. Repo paths point to a different machine (`[redacted local machine path]`).

## 8. Gaps flagged in the first pass
- M23 durable jobs are thin: an in-memory ledger plus a thread worker, with no persistent queue.
- A single process-wide `WRITE_LOCK` rules out multi-worker deployment. Every request replays the full op log, which will get slower as logs grow.
- No encryption at rest, MFA or centre isolation (T022).
- The legacy `gate4` table is still present.
- `GET /api/audit` checks `review_answers`, not `view_audit` (api.py:1481). **Resolved in audit A3:** this is not a privilege escalation, because teachers only see the history of booklets on their assigned exams. However, `view_audit` is never checked on the server.
- `vision_marker` sends page images to an external API. It is off by default.
- Hardcoded Windows paths: `D:/...` and `[redacted local machine path]` in the bake-off code.
- Topper-sheet trial: orientation 44/45; MCQ auto-check 0/20; question-number suggestions 1 right, 2 wrong.
