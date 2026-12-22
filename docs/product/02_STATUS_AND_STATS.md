# KARMA: current status and stats

*Snapshot 2026-12-21, updated after Phase 1. Repo `the local KARMA workspace\CBSE`: `main` @ `5d2113c` (tag `pre-restructure`); Phase 1 branch `restructure/phase1` @ `3ea8588`, not merged yet. What Phase 1 changed: [plans/PHASE1_RESULT.md](plans/PHASE1_RESULT.md).*

Dead, unused and incorrect code is flagged **once**, in [audit/00_AUDIT_SUMMARY.md](audit/00_AUDIT_SUMMARY.md), with detail in A1–A6. It is not repeated here.

## 1. Headline

- **Workflow core: built and tested.** Covers capture → reconcile → scheme → step marking → sign-off → publish.
- **Recognition:** maths is partly built; theory and English are not built.
- **Automated marking (AI sets marks):** not built, because the current design is suggest-only.
- **Accuracy on real CBSE handwriting:** unmeasured.

## 2. What has been done

| Area | State | Notes |
|---|---|---|
| Three-role access + exam assignments | Done | Server-enforced; audit found no cross-exam access |
| Exams, uploads, scheme drafting from PDF, versioned scheme activation | Done | Exact marks (Fraction ticks); validated activation |
| Booklet capture, checksums, reconciliation, rescan supersede, release | Done | One HIGH bug (see audit) |
| Teacher workspace: step marks, refer, OR adjudication, sign-off | Done | Idempotent ops, concurrent-edit checks |
| Totals, publish/return, XLSX export, exam close/reopen/purge | Done | |
| Hash-chained audit log | Done | |
| PP-OCRv5 page reading, orientation, Q-number markers | Done | Orientation 44/45 on the topper sheet; Q-number suggestions 1 right, 2 wrong; 180° not handled |
| Maths reading (TexTeller) + LaTeX → linear | Done | Bake-off winner (see §5) |
| Machine draft scoring for maths (SymPy) | Done, suggest-only | Confident only for "award"; MCQ auto-check 0/20 on topper sheet |
| Claude vision marker | **Removed in Phase 1** | Local models only (K6) |
| Theory marking (MiniLM + NLI) | Experiment, not wired | Moved to `research/theory/` in Phase 1 |
| Layout detection model | Experiment, not wired | Moved to `research/layout/` in Phase 1 |
| English/language marking | Not started | |
| Durable jobs (M23) | Thin | Persistent SQLite queue and a supervised worker process; one machine, no distributed queue |
| Security for real data (MFA, centre isolation, encryption) | Not started | Repo task T022 |

**Repo task ledger** (`CBSE/docs/TASKS.md`): 40 tasks (T000–T039). 34 done, 2 blocked, 3 to-do, 1 dropped.
- Blocked: T021 (handwriting benchmark), T038 (validation gate).
- To-do: T022 (security), T023 (PostgreSQL), T024 (theory rubric editor).
- Dropped: T036.

**Repo module register (M01–M24):**
- Done: M02, M03, M04, M05, M11, M15, M17, M18, M22, M23.
- Partial: M01, M07, M08, M09, M10, M12, M13, M14, M16.
- Not started: M06, M19, M20, M21.
- Partial via config: M24.

Note: Phase 1 deleted the old repo `docs/` (including `TASKS.md` and the module register above) and wrote 7 current technical docs. The old files are kept in `reference/` and in tag `pre-restructure`. KARMA_DOCS remains the product source of truth.

## 3. Code stats

| Part | Before Phase 1 (LOC) | After Phase 1 (files / LOC) |
|---|---|---|
| `karma/` core (pure Python) | 1,648 | 19 / 1,413 |
| `karma_web/` FastAPI shell (incl. migrations) | 5,605 (api.py alone 1,909) | 47 / 5,668 (api.py 48; 10 routers) |
| `karma_ml/` | 2,562 | 3 / 484 (runtime readers only) |
| `research/` (not production) | — | 21 / 2,524 |
| `frontend/src` React/TS (excl. tests) | 2,465 | 27 / 2,458 |
| Python tests | 2,825 | 19 / 2,613 (+ `tests/golden/`) |
| Frontend tests | 393 | 393 |
| `scripts/` (Python) | 380 | 222 |

Other counts:
- **74** API routes under `/api` (unchanged), in 10 routers.
- About **19** DB tables (SQLite); `gate4` dropped. Migration head `b3c91d4e7a52`.
- **12** UI pages.
- Phase 1: 24 commits on `restructure/phase1`.

## 4. Tests

| Suite | Result | When |
|---|---|---|
| pytest, before Phase 1 | 307 passed, 2 skipped | 2026-12-21 |
| pytest, after Phase 1 | **281 passed, 0 skipped, 0 failed** (38 removed or moved with deleted/moved code; 12 added: golden, SPA, paths) | 2026-12-21 @ `3ea8588` |
| `research/tests` | 27 passed, 2 skipped (model-gated). With `KARMA_RUN_MODELS=1`: 28 passed, 1 failed (the theory models are not downloaded on this machine) | same |
| vitest (frontend) + typecheck + build | 27 passed; OK; OK | same |
| Live smoke (real server, scratch data) | BK0001 upload → publish, total 3/4, audit chain verified | same |

Untested routes, `purge`, and weak or stubbed tests are listed in audit A6. Acceptance tests lost in Phase 1: see `plans/PHASE1_RESULT.md` §6.

## 5. ML measurements so far (none on real CBSE handwriting)

| Measurement | Result | Data |
|---|---|---|
| Maths reader bake-off (PP-OCRv5 + TexTeller) | CER 0.112, exact line 0.739, 16.7 s/page, 2.46 GB RAM | 40 synthetic pages / 417 MathWriting lines |
| Alternatives | Qwen3-VL-4B: CER 0.086 but 87 s/page, 15 GB, "corrects" wrong student maths 6.5% of the time. PaddleOCR-VL: CER 0.129, 42 s/page | same |
| Confidence calibration (strictest gate) | Precision 0.85, coverage 0.70 (line level); 0.97 target not reached | 408 lines, in-sample |
| End-to-end topper sheet (45 pages) | 164 s processing (median 3.7 s/page, text only) | 2024 Basic 430-4-3 |
| Maths pipeline estimate | about 600 s wall per 32-page booklet on 6 vCPU, about 13× the 45 s target | audit A4 estimate |
| Theory seed | 6/6 | 6 cases; too small to mean anything |

## 6. Data and models available (`the local KARMA workspace\KARMA_DATA`)

| Asset | Contents |
|---|---|
| `CBSE-Maths-6-Sets` | 6 Class 10 maths sets (2023/24/25 × Basic/Standard). Each has a question paper (23–27 pp), marking scheme (17–29 pp) and handwritten answer sheet (25–45 pp). **212 handwritten pages, no known marks** |
| `bakeoff` (3.1 GB) | 14,067 MathWriting InkML files, 40 eval pages, results, calibration |
| `models` (6.2 GB) | In use: PP-OCRv5 det/rec ONNX, TexTeller (1.19 GB). Bake-off only: PaddleOCR-VL-1.6, Qwen3-VL-4B GGUF |
| `app` | Live SQLite DB (not yet migrated to the Phase 1 head; the app does it with a backup on next start), storage, synthetic demo booklets (BK0001/2). `demo_users.txt` deleted in Phase 1 |
| `tools/llama.cpp` | Windows CPU build, usable for a local LLM |
| Environments | `KARMA_ENV` (app), `BAKEOFF_ENV`, `BAKEOFF_ENV_TT` |

**Dev hardware:** 16 logical CPUs, 31 GB RAM, AMD integrated GPU (no CUDA). This is the PoC target.

## 7. Gaps between the current build and the decided goal

1. **AI never sets marks.** The target needs machine-set marks above a calibrated threshold. This means a decision change and a change to autoscore and the UI.
2. **No ground truth.** No CBSE sheet has teacher marks, so accuracy cannot be measured until the team marks them.
3. **No theory/English marking path** that runs locally. Handwriting reading for prose is unmeasured.
4. **No measurement harness** for coverage, accuracy within tolerance, teacher minutes or compute cost per booklet.
5. **Speed:** the maths path is about 13× over target on CPU. This is acceptable for a demo but must be reported honestly.
6. Correctness and security issues flagged in the audit. Only those that affect the demo are scheduled; see the roadmap.
