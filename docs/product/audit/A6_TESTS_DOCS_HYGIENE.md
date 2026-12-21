# A6 Audit: tests, docs drift, repo hygiene

Scope: `the local KARMA workspace\CBSE` (HEAD `5d2113c`, branch `main`, 14 commits). Read-only. No repo file edited, no CLAUDE.md opened, no installs, pytest not run (counts are static).

## Summary table

| Area | Finding | Severity |
|---|---|---|
| Tests | 4 API routes have no test reference (logout, withdraw, not-counted, regions remove) | Medium |
| Tests | Real-model tests are env-gated (`KARMA_RUN_MODELS=1`); default run never loads ONNX or TexTeller | Medium |
| Tests | Heavy stubbing of the model/PDF layer (processing._model, pdfs.text_layer, call_claude) | Medium |
| Tests | ~13 frontend pages/components have no test file reference (ExamPage, MarkingPage, ResultsPage, UsersPage, ...) | Medium |
| Tests | Hard-coded `[redacted local machine path]` truth file makes a bake-off test silently skip on any other machine | Low |
| Docs | "No git repository" / "nothing committed" claims (3 places) are false: repo has 14 commits | High |
| Docs | Gate 4 still described as live approval gate in PROGRESS_REPORT and PROJECT_MAP (removed by D27) | High |
| Docs | Demo users in INSTALL_WINDOWS are examiner/reviewer/moderator; seed creates admin/teacher/scanner | High |
| Docs | Stale test counts (72, 48, 16, 11, 15) vs SESSION (119, 27) | Medium |
| Docs | Wrong repo path `[redacted local machine path]` | Medium |
| Code | `karma/marking/scheme.py` still has the independent `review()` step that D27 removed | Medium |
| Hygiene | graphify-out/ (10 files, ~4 MB incl. graph.json and graph.html) tracked; cache files not ignored | Medium |
| Hygiene | No README, LICENSE, CI config, Python lockfile; pyproject declares no dependencies | Medium |
| Hygiene | D:/ and [redacted local machine path] hard-coded defaults in ~20 places | Medium |
| Hygiene | .gitignore lacks `.claude/settings.local.json`, `*.db`, `.env`, `*.log` | Low |

---

## 1. Tests

### 1.1 Inventory
- 17 pytest modules under `tests/`, about 165 `def test_` functions statically (parametrize expansion not counted; not run).
- 5 vitest files under `frontend/src/__tests__/` with 27 `it`/`test` calls.
- No duplicated test function names across `tests/*.py`.

### 1.2 Weak tests
- Assertion density is lowest in `tests/test_markers.py` (4 tests, 7 asserts), `tests/test_maths_limits.py` (5 tests, 6 asserts) and `tests/test_config_limits.py` (2 asserts across 17 parametrized cases; `test_defaults` at line 23 is the only default check). Not wrong, but thin.
- No test is assertion-free (awk scan over all `tests/*.py`).
- Stub-heavy tests, where the real component is replaced:
  - `tests/test_maths_stage.py:55-72` replaces the maths reader with `StubMaths` and `_Text`, and monkeypatches `processing._model` (line 72).
  - `tests/test_documents.py:67-68` and `:80-81`: `_StubModel` via `processing._model`.
  - `tests/test_autoscore.py:43-44`: stub model.
  - `tests/test_texteller_reader.py:136`: fake tokenizer `NS(decode=lambda ...)`. The real TexTeller path lives only behind the env gate (line 149).
  - `tests/test_scheme_marks.py:183, 202, 300, 315, 330`: `karma_web.pdfs.text_layer` returns a constant `ENGLISH_KEY`. Real PDF text extraction of the key is exercised only in `tests/test_web_api.py:70` (demo PDF), so the scheme-from-PDF path is mostly unit-tested with a constant.
  - `tests/test_scheme_marks.py:316`: `paper_max` patched to `Fraction(15)`.
  - `tests/test_vision_marker.py:98-107`: `call_claude` replaced (no live call). Good for safety, but the real HTTP shape is not tested.

### 1.3 Skipped tests and why
| Location | Mechanism | Reason |
|---|---|---|
| `tests/test_scoring.py:148` | `skipif KARMA_RUN_MODELS != 1` | loads ONNX DeBERTa and MiniLM |
| `tests/test_texteller_reader.py:149` | `skipif KARMA_RUN_MODELS != 1` | loads TexTeller (about 10 min CPU) |
| `tests/test_texteller_reader.py:121, 130` | `importorskip torchvision / torch` | optional ML deps |
| `tests/test_texteller_reader.py:155-158` | `pytest.skip` | no bake-off reference outputs in `DATA/bakeoff` |
| `tests/test_latex_linear.py:91-93` | `pytest.skip` if file missing | `TRUTH = [redacted local machine path]` (line 12) |

- SESSION.md reports "1 skipped" but does not say which one. The latex truth-file skip is the likely candidate on a clean clone (unverified without running pytest).
- `tests/test_maths_stage.py:263` has "skipped" in its name, but it does not skip. Naming only.

### 1.4 API routes with no test reference
Method: literal search of the final path segment across `tests/*.py`. Heuristic, so treat as indicative.

| Route | File:line | Status |
|---|---|---|
| POST `/api/auth/logout` | `karma_web/api.py:323` | no test |
| POST `/api/booklets/{bid}/pages/{page_no}/withdraw` | `karma_web/api.py:853` | no test |
| POST `/api/booklets/{bid}/questions/{qid}/not-counted` | `karma_web/api.py:1047` | no test (core `set_not_counted` is in `karma/marking/workspace.py:124`, tested through acceptance only if called there) |
| POST `/api/regions/{rid}/remove` | `karma_web/api.py:964` | no test |

All other 71 routes have at least one literal reference in `tests/`. Coverage depth varies, for example `/api/exams/{id}/xlsx` appears only once.

### 1.5 Core behaviour with no direct test
Module-name search over `tests/*.py` returned zero hits for:
- `karma_web/purge.py` (D31 permanent delete). Reached only through `POST /api/exams/{eid}/delete` (`karma_web/api.py:1251`, exercised at `tests/test_roles_workflow.py:271-297`). No direct test of the backup or purge logic. This is destructive code.
- `karma_web/shadow_store.py`, `karma_web/storage.py`.
- `karma_ml/hwr/benchmark.py`, `karma_ml/hwr/metrics.py` (CER/WER), `karma_ml/layout/export_onnx.py`, `karma_ml/layout/train_doclaynet.py`, `karma_ml/ocr_bakeoff/make_pages.py`, `karma_ml/theory/eval_nli.py`.

Thinly tested (only one test file mentions the module name):
- `karma/capture/ingest.py`, `karma/capture/registration.py`, `karma/marking/moderation.py`, `karma/scoring/shadow.py`, `karma/scoring/theory.py`, `karma_web/vision_marker.py`, `karma_web/xlsx.py`.

Frontend pages and components with no test file reference (grep for component name in `frontend/src/__tests__/`):
- Pages: `AuditPage`, `CapturePage`, `ExamPage`, `MarkingPage`, `ReportPage`, `RescansPage`, `ResultsPage`, `SettingsPage`, `UsersPage`.
- Components: `PageImage`, `PageViewer`, `SchemeEditor`, `Snippet`.
- `roles.test.tsx` covers nav visibility only (role tabs, Gate 4 absence). Role-gated actions per page are not tested.

### 1.6 Duplicated coverage (concern overlap, not identical tests)
- Role 403 matrix appears in `tests/test_web_api.py:246` (`test_role_permissions`) and `tests/test_roles_workflow.py:60-75, 169-172`.
- Full upload-to-marksheet flow: `tests/test_web_api.py:136` and again in `tests/test_documents.py`.
- Stub reader fixtures duplicated in `tests/test_maths_stage.py:55-72` and `tests/test_texteller_reader.py:61-70`.
- Acceptance AT-xx tests in `tests/test_acceptance.py` repeat scenarios in `tests/test_web_api.py` (for example zero vs blank, OR referral).

### 1.7 Tests that may not match current decisions
- `tests/test_web_api.py:266` asserts `/api/gate4` 404 (good, intentional).
- `karma/fixtures/q21a.py:52` calls `s.review("second_reviewer")`, so the fixture encodes the removed D27 independent-review step (see 3.4).

---

## 2. Docs drift (docs/*.md, excluding CLAUDE.md)

| # | Doc file:line | Claim | Actual truth |
|---|---|---|---|
| 1 | `docs/MEMORY.md:18` | "No git repository." | `.git` exists; 14 commits on `main`, HEAD `5d2113c` (2026-12-21). |
| 2 | `docs/PROGRESS_REPORT.md:196` | "Git commit. The repository is initialised; nothing is committed yet." | Stale, as above. |
| 3 | `docs/PROJECT_MAP.md:113` | "Git has been initialised, but nothing is committed." | Stale, as above. |
| 4 | `docs/PROGRESS_REPORT.md:12` | Machine scoring hidden "until 'gate 4' is formally approved." | Gate 4 removed (D27, `docs/DECISIONS.md:74-78`). Per-exam AI setting, `karma_web/api.py:443`. |
| 5 | `docs/PROGRESS_REPORT.md:69` | Shadow store "hidden until gate 4 is authorised." | Stale. Same as 4. |
| 6 | `docs/PROGRESS_REPORT.md:206, 212, 255` | Independent reviewer locks scheme; "hidden until Gate 4." | Stale; single admin activates (`karma_web/api.py:672`). |
| 7 | `docs/PROGRESS_REPORT.md:244` | Scheme "reviewed by the independent reviewer account and signed by admin." | Reviewer role removed; roles are admin/teacher/scanner (`karma/access.py:16-19`). |
| 8 | `docs/PROJECT_MAP.md:48` | `shadow.py` "hidden until gate 4." | Stale. |
| 9 | `docs/PROJECT_MAP.md:83` | "until gate 4 is approved." | Stale. |
| 10 | `docs/INSTALL_WINDOWS.md:53-54` | Demo users: `admin`, `scanner`, `examiner`, `reviewer`, `moderator`; admin handles "gate 4". | `scripts/seed_demo.py:23-24` creates only `admin`, `teacher`, `scanner`. Role names are wrong. |
| 11 | `docs/INSTALL_WINDOWS.md:82, 84` | "reviewer → Mark reviewed"; "examiner → Start evaluation". | Stale terms; reviewer removed; teacher evaluates. |
| 12 | `docs/INSTALL_WINDOWS.md:17` | `cd [redacted local machine path]` | Actual repo: `the local KARMA workspace\CBSE`. |
| 13 | `docs/PROGRESS_REPORT.md:23` | Code at `[redacted local machine path]` | Wrong path (see 12). |
| 14 | `docs/MEMORY.md:4` | "Tests: pytest (to be installed in T001)." | Stale. pytest is pinned in `requirements.txt:16`; T001 is done (`docs/TASKS.md:8`). |
| 15 | `docs/PROGRESS_REPORT.md:238` | "pytest 72 passed, 1 skipped; vitest 16 passed" | Superseded by `docs/SESSION.md:18` (119 passed, 1 skipped; vitest 27). Unverified without running. |
| 16 | `docs/PROGRESS_REPORT.md:139` | "48 passed, 1 skipped; with real models 49" | Old run. Same as 15. |
| 17 | `docs/TASKS.md:28` | "tests/test_web_api.py (15), frontend vitest (11)" | 16 test defs in `test_web_api.py`; 27 vitest `it`/`test` calls. |
| 18 | `docs/MODULES.md` row M11 | "Versioned, signed, second-reviewed schemes" and "review, sign in web" | Web has no review step (`karma_web/api.py` has no `/review` route; `tests/test_web_api.py:180` asserts 404). Core `review()` remains (see 3.4). |
| 19 | `docs/MODULES.md` row M24 | "planned" | `karma_web/config.py` settings and `tests/test_config_limits.py` exist; status is partial. |
| 20 | `docs/ARCHITECTURE.md:17, 23-24` | "examiner confirms", "examiner draws answer regions" | Terminology: teacher (D27). |
| 21 | `docs/DATABASE.md:36` | Migration says "examiner/moderator → teacher" | Historical and correct; keep. |
| 22 | `docs/DECISIONS.md:61` | "scheme authoring/signing stays with admin + independent reviewer" | Superseded by D27 (`docs/DECISIONS.md:76`). Mark as superseded inline. |
| 23 | `docs/PROJECT_SPEC.md:47, 70, 79` | REQ-M2 second reviewer, REQ-W6 blind second examiner, REQ-D2 two examiners + adjudicator | Source spec from the Vendoe report. Conflicts with D27 (CLAUDE.md role rule, not opened here). Add a "superseded by D27" note; do not silently edit the source requirements. |
| 24 | `docs/PROJECT_SPEC.md:15` | REQ-S4 "Four gates, each approved separately" | Source spec; Gate 4 removed per D27. Same treatment as 23. |
| 25 | `docs/KARMA_PROJECT.md:74` | `D:/KARMA_ENV/Scripts/python -m pytest -q` | Machine-specific but documented; acceptable. |

Code truths used above: `karma/access.py:16-19` (three roles); `karma_web/api.py:323` (logout route), `:443` (per-exam AI), `:672` (activate, single admin); `karma_web/db.py:295-303` (legacy `Gate4` table kept read-only); `karma_web/migrations/versions/5f02b72ed917_gate4_revocation.py` (legacy migration).

Docs that are accurate on checks I made: `docs/API_INDEX.md:6, 47` (gate4 removed, 404 for removed paths) and `docs/DATABASE.md:19` (gate4 marked LEGACY).

---

## 3. Code-side items noticed while auditing

3.1 `karma/marking/scheme.py:107-112` still implements `review(reviewer)` with an "independent of the author" check, and `:131` records admin as reviewer and signer. The web layer removed the step; core keeps it. Decide: keep as legacy or delete.

3.2 `karma/fixtures/q21a.py:52` calls `s.review("second_reviewer")`. The fixture encodes the removed step.

3.3 Message strings still use "examiner": `karma/export.py:37` ("examiner sign-off missing"), `karma/marking/totals.py:65` ("lead examiner"), and `karma/marking/workspace.py` argument names. Cosmetic, but they contradict D27 wording.

3.4 `karma_web/db.py:295` keeps a legacy `Gate4` model. Intentional (documented), no runtime use.

---

## 4. Repo hygiene

### 4.1 git status and tracked content
- `git status --short`: ` M .claude/settings.json` (tracked, modified), `?? .claude/launch.json` (untracked).
- `.claude/settings.json` configures hooks: top-level keys include `PreToolUse` and `SessionStart` with command entries. Keys only; content not read.
- `.claude/launch.json` defines one dev-server configuration (`runtimeExecutable`, `runtimeArgs`, `port`). Keys only.
- 168 tracked files. Largest tracked:
  - `graphify-out/graph.json` (1932 KB) and `graphify-out/graph.html` (1868 KB).
  - `graphify-out/.graphify_partition_cache.json` (76 KB), `manifest.json` (32 KB), `GRAPH_REPORT.md` (24 KB).
  - `graphify-out/.graphify_build_state.json`, `.graphify_labels.json`, `.graphify_labels.json.sig`, `.graphify_labels.pending.json`, `.graphify_root`: cache and state files tracked.
- `frontend/package-lock.json` (96 KB): tracked, appropriate.
- No tracked PDFs, ONNX, PT/PTH, parquet, binaries or `__pycache__`. `.pytest_cache/` exists on disk but is untracked and ignored.

### 4.2 .gitignore gaps
Current `.gitignore`: `__pycache__/`, `*.pyc`, `.pytest_cache/`, `*.egg-info/`, `.venv/`, `*.pdf`, `*.parquet`, `*.onnx`, `*.pth`, `*.pt`, `runs/`, `graphify-out/cache/`.
- `graphify-out/.graphify_*` state and cache files are tracked, while `graphify-out/cache/` is ignored. Either ignore the `.graphify_*` cache files or document the choice.
- Not ignored: `.claude/settings.local.json`, `*.db`/`*.sqlite`/`karma.db`, `.env`, `*.log`, `*.bak`. The live DB is under D:, but the `KARMA_APP_DIR` fallback could land inside the repo.
- Root has no `node_modules` rule (only `frontend/.gitignore`); acceptable since root has no Node project.

### 4.3 Documentation and project metadata
- No `README.md` at repo root (checked).
- No `LICENSE`.
- No `.github/` (no CI).
- No Dockerfile, Makefile or Python lockfile.
- `pyproject.toml:4-8`: `requires-python = ">=3.12"` but docs and `requirements.txt:1` say tested on Python 3.13.17. `dependencies = []` with a comment pointing to requirements files.
- `requirements.txt:16` pins `pytest==9.2.0` and `:17` pins `anthropic==2.23.0` in the runtime list. Test-only and optional vendor SDK in runtime reqs.
- `requirements.txt` pins everything exactly (good), but `requirements-ml.txt:1-2` depends on an extra CPU index URL, so setup is not reproducible from requirements alone.
- `frontend/package.json` uses caret ranges with a committed lockfile (acceptable). Some versions are unusual (`typescript ^7.1.2`, `vitest ^5.1.2`, `vite ^8.4.4`); confirm they exist for the team.

### 4.4 Hard-coded paths (portability)
Defaults that point to the author's machine or D: drive:
- `karma_web/config.py:25` default `D:/KARMA_DATA/app`.
- `karma_ml/hwr/recognizers.py:31` default `D:/KARMA_DATA`.
- `karma_ml/theory/onnx_models.py:18` default `D:/KARMA_DATA`.
- `karma_ml/layout/train_doclaynet.py:23` default `D:/KARMA_DATA`.
- `karma_ml/ocr_bakeoff/candidates.py:17` default `[redacted local machine path]`; `:19` `LLAMA_DIR` default `[redacted local machine path]`.
- `karma_ml/ocr_bakeoff/run.py:21`, `make_pages.py:444`, `score.py:518`: same [redacted local machine path] default.
- `karma_ml/hwr/benchmark.py:7` and `karma_ml/layout/export_onnx.py:4` (docstring examples).
- `karma/fixtures/q21a.py:4` (docstring path to a real CBSE PDF on D:).
- `tests/test_latex_linear.py:12` `TRUTH = [redacted local machine path]`.
- `scripts/start_karma.ps1:4` default `-Python D:\KARMA_ENV\Scripts\python.exe`; `:7` `D:\KARMA_DATA\app`.
- `scripts/fetch_data.sh:6` `${KARMA_DATA:-/d/KARMA_DATA}`.
- `scripts/extract_cbse.py:16`, `scripts/make_hwr_smoke.py:44`, `scripts/seed_demo.py:3`, `scripts/set_simple_passwords.py:5`, `scripts/benchmark_marking.py:10`: D: paths in usage or defaults.

### 4.5 Windows-only parts
- `scripts/start_karma.ps1` (PowerShell), `scripts/fetch_data.sh` (needs Git Bash, `/d/` mount), and INSTALL_WINDOWS.md only. No POSIX start script; the app itself is likely portable but untested off Windows.

---

## 5. Recommended next actions (not executed)
1. Fix the false "no git / nothing committed" statements (MEMORY.md:18, PROGRESS_REPORT.md:196, PROJECT_MAP.md:113).
2. Mark Gate 4 and reviewer text as superseded by D27 in PROGRESS_REPORT, PROJECT_MAP, INSTALL_WINDOWS, MODULES M11, PROJECT_SPEC (add notes, do not delete source requirements).
3. Correct demo users in INSTALL_WINDOWS.md:53-54 to match `scripts/seed_demo.py:23-24`.
4. Add tests for logout, withdraw, not-counted, regions remove, and `purge.py` (backup and delete).
5. Decide the fate of `karma/marking/scheme.py` `review()` and `karma/fixtures/q21a.py:52`.
6. Untrack `graphify-out/.graphify_*` cache/state files; decide whether `graph.json`/`graph.html` stay tracked.
7. Add a root README, LICENSE decision, and `.gitignore` entries for `.claude/settings.local.json`, `*.db`, `.env`, `*.log`.
8. Replace hard-coded `D:/` and `[redacted local machine path]` defaults with a single env-driven config, and make the latex truth-file test use a repo-relative fixture or an explicit env var.
9. Run `pytest -q` and `npm test` once to replace the static counts above with measured numbers (not done here).
