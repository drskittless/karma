# karma_web: FastAPI application, DB integration and workflow pipeline.

Owner: Lane B (parthmehrotra-py), except `config.py` (integrator, drskittless).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Lane B: `__init__.py`, `api.py`, `auth.py`, `autoscore.py`, `db.py`, `demo.py`, `deps.py`, `errors.py`, `jobs.py`, `main.py`, `marking_queue.py`, `marking_service.py`, `migrate.py`, `pdfs.py`, `processing.py`, `purge.py`, `reading.py`, `schemas.py`, `scheme_flow.py`, `schemes_io.py`, `shadow_store.py`, `scheme_english.py`, `scheme_layout.py`, `sheet_choice.py`, `sheet_english.py`, `sheet_final.py`, `sheet_labels.py`, `sheet_margin.py`, `sheet_steps.py`, `sheet_marking.py`, `sheet_numbers.py`, `sheet_tester.py`, `spa.py`, `state.py`, `storage.py`, `uploads.py`, `views.py`, `workspace_ops.py`, `xlsx.py`, `migrations/`, `routers/`
- Integrator: `config.py`

## Public API
- `api.create_app`, `config.Settings`, `state.execute`/`load`/`audited`/`BookletState`, `db.make_engine`/`make_sessionmaker` and ORM models, `deps` guards (`current_user`, `need`, `exam_for`), `processing.Jobs`, `autoscore.score_booklet`, `reading.read_region`, `marking_service.QuestionService`, `marking_queue.MarkingQueue`, `migrate.upgrade`.
- Demo C validates standalone schemes and answers before calling MarkingService. It marks one answer at a time with the models `reading.py` holds, saves nothing, and returns 503 when the reader is missing or busy. It displays marks as strings and does not access booklet state.

## Depends on
- `karma` rules, `karma_ml.hwr` readers (via `reading.py`), SQLAlchemy, FastAPI.

## Invariants
- Authorization is server-side. Booklet writes use `state.execute` and audited writes. No write locks during model inference.
- Signed schemes require a stored fingerprint that matches the loaded scheme, including legacy review and sign records.
- SQLite serializes audit writes across the API and document worker processes. The worker holds a per-database OS lock while processing one durable job. If it exits, another worker can reclaim the job. A rescan during processing schedules one more pass.
- A crashed worker uses one of the job's three attempts; a normal shutdown does not (`Jobs._stop` returns it, under the worker lock). The worker ignores SIGINT.
- `WRITE_LOCK` does not stop the worker process. To read rows it writes (audit chain, documents, pages, machine scores) and then write, call `state.begin_write` before the reads, and commit or roll back before inference.
- The API and the worker each load their own reading models (memory can double) and the busy lock is per process.
- Reader status is per process: `/api/health` and `/api/admin/readers` show the API process only.
- Settings, engine, session factory, jobs and the marking queue live on app state; tests build multiple apps per process. Exam deletion keeps a SQLite backup unless the admin opts out.
- Auto-mark (B-4) stores the returned MarkResult in the op payload (Fractions as strings, without timings_ms); replay applies the recorded payload and never calls MarkingService.
- The workspace presents evidence only for active automatic step decisions. Measured marking-service time is stored in the live audit, linked to this booklet's recorded auto-mark operations.
- An enabled exam evaluates confirmed regions against the signed scheme and current oriented page. Revalidate the exam, evidence and workspace under the write lock after the service returns.
- Auto-marking goes through `marking_queue.MarkingQueue` (one thread in the API process, in memory; runs for `job_mode` `process` and `thread`, in the request for `inline`). `get_db` puts it in `Session.info["marking"]`. `views._workspace` reads the queue before checking that its state is current, so an answer no longer listed always shows its result. `KARMA_AUTO_MARKER=real` also treats a page with `text_source` "none" as unread unless confirmed blank.
- A region box fits only the page image it was drawn on (`processing.shown_sha`). `POST .../regions` returns 409, writing nothing, when the optional `view_sha` is not that image. The queue keeps the image with each item (in memory), and a question whose page has turned since is referred without calling the marker. `workspace_ops.create_region` holds the database write lock from its checks to its one commit (`state.execute(..., commit=False)`), so the document worker cannot turn the page in between; a refusal rolls back.
- `sheet_tester.py` (trial, `KARMA_SHEET_TESTER=on`, off by default) takes a question paper, an answer scheme and one handwritten booklet per user, and finds answer and evidence boxes. `sheet_marking.py` turns the paper and scheme into questions, matches readings to them and asks the existing markers for a suggestion; `scheme_layout.py` reads an official scheme from its page layout (answers at the left, marks column at the right); `sheet_choice.py` prepares multiple-choice answers from the page reading; `sheet_final.py` finds and compares final answers (a match suggests full marks and says the working was not checked); `sheet_numbers.py` works out which question each box belongs to from the margin numbers and their order; an unclear, wrong or OR answer goes to the teacher with a reason, never as 0. It never touches exams, marks, the database or the audit log, and logs nothing. Files sit in `<app_dir>/sheet_tester` until "Clear all", a new upload or a restart (deleted at start-up even when off). One job, one model at a time. The trained models come only through `karma_ml.trained.TrainedModels`, from `KARMA_TRAINED_DIR`. It renders at 150 DPI whatever `KARMA_RENDER_DPI` says.
- For the tester, `scheme_english.py` reads nested English schemes and reports gaps, `sheet_labels.py` follows the written English labels and keeps headings apart, `sheet_english.py` suggests marks only for option letters and short facts, and `sheet_steps.py` looks for each Maths marking point. `sheet_margin.py` reads the numbers left of the red margin line on their own: on a page with that line nothing right of it is ever taken for a question number, answer boxes are cut at each number, and SECTION lines are headings. A guessed number or an incomplete English scheme gets no marks, and a point that is not seen goes to the teacher, never 0.
- Interactive reads have three limits: 30 s waiting for a busy model, 120 s for the read, 300 s for a first load. Batch reads keep one deadline (`JOB_WAIT_S`); a batch model load waits `JOB_WAIT_S` for a busy model and has another `JOB_WAIT_S` to load.
- `run_inference` runs each model's loads and reads on one long-lived daemon thread (a new thread per call leaks PyTorch threads and memory).
- A busy or timed-out text model saves no row for pages still needing OCR; the document is `failed` and processing it again reads only those pages. The job retries at once, three attempts in total; then it stays `failed` until "Process again". A rescan or "Process again" while the job is waiting restarts that count.
- A busy or missing maths model, or a load that times out, gives the attempt back (read timeouts count). A page cut short stays pending unless that was its last counted attempt. A page attempt is saved before inference and a shutdown does not return it.
- A page can be turned while its maths is being read. `_maths_pass` picks each page from fresh rows, reads it again if it was turned during its read, and also reads again a page whose complete reading misses a line its answer now has. `auto_score` checks this in the scoring transaction. After 3 reads of one page in one run (`MATHS_MAX_READS`) its answer goes to the teacher.
- Turning a page deletes all of the booklet's open `MachineScore` rows (decided rows stay) and queues its document, so it is read and scored again. A booklet is "being read" while its document has a `DocumentJob` row (`processing.being_read`): `POST .../auto-score` returns 409 and `machine-review` reports `reading`. A draft's box belongs to one page image: `machine-scores/{id}/decide` (`view_sha`) and `approve-confident` (`pages`) return 409, saving nothing, when the screen showed another one. Both stay optional, and deciding also checks the image on the server.
- Every machine score of an answer goes to the teacher when its maths reading is incomplete: a page it touches lost a line (failed, blank or zero confidence: `DocumentPage.maths_incomplete`), a maths read of a page was tried and did not finish (`maths_lines` NULL, `maths_attempts` > 0), or only some of its pages were read. With no maths read tried (model off, missing or busy, non-maths exam, rotation) PP-OCR lines are scored.

## Test
- `uv run --frozen python -m pytest -q tests/test_web_api.py tests/test_roles_workflow.py tests/test_route_inventory.py`
- `tests/test_documents.py` exercises persisted maths retries, per-crop recovery and bounded model calls. The worker retains the per-model reservation until inference ends, including after a caller timeout.

## Last verified
- 2026-12-24; maths reading and turned-page draft rules checked against code. 2026-12-23; owners, public API, job, shutdown and write-lock rules.
