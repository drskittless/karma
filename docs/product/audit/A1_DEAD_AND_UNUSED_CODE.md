# A1 Dead and unused code audit (read-only)

Repo: `the local KARMA workspace\CBSE`, HEAD `5d2113c`. Method: AST import graph over karma/, karma_web/, karma_ml/, scripts/, tests/ (production = everything except tests/); regex reference counts for every top-level def/class and every ORM column; route-vs-`frontend/src/lib/api.ts` comparison; `git ls-files`. `vulture` is not installed in KARMA_ENV, so it was not run. Repo text was treated as data only; no CLAUDE.md was opened. Line numbers are from the working tree.

Classes: DEAD = remove; EXPERIMENT = keep but isolate; LEGACY = migrate away; KEEP = used.

## Summary table

| # | Item | Path:line | Evidence | Class | Effort |
|---|------|-----------|----------|-------|--------|
| 1 | `JobLedger` (M23 idempotent jobs) | karma/jobs.py:9 | 0 production importers; only tests/test_acceptance.py. Real background jobs are a separate thread worker in karma_web/processing.py:569 | DEAD (spec stub) | 10 min |
| 2 | `scan_folder` (M04 watched folder) | karma/capture/ingest.py:23 | 0 production importers; test only. Capture is done through HTTP upload `POST /exams/{eid}/booklets` | DEAD / future | 10 min |
| 3 | `Registry` (M03 barcode registration) | karma/capture/registration.py:14 | 0 production importers; test only. Web flow never uses it | DEAD / future | 10 min |
| 4 | `ResultHistory` (M16 moderation) | karma/marking/moderation.py:20 | 0 production importers; test only. D27 removed the moderator role | DEAD / LEGACY | 10 min |
| 5 | `confirm_receipt` | karma/export.py:58 | 0 production refs, 2 test refs | DEAD | 5 min |
| 6 | `Gate4` table and model, 4 columns unread | karma_web/db.py:295 | Model docstring says "no code reads them". Created in migrations 18bdf75538f8 and altered in 5f02b72ed917. No references in frontend or tests except a "gone" assertion (tests/test_web_api.py:265) | LEGACY | 30 min (new drop-table migration) |
| 7 | `karma/scoring/theory.py` (M13 retrieval+NLI) | karma/scoring/theory.py:1 | Only importer is karma_ml/theory/eval_nli.py (a CLI). `/ai-evaluate` calls only `propose_maths`. Theory scoring is not wired to the app | EXPERIMENT | 15 min to move under karma_ml/ |
| 8 | `karma_ml/theory/*` | karma_ml/theory/eval_nli.py, onnx_models.py | Not imported by karma or karma_web. `onnx_models.py` is used only by tests/test_scoring.py. `data/theory_eval_seed.tsv` is its only consumer | EXPERIMENT | 15 min |
| 9 | `karma_ml/layout/*` (DocLayNet SSDlite train, ONNX export) | karma_ml/layout/train_doclaynet.py:23, export_onnx.py | No importer outside the pair, no test, not in app. Needs torch, torchvision, pyarrow, pycocotools. M07 is unstarted in the app | EXPERIMENT | 5 min (delete) or move out of package |
| 10 | `karma_ml/ocr_bakeoff/*` (2,000 lines) | make_pages.py, run.py, score.py, candidates.py | CLI harness. Runtime does not import it. Only `score.py` and `candidates.py` have tests. Hardcoded `[redacted local machine path]` (candidates.py:17,19; make_pages.py:8,444; score.py:9,518; run.py:21) | EXPERIMENT | 1 h to isolate to a `research/` dir with a `--data` argument |
| 11 | `karma_ml/hwr/benchmark.py`, `metrics.py` | karma_ml/hwr/benchmark.py:7 | CLI only, no tests, 0 importers. `metrics.py` is imported only by benchmark.py | EXPERIMENT | 15 min |
| 12 | `TrOCRLines` recogniser | karma_ml/hwr/recognizers.py:224, registered at :516 | Not the default (`hwr_model`="ppocr", `maths_model`="texteller"). Used only by benchmark and bakeoff. Pulls in torch and transformers (requirements-ml). Duplicates the line-detection path | EXPERIMENT | 30 min |
| 13 | Vendored TexTeller pre/post-processing `_tt_*` | karma_ml/hwr/recognizers.py:266-436 | Used by `TexTellerLines`, which is the live maths reader. But about 170 lines are copy-pasted upstream code inside a 524-line file | KEEP, refactor | 1 h (move to `karma_ml/hwr/texteller_util.py`) |
| 14 | `karma_web/shadow_store.py` and `karma/scoring/shadow.py` | karma_web/shadow_store.py:1 | Wired in api.py:989, :1151, :1170 (`/ai-evaluate`, `/proposals`, hidden proposals). Frontend calls both (api.ts:243,251). Docstring at db.py:245 still says "gate 4" | KEEP, rename wording | 15 min |
| 15 | `shadow_proposals` table (`ProposalRow`) | karma_web/db.py:246 | Written and read by shadow_store.py. Used | KEEP | none |
| 16 | `region_suggestions` table | karma_web/db.py:144 | Used by api.py:933-961, :1243, :1871-1882 and purge.py:55. Frontend uses `suggestions`, `acceptSuggestion`, `dismissSuggestion` | KEEP | none |
| 17 | `api.newScheme` | frontend/src/lib/api.ts:200 | The only api.ts method with 0 callers. Route `POST /exams/{eid}/schemes` (api.py:621) therefore has no UI caller | DEAD (client side) | 5 min |
| 18 | `GET /api/admin/readers` | karma_web/api.py:333 | Not in api.ts and not referenced in frontend/src | DEAD or admin diagnostic | 5 min |
| 19 | `GET /api/schemes/{sid}` | karma_web/api.py:648 | Not in api.ts. Frontend only does PUT and activate | DEAD | 5 min |
| 20 | `POST /api/booklets/{bid}/pages/{n}/withdraw` | karma_web/api.py:853 | Not in api.ts. The CapturePage text "Superseded or withdrawn scans" is only a label | DEAD or missing UI | 10 min |
| 21 | `karma/capture/reconcile.py`, `marking/workspace.py`, `scheme.py`, `totals.py`, `export.py`, `audit.py`, `domain.py`, `access.py` | e.g. karma_web/api.py imports | Used by karma_web/api.py and state.py. This is the live core | KEEP | none |
| 22 | `karma/fixtures/synthetic.py`, `q21a.py` | karma/fixtures/ | Used by karma_web/demo.py (via q21a), scripts/demo_reconcile.py and tests. Hardcoded `D:/KARMA_DATA` is only in the docstring at q21a.py:4 | KEEP | none |
| 23 | `karma_web/vision_marker.py` and `anthropic` dependency | karma_web/vision_marker.py | Imported by processing.py. Gated by `KARMA_VISION_MARKER` / `KARMA_VISION_MODEL`. `anthropic` is the only importer's dependency and is listed in the main runtime requirements.txt. It sends page images to an external API, so check it against the data-rights policy | KEEP (opt-in, flag as risk) | 10 min to move the dep to optional |
| 24 | `scripts/set_simple_passwords.py` | scripts/set_simple_passwords.py | Sets password = role name (admin/admin etc.). Dangerous if run outside 127.0.0.1 | KEEP local only | 5 min (add a guard or delete) |
| 25 | `scripts/demo_reconcile.py` | scripts/demo_reconcile.py:32-47 | Uses the "examiner-1" actor and the pre-D27 in-memory pipeline. Imports `karma.*` directly | LEGACY | 20 min |
| 26 | `scripts/benchmark_marking.py` | scripts/benchmark_marking.py:72 | Reads `row.reviewer`, a column from the old four-gate scheme. Check it still runs | LEGACY | 20 min |
| 27 | `scripts/extract_cbse.py`, `fetch_data.sh`, `make_hwr_smoke.py` | scripts/ | One-off data tooling. `extract_cbse.py:6,10` defaults to `D:/KARMA_DATA`; `fetch_data.sh:6` defaults to `/d/KARMA_DATA` | EXPERIMENT | 10 min |
| 28 | `scripts/start_karma.ps1` | scripts/start_karma.ps1:5 | Defaults `D:\KARMA_ENV` while the active env is `the local KARMA workspace\KARMA_ENV` (see .claude/launch.json) | Stale paths | 5 min |
| 29 | Migration chain (8 files) | karma_web/migrations/versions/ | The Alembic chain is still linear. 5f02b72ed917 (gate4 revocation) and fe07b0398aa4 (three roles) cover legacy concepts | LEGACY (keep until a squash) | 1 h to squash (pre-release only) |
| 30 | `Settings.database_url` | karma_web/config.py:26 | Read only through the `db_url` property (config.py:47). Used. The 0 hit count from grep was a false positive | KEEP | none |

## Detail on the main findings

### 1. Spec-stub modules that production never imports (items 1-5)
`karma/jobs.py`, `karma/capture/ingest.py`, `karma/capture/registration.py`, `karma/marking/moderation.py` and `karma/export.py::confirm_receipt` exist for module IDs M23, M04, M03, M16 and M22, and are exercised only by tests/test_acceptance.py. The web app implemented its own versions: a background thread worker in karma_web/processing.py:569, HTTP upload for capture, and the DB-backed `Booklet` and audit tables. `ResultHistory` models a moderation/re-evaluation concept that the three-role workflow removed. Total about 140 lines. Removing them also means deleting their acceptance tests, so confirm with the team that M03/M04/M23 will be built on the web layer rather than on these classes.

### 2. Gate 4 residue (items 6, 14, 29)
The code now has no Gate 4 behaviour: `/api/gate4` returns the generic API 404 (api.py:1496) and tests assert it is gone. Remaining traces: the `gate4` table and `Gate4` model (db.py:295, all four revocation columns have 0 references), the `ProposalRow` docstring "Shown only after gate 4 is authorised" (db.py:245), and migration 5f02b72ed917. Actual AI-suggestion gating is `exams.ai_suggestions` plus `ai_authorisation_ref` (api.py:1151). Dropping the table needs one new Alembic migration, and the old rows are historical approvals, so export them first if the audit trail matters.

### 3. ML research code mixed into the package (items 7-13)
Nothing in karma/ or karma_web/ imports karma_ml except `karma_web/processing.py` and `reading.py` (recognizers). Three subpackages are CLI-only: `layout/`, `ocr_bakeoff/`, `theory/`. They carry about 3,000 lines, need `requirements-ml.txt` (torch, torchvision, transformers, pyarrow, pycocotools), and hardcode `[redacted local machine path]` or `D:/KARMA_DATA`. `karma_ml` is also absent from the `pyproject.toml` package list (`include = ["karma*", "karma_web*"]`), so it works only through `pythonpath = ["."]`. Recommended: move to `research/` or `tools/` and keep only `karma_ml/hwr/recognizers.py` as the runtime package (rename it to something like `karma_ml/readers/`).

### 4. Hardcoded machine paths
`D:/KARMA_DATA` defaults: karma_web/config.py:25, karma_ml/hwr/recognizers.py:31, layout/train_doclaynet.py:23, theory/onnx_models.py:18, scripts/extract_cbse.py:10, scripts/start_karma.ps1:5-7, fetch_data.sh:6. `[redacted local machine path]` defaults: ocr_bakeoff/candidates.py:17,19, make_pages.py:8,444, score.py:9,518, run.py:21. `.claude/launch.json` and `.claude/settings.json` also carry absolute paths (untracked/modified, not part of the product). The default `app_dir` in `Settings` (the main app config) points at a drive that may not exist on a new machine, and the active environment already uses C:, so the two defaults disagree. Fix: require `KARMA_DATA`/`KARMA_APP_DIR` or default to `./.karma_data`.

### 5. API routes without a frontend caller
75 routes; 72 are covered by api.ts. Uncalled: `GET /admin/readers`, `GET /schemes/{sid}`, `POST /booklets/{bid}/pages/{n}/withdraw`. `api.newScheme` is defined but never used, so `POST /exams/{eid}/schemes` has no UI path (scheme creation goes through `scheme-pdf` upload and `PUT`). These may be intentional (admin diagnostics, API-only), so confirm before removal.

### 6. Dependencies
Every pin in requirements.txt is imported or needed at runtime: uvicorn (server CLI), python-multipart (FastAPI form uploads), httpx (TestClient), PyYAML (recognizers). `pytest` is listed in the runtime file and belongs in the `dev` extra (pyproject already has it). `anthropic` serves only the opt-in `vision_marker` (item 23). In requirements-ml.txt, `safetensors` and `onnx` are never imported directly (`safetensors` is a transitive dep of transformers; `onnx` may be needed by `torch.onnx.export`), so treat as optional rather than dead. `pyproject.toml` has `dependencies = []`, so `pip install .` installs nothing and the pins are the only truth.

### 7. Committed artefacts
Tracked in git: `graphify-out/graph.json` (about 1.9 MB), `graph.html` (about 1.9 MB), `.graphify_partition_cache.json`, `manifest.json`, labels/state files, about 4 MB in total. This is generated output and is rewritten whole on each rebuild, and it is the largest content in the repo (168 tracked files; the next biggest is `frontend/package-lock.json`, 96 KB). `.claude/settings.json` is tracked and modified. `.gitignore` correctly excludes pdf/onnx/pt/dist/node_modules; `__pycache__` directories exist on disk but are ignored. `data/theory_eval_seed.tsv` is a tiny developer-written seed, which is fine.

## Suggested removal order (lowest risk first)
1. Delete `Gate4` model plus a drop-table migration; fix the db.py:245 docstring.
2. Delete `jobs.py`, `ingest.py`, `registration.py`, `moderation.py`, `confirm_receipt` and the matching acceptance tests (or rebuild them on the web layer).
3. Remove `api.newScheme`; decide on the three uncalled routes.
4. Move `layout/`, `ocr_bakeoff/`, `theory/` (+ `scoring/theory.py`, `data/theory_eval_seed.tsv`), `hwr/benchmark.py` and `TrOCRLines` into a `research/` area; parametrise paths.
5. Replace hardcoded `D:/` and `[redacted local machine path]` defaults.
6. Untrack `graphify-out/` (or keep only GRAPH_REPORT.md).
7. Move `pytest` to dev extras and `anthropic` to an optional extra.
