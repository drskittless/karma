# karma_web: FastAPI application, DB integration and workflow pipeline.

Owner: Lane B (parthmehrotra-py), except `config.py` (integrator, drskittless).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Lane B: `__init__.py`, `api.py`, `auth.py`, `autoscore.py`, `db.py`, `demo.py`, `deps.py`, `errors.py`, `main.py`, `marking_service.py`, `migrate.py`, `pdfs.py`, `processing.py`, `purge.py`, `reading.py`, `schemas.py`, `scheme_flow.py`, `schemes_io.py`, `shadow_store.py`, `spa.py`, `state.py`, `storage.py`, `uploads.py`, `views.py`, `workspace_ops.py`, `xlsx.py`, `migrations/`, `routers/`
- Integrator: `config.py`

## Public API
- `api.create_app`, `config.Settings`, `state.execute`/`load`/`audited`/`BookletState`, `db.make_engine`/`make_sessionmaker` and ORM models, `deps` guards (`current_user`, `need`, `exam_for`), `processing.Jobs`, `autoscore.score_booklet`, `reading.read_region`, `marking_service.QuestionService`, `migrate.upgrade`.
- Demo C validates standalone schemes and answers before calling MarkingService. It marks one answer at a time with the models `reading.py` holds, saves nothing, and returns 503 when the reader is missing or busy. It displays marks as strings and does not access booklet state.

## Depends on
- `karma` rules, `karma_ml.hwr` readers (via `reading.py`), SQLAlchemy, FastAPI.

## Invariants
- Authorization is server-side. Booklet writes use `state.execute` and audited writes. No write locks during model inference.
- Signed schemes require a stored fingerprint that matches the loaded scheme, including legacy review and sign records.
- Settings, engine, session factory and jobs live on app state; tests build multiple apps per process. Exam deletion keeps a SQLite backup unless the admin opts out.
- Auto-mark (B-4) stores the returned MarkResult in the op payload (Fractions as strings, without timings_ms); replay applies the recorded payload and never calls MarkingService.

- Interactive reads have three limits: 30 s waiting for a busy model, 120 s for the read, 300 s for a first load. Batch calls keep one deadline (`JOB_WAIT_S`).
- A busy or timed-out text model saves no row for pages still needing OCR; the document is `failed` and processing it again reads only those pages.
- A busy or missing maths model gives the attempt back (timeouts count). A page cut short stays pending unless that was its last counted attempt.

## Test
- `uv run --frozen python -m pytest -q tests/test_web_api.py tests/test_roles_workflow.py tests/test_route_inventory.py`
- `tests/test_documents.py` exercises persisted maths retries, per-crop recovery and bounded model calls. The worker retains the per-model reservation until inference ends, including after a caller timeout.

## Last verified
- 2026-12-22; owners and public API checked against code.
