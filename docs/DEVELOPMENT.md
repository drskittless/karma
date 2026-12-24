# Development

## Setup (Windows)

1. Python 3.12 or newer. Create a venv next to the repo: `python -m venv ..\KARMA_ENV`.
2. `..\KARMA_ENV\Scripts\pip install -r requirements-dev.txt --extra-index-url https://download.pytorch.org/whl/cpu` (runtime + ML + pytest; the extra index gives CPU torch). `requirements.txt` alone runs the app without the TexTeller maths reader.
3. Frontend: `cd frontend; npm install`.
4. Models and data live in `..\KARMA_DATA` (see MODELS_AND_DATA.md). That default applies to a source checkout; a non-editable pip install must set `KARMA_DATA_DIR`. A data, app or models path under OneDrive is refused at start-up (student data must not sync to the cloud); set `KARMA_DATA_DIR` to a local folder.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `KARMA_DATA_DIR` | first set of: `KARMA_DATA_DIR`, deprecated `KARMA_DATA`, parent of `KARMA_APP_DIR`, else `<repo>\..\KARMA_DATA` | Data root |
| `KARMA_APP_DIR` | `<data>\app` | Database and storage |
| `KARMA_MODELS_DIR` | `<data>\models` | Model weights and `MANIFEST.tsv` |
| `KARMA_DATABASE_URL` | SQLite `<app>\karma.db` | SQLAlchemy URL |
| `KARMA_RENDER_DPI` | 150 | Viewer render resolution |
| `KARMA_SESSION_HOURS` | 12 | Login lifetime |
| `KARMA_MAX_UPLOAD_MB` | 80 | Upload size cap |
| `KARMA_HWR_MODEL` | `ppocr` | Page reader; empty disables machine reading. `trocr` is no longer valid (moved to `research/`); the app reports the text reader unavailable |
| `KARMA_MATHS_MODEL` | `texteller` | Maths line reader; empty disables |
| `KARMA_MATHS_MIN_CONF` | 0.99 | Mean token probability gate for confident drafts (0-1) |
| `KARMA_MATHS_MIN_TOKEN` | 0.90 | Per-token gate (0-1) |
| `KARMA_HWR_THREADS` | min(6, CPUs) | CPU threads per reading model |
| `KARMA_JOB_MODE` | `process` | Background processing (`thread` is a compatibility alias), `inline` (tests) or `off`. Documents are read in a worker process; auto-marking runs on a thread in the API (also in `process` mode), so a reading model used by both is loaded twice and memory use can double. Stopping the server does not use one of a job's three attempts; a worker crash does. See the memory note below |
| `KARMA_AUTO_MARKER` | `fake` | Marker for exams with auto-mark on: `fake` (refers everything) or `real` (local models). Any other value stops start-up. `real` is off by default because its accuracy is uncalibrated |
| `KARMA_SHEET_TESTER` | `off` | `on` adds the Answer Sheet Tester trial page for teachers and admins: suggestions, never marks |
| `KARMA_TRAINED_DIR` | (unset) | Clone of the private `karma-data` repo, for the Answer Sheet Tester. Unset: the page names the models as missing |
| `KARMA_ALLOWED_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | CORS origins |
| `KARMA_PYTHON` | (unset) | Interpreter used by `start_karma.ps1` |
| `KARMA_TEXTELLER_BATCH` | 1 | Crops the TexTeller maths reader decodes together |
| `KARMA_RUN_MODELS` | (unset) | `1` enables the tests in `research/tests` that load real models (no effect on `tests/`) |
| `KARMA_UPDATE_GOLDEN` | (unset) | `1` regenerates `tests/golden/`; review the diff before committing |

Memory, measured on Windows with PP-OCRv5 and TexTeller on synthetic typed pages: about 2.7 GB once the worker has read a maths booklet, and about 5 GB once the API has loaded the models too (`KARMA_AUTO_MARKER=real`, or reading a single answer). It levelled off over four booklets. On an 8 GB laptop, close other programs, keep `KARMA_AUTO_MARKER=fake`, or set `KARMA_MATHS_MODEL` empty to run without the maths reader. An 8 GB machine has not been tested.

## Run

    powershell -ExecutionPolicy Bypass -File scripts\start_karma.ps1          # built site + API on :8000
    powershell -ExecutionPolicy Bypass -File scripts\start_karma.ps1 -Dev     # API :8000 + Vite :5173
    powershell -ExecutionPolicy Bypass -File scripts\start_karma.ps1 -Api     # API only, reload

The script migrates first and picks Python from `-Python`, `KARMA_PYTHON`, `..\KARMA_ENV`, then PATH. `.claude/launch.json` defines `karma-api` and `karma-frontend` for the in-app preview.

## Tests

    ..\KARMA_ENV\Scripts\python -m pytest -q                                   # main suite (tests/)
    $env:PYTHONPATH='.'; ..\KARMA_ENV\Scripts\python -m pytest -q research/tests   # research suite
    cd frontend; npm test; npm run typecheck                                    # vitest, tsc

`tests/golden/` and `tests/test_route_inventory.py` pin the route list, OpenAPI and permission matrix; update the snapshots only for intended API changes.

## Demo data

    python scripts\seed_demo.py                       # synthetic users, exam and files; random passwords printed once to stdout; no file is written
    python scripts\set_simple_passwords.py --local-demo   # admin/teacher/scanner with role-name passwords; local SQLite demo only

Never use the simple passwords beyond 127.0.0.1.

## Migrations

`python -m karma_web.migrate`; see DATABASE.md. Run it against a scratch `KARMA_APP_DIR` first. Downgrade has no CLI (no `alembic.ini`); DATABASE.md has the one-liner.

## Known gap

`scripts/fetch_data.sh` fetches only the PP-OCRv5 weights (plus reference papers) and writes `<data>/MANIFEST.tsv` with `models/...` paths, but the readers check `<data>/models/MANIFEST.tsv` with paths relative to `models/` (`karma_ml/hwr/recognizers.py`). TexTeller must be placed by hand. Deferred to Phase 2.
