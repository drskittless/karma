# Phase 1 result: hand-over to Phase 2

*Completed 2026-12-21. Repo `the local KARMA workspace\CBSE`, branch `restructure/phase1`, 24 commits on top of tag `pre-restructure` (= `main` @ `5d2113c`). **Not merged yet**: merging to `main` waits for the user's go. The plan was [PHASE1_RESTRUCTURE_PLAN.md](PHASE1_RESTRUCTURE_PLAN.md).*

The repo is smaller and behaves the same. No features were added. Golden snapshots of routes, OpenAPI and permissions were taken from the old `api.py` and stayed identical through the split.

## 1. What changed

| Commit | Change |
|---|---|
| c733de9 | Graphify dropped: `graphify-out/` (~4 MB) and its hooks. `.claude/settings.json` is now `{}` |
| 2d19d59 | Cloud (Claude) vision marker removed: module, processing branch, `anthropic` dependency, its benchmark and tests. The UI now says AI suggestions are local |
| 45a74bb | Unused spec stubs deleted: `karma/jobs.py`, `capture/ingest.py`, `capture/registration.py`, `marking/moderation.py`, `export.confirm_receipt` |
| a79a859 | Legacy `gate4` table dropped. New migration `b3c91d4e7a52`; its downgrade restores the table |
| 9b7cd67 | Dead frontend code (`newScheme`, `reload`) removed and "Examiner" wording fixed |
| 32c1210 | Experiments moved to `research/`: layout, theory (incl. `scoring/theory.py`), OCR bake-off, HWR benchmark/metrics/smoke, TrOCR. They have their own tests, `requirements.txt` and fetch script |
| 5aece2d | `karma/paths.py`: one place resolves data, app and model folders. `start_karma.ps1 -Api` added. `.claude/launch.json` committed, with the Python path taken from env |
| c50d7bd | `set_simple_passwords.py` refuses to run without `--local-demo` plus a local SQLite DB, and prints to stdout only. `KARMA_DATA/app/demo_users.txt` deleted (approved) |
| 4a1d02e | Requirements split into runtime, `-ml` (torch/transformers for TexTeller), `-dev` and `research/`. `pyproject` extras added. `.gitignore` hardened |
| c2dba45 | Golden tests: `tests/test_route_inventory.py` and `tests/golden/{routes,openapi,permissions}.json` |
| 36ed373 … b121248 | `karma_web/api.py` split from 1,909 lines to 48. The shared code moved to `deps`, `errors`, `uploads`, `schemas`, `views`, `scheme_flow`, `workspace_ops` and `spa`, and the routes into 10 routers. App state lives on `app.state` |
| ad79e72 | Repo `docs/` rewritten as 7 current technical docs plus a root `README.md`. The unique old content was copied to `KARMA_DOCS/reference/` |
| fcd2f14 | Root `CLAUDE.md`, 18 folder `CLAUDE.md` files and 5 `.claude/agents` (architect and security-reviewer on Opus; builder, scribe and git-clerk on Sonnet) |
| 3ea8588 | Opus review fixes (see §5) |

Routes by router (74 under `/api`, unchanged):

| Router | Routes |
|---|---|
| system | 4 |
| auth | 3 |
| users | 3 |
| exams | 12 |
| schemes | 7 |
| documents | 4 |
| capture | 12 |
| marking | 15 |
| machine | 6 |
| results | 8 |

## 2. Tree now

```
CBSE/
  README.md  CLAUDE.md  .claude/{agents/, launch.json, settings.json={}}
  karma/        pure rules: access, audit, domain, export, paths · capture/ marking/ scoring/ fixtures/
  karma_web/    api.py (create_app) · deps errors uploads schemas views scheme_flow workspace_ops spa
                db state auth config processing reading autoscore shadow_store storage pdfs xlsx purge migrate demo
    routers/    system auth users exams schemes documents capture marking machine results
    migrations/ Alembic chain, head b3c91d4e7a52
  karma_ml/hwr/ runtime readers only (PP-OCRv5, TexTeller, manifest checks)
  frontend/     React 19 + Vite + Tailwind SPA
  tests/        pytest + golden/
  scripts/      start_karma.ps1, seed_demo, set_simple_passwords (guarded), demo_reconcile, fetch_data.sh, extract_cbse
  research/     layout/ theory/ ocr_bakeoff/ hwr/ tests/ (not production; never imported by karma*)
  docs/         README ARCHITECTURE API DATABASE DEVELOPMENT MODELS_AND_DATA DECISIONS
```

Phase 2 slots, from the plan:
- `karma/scoring/question.py`
- `karma_web/marker/`
- `karma_ml/eval/`: metrics pulled out of `research/ocr_bakeoff/score.py`
- `scripts/eval/` and `scripts/groundtruth/`

## 3. Verification (final, at 3ea8588)

| Check | Result |
|---|---|
| pytest main suite | **281 passed, 0 skipped, 0 failed**. The baseline was 307 passed / 2 skipped; 38 tests were removed or moved as planned, and 3 golden, 1 SPA and 8 paths tests were added |
| `research/tests` (`PYTHONPATH=.`) | 27 passed, 2 skipped (the 2 need `KARMA_RUN_MODELS=1`) |
| `research/tests` with `KARMA_RUN_MODELS=1` | 28 passed, 1 failed, 13 min. The real TexTeller tests pass. `test_theory.py::test_real_models_load_and_score_shapes` fails because the theory models (all-MiniLM-L6-v2, nli-deberta-v3-xsmall) were never downloaded to `KARMA_DATA/models`, and the old default `D:/KARMA_DATA` doesn't exist. This is an environment gap, not caused by Phase 1 |
| Frontend | typecheck OK, vitest 27 passed, build OK |
| Goldens (routes, OpenAPI, permissions) | identical from c2dba45 to HEAD, never regenerated |
| Alembic | fresh DB → head. A copy of the live `karma.db` migrated `a27e0fe7a251 → b3c91d4e7a52`. Downgrade restores `gate4` (7 columns) and upgrade works again |
| Live smoke | Real `uvicorn` via `start_karma.ps1 -Api`, scratch data, real models read-only. Results below |
| Leftover grep | `graphify, anthropic, vision_marker, gate4, trocr, D:/KARMA, [redacted local machine path]` appear only in history notes and in the test that asserts gate4 is gone |
| Opus reviews | Architecture: no HIGH/MED; split identical line for line. Security: no permission change; 1 MED + 6 LOW, fixed or deferred (§5) |

Live smoke results:
- SPA 200, `/api/health` 200, unknown `/api` path 404.
- Admin, teacher and scanner each log in with the right role. The scanner gets 403 on scheme, results and audit. The teacher can't see an unassigned exam (403).
- BK0001 went upload → processed (18.7 s) → blank page confirmed → released → teacher step marks → total 3/4, recomputed server-side → sign-off → publish.
- Audit chain `verified: true` (33 entries).

**The live `KARMA_DATA/app/karma.db` has not been migrated.** That happens, with an automatic backup, the next time the user starts the app.

## 4. New and changed environment variables

| Variable | Meaning |
|---|---|
| `KARMA_DATA_DIR` | Data root. Resolution order: this, then the deprecated `KARMA_DATA`, then the parent of `KARMA_APP_DIR`, then `<repo>/../KARMA_DATA`. The old default was `D:/KARMA_DATA`. The path is made absolute; a path under OneDrive is refused (K6) |
| `KARMA_APP_DIR` | DB and storage. Default `<data>/app` |
| `KARMA_MODELS_DIR` | Model weights + `MANIFEST.tsv`. Default `<data>/models` |
| `KARMA_PYTHON` | Interpreter for `start_karma.ps1`. Default `..\KARMA_ENV\Scripts\python.exe`, then `python` |
| `KARMA_UPDATE_GOLDEN=1` | Regenerate `tests/golden/`; review the diff |
| `KARMA_RUN_MODELS=1` | Now only affects `research/tests` |
| `KARMA_LLAMA_CPP` | Research only: path to `llama-server.exe` |
| `KARMA_HWR_MODEL=trocr` | **No longer valid.** The app reports the text reader as unavailable |

## 5. Deferred to Phase 2 (not fixed in Phase 1)

From the audit (detail in `../audit/A2`–`A5`):
- **A2 HIGH**
  - The release/export flag after add-after-release.
  - The scheme fingerprint is never compared on load.
  - Replay uses the current exam config, and `load()` has no error handling.
  - The audit table is fully loaded and replayed on every command.
- **A2 MEDIUM**
  - `"3 5"` → 15.
  - Unbounded expand.
  - `(x²−1)/(x−1)` gives NOT_EVIDENCED.
  - `int(1.9)`.
  - Duplicate step ids.
  - `blank_confirmed` survives a rescan.
  - Export writes `"3/2"`.
  - The receipt token is unkeyed.
  - A reused op_id silently no-ops.
  - `expected_pages=0`.
  - FIRST_ATTEMPTED order.
  - No `verify_step` try/except.
- **A3**
  - Login throttling.
  - Sessions survive a password reset.
  - PDF-bomb render size.
  - CSV formula injection.
  - No encryption at rest, including purge backups.
  - `view_audit` is never checked server-side.
- **A4**
  - Orientation: 3 passes, no 180°.
  - Line fusion.
  - One bad crop kills the maths stage, which then retries forever.
  - No inference timeout during model load.
  - The global lock is held during load.
  - Overconfidence.
- **A5**
  - The ExamPage poll wipes edits.
  - `prompt()` passwords.
  - The OR fallback to option A.
  - A 401 leaves the user signed in.
  - A health failure blanks the dashboard.
  - Accessibility gaps.
- **API renames:** the `examiner`/`reviewer` JSON keys should become teacher terms.

New from the Phase 1 reviews:
- **Model files can load unverified, and the fetched model list goes to the wrong place.**
  - The manifest is **optional** for PP-OCRv5 (`verify_model_files(required=False)`), and there is no `refuse_unlisted_files` for it.
  - `scripts/fetch_data.sh` writes its model list (`MANIFEST.tsv`) to `<data>/MANIFEST.tsv` with `models/…` paths, but the readers check `<data>/models/MANIFEST.tsv`.
  - It does not fetch TexTeller.
  - Downloads aren't pinned to a revision.
- **TrOCR research loader** (`research/hwr/trocr.py`): it needs `local_files_only`, `use_safetensors` and a manifest check.
- **`get_file`:** validate `sha` against `^[0-9a-f]{64}$` before the operation-log `LIKE` lookup (a cheap DoS on SQLite).
- **Direct role checks:** six handlers compare `u.role` directly instead of using `need()`: `admin_readers`, `audit_view`, `booklets`, `exam_detail`, `exam_documents` and `get_file`. They are recorded in `tests/golden/permissions.json`.
- **`set_simple_passwords.py`:** it still assigns the demo teacher and scanner to **every** exam, as originally requested. The reviewer suggested demo exams only. This is the user's call.
- **Packaging:** a non-editable `pip install` would need `KARMA_DATA_DIR` set (documented). Alembic scripts in a packaged install are unverified. `requirements-ml.txt` needs the CPU index URL on Linux.
- **Speed:** `start_karma.ps1 -Api` runs uvicorn with `--reload`, which suits development, not timing runs.

Fixed in 3ea8588:
- OneDrive refusal plus absolute paths.
- The password script rejects network DB paths and doesn't re-enable disabled accounts.
- `seed_demo.py` no longer writes `demo_users.txt`.
- `.gitignore` covers `*.db.bak-*`, `*.sqlite*`, `*.safetensors`, `.env.*` and `demo_users.txt`.
- `fetch_data.sh` uses the same data-folder order as the app.

## 6. Lost acceptance coverage

- **AT-07** (checksum mismatch not acknowledged), **AT-08** (duplicate job runs once) and **AT-19** (re-evaluation keeps the original) have no test now. Their stubs were deleted.
- **AT-04** (reused booklet ID quarantined) is partly covered by `tests/test_web_api.py`. An unknown ID is not tested.
- **AT-20** is tested only in `research/tests`.

Phase 2 should re-add tests for whichever of these it builds.

## 7. Next steps

1. The user reviews the `restructure/phase1` branch and says go. Then it is merged into `main`; it is not pushed unless asked.
2. The user pastes [../prompts/PHASE2_BUILD_PLANNING_PROMPT.md](../prompts/PHASE2_BUILD_PLANNING_PROMPT.md) into the phase2-build session. It plans first and implements only after approval.
