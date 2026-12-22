# Phase 2 split: two lanes in parallel, plus the integrator

*Goal (from `docs/product`):*
- **Demo C:** a per-question marking service. Input is the question, the marking scheme and a handwritten answer. Output is marks, confidence, route (auto or teacher), evidence and reason.
- **Demo A:** a maths booklet where the AI sets marks it is confident about and teachers mark the rest.
- **Accuracy bar (K5):** on auto-marked items, the AI mark is within ±10% of the question's max marks (rounded up to 0.5) on ≥95% of items.
- **Constraints:** local CPU models only (K6). Subjects are Class 10 Maths, Science as the theory subject, and English, all from handwritten scans (K7). Ground truth covers Maths and Science only (K25).

The lanes have disjoint write ownership. They meet through the frozen API in `karma/contracts/`; Lane B may import Lane A APIs listed below but must not edit them. Cross-lane tests and fixtures are integrator-owned. The integrator freezes the contract and `SchemeAdapter` before day 1. Until Lane A's real marker lands, Lane B builds against `FakeMarkingService`.

## 1. Who

| Lane | Person | Tool | Theme |
|---|---|---|---|
| **A: Engine & evaluation** | rajatgupta8845 | Claude Code | Reading and marking answers; confidence; the measurement harness; Demo C CLI |
| **B: Workflow, API & UI** | parthmehrotra-py | Codex | Booklet workflow robustness; auto-mark mode (Demo A); the HTTP endpoint for Demo C; UI |
| **Integrator** | drskittless | Claude Code | Setup, contracts, ground truth, reviews/merges, STATUS, demo run |

## 2. Ownership (copied into `docs/team/OWNERSHIP.md` and `.github/CODEOWNERS`; the most specific path wins)

**Since K24, anyone may edit any file. This table shows who leads each area.**

| Path | Owner |
|---|---|
| `karma/contracts/**` | integrator (the other lane reviews changes) |
| `karma/scoring/**` | **A** |
| `karma/automark/**` (new: marking service, maths/theory/English markers, CLI) | **A** |
| `karma_ml/**` (readers, new `karma_ml/llm/` llama.cpp client) | **A** |
| `eval/**` (new: harness, thresholds) | **A** |
| `research/**` | **A** |
| `scripts/groundtruth/**` (new: loaders and validators for ground-truth files) | **A** |
| `karma/capture/**`, `karma/marking/**`, `karma/export.py`, `karma/audit.py`, `karma/domain.py`, `karma/access.py` | **B** |
| `karma_web/**` (incl. `routers/`, `reading.py`, `processing.py`, `autoscore.py`, `state.py`) | **B** |
| `karma_web/migrations/**` (exclusive), `tests/golden/**` (exclusive) | **B** |
| `frontend/**` (except `package.json` / lockfile) | **B** |
| `tests/engine/**` (new) + `test_latex_linear`, `test_maths_limits`, `test_recognizers_lines`, `test_scoring` | **A** |
| `tests/workflow/**` (new) + workflow-only existing `tests/test_*.py` | **B** |
| `tests/test_maths_stage.py`, `test_texteller_reader.py`, `tests/conftest.py` | **Integrator** (cross-lane integration tests and shared fixtures) |
| `tests/test_paths.py` | **Integrator** (shared path configuration) |
| `tests/contracts/**` | integrator |
| `karma/paths.py`, `karma/fixtures/**`, `pyproject.toml`, `uv.lock`, `requirements*.txt`, `frontend/package*.json`, `.node-version`, `.github/**`, `.claude/**`, `.codex/**`, `.mcp.json`, root `AGENTS.md`/`CLAUDE.md`, `docs/team/**`, `docs/memory/STATUS.md` | integrator |
| `docs/memory/devlog/<login>/**` | that person |
| Each folder's `AGENTS.md` / `CLAUDE.md` | that folder's owner |

## 3. The contract (frozen at setup; `karma/contracts/marking.py`)

```python
Subject = Literal["maths", "theory", "english"]
StepKind = Literal["maths_value", "maths_expr", "point", "mcq", "exact"]

@dataclass(frozen=True)
class SchemeStep:      # one creditable unit of the marking scheme
    id: str; description: str; marks: Fraction; kind: StepKind
    accepted: tuple[str, ...] = ()       # accepted values/expressions/key phrases
    requires: tuple[str, ...] = ()       # prerequisite step ids
    carry_forward: bool = False          # source scheme permits credit after a prerequisite error
    check_method: str = ""                # authorised maths working, preserved from the source scheme

@dataclass(frozen=True)
class MarkRequest:
    question_id: str; subject: Subject; question_text: str; max_marks: Fraction
    steps: tuple[SchemeStep, ...]
    answer_image: bytes | None = None    # PNG of the answer region (preferred)
    answer_text: str | None = None       # typed/transcribed text (tests, Demo C text mode)
    option_id: str | None = None         # selected scheme option; one option per request
    or_group: str | None = None          # OR questions are never auto-maximised → route teacher

@dataclass(frozen=True)
class StepAward:
    step_id: str; awarded: Fraction; evidence: str; confidence: float  # 0..1
    box: tuple[float, float, float, float] | None = None              # normalised x0,y0,x1,y1

@dataclass(frozen=True)
class MarkResult:
    question_id: str
    route: Literal["auto", "teacher"]
    marks: Fraction | None        # None when unreadable/unsupported — NEVER 0 for ambiguity
    max_marks: Fraction; confidence: float
    steps: tuple[StepAward, ...]; reason: str
    model: str; model_version: str; threshold: float
    timings_ms: Mapping[str, int]

class MarkingService(Protocol):
    def mark(self, req: MarkRequest) -> MarkResult: ...
```

### Rules

| Rule | Detail |
|---|---|
| Marks within the scheme | 0 ≤ marks ≤ max_marks, and each step's award is ≤ that step's marks |
| Total equals the steps | `marks` equals the sum of the step awards |
| `route` comes from the service | The service decides `route`, using Lane A's calibrated thresholds |
| Lane B never second-guesses `route` | Lane B never overrides a route of "teacher" |
| OR questions | Questions with `or_group` always route to the teacher |
| `FakeMarkingService` | Lives in `karma/contracts/fake.py`. Its results are deterministic and scripted per `question_id` |
| Contract tests | `tests/contracts/` runs the same checks on the fake service and, when `KARMA_CONTRACT_SERVICE_FACTORY=module.path:FactoryName` is set, on the real zero-argument service too |

### Frozen scheme adapter

`karma/contracts/scheme_adapter.py` is integrator-owned and is the only supported conversion from the signed application `Scheme` into `MarkRequest`. It converts `ticks * Scheme.tick` to exact `Fraction` marks, takes exactly one option per request, preserves prerequisites and `carry_forward`, and accepts the approved answer-region image/text from the workflow. It maps `check_method == "choice"` to `mcq`; maths steps with a check result map to `maths_value`, or to `maths_expr` when the step also has a `check_method` (an explicit override wins); prose rubric steps map to `point`; `exact` is used only by an explicit scheme mapping. Unknown or ambiguous mappings raise `ValueError`/`SchemeError`; **the caller (Lane B) must catch these and route the item to the teacher, never score it 0.** Questions with multiple options retain an `or_group` marker and route to teacher. Adapter fixtures cover fractions, prerequisites, carry-forward, single and multiple options, missing regions and unsupported kinds.

### Ground-truth format (integrator writes; Lane A reads; stored only in `KARMA_DATA/groundtruth/`, never in git)

`<set_id>/scheme.json` uses the app's scheme JSON. `<set_id>/marks.csv` has these columns:

```
set_id, question_id, part, max_marks, marker, mark, step_marks_json, page, notes
```

**Main marker.** `marks.csv` holds real marker names, never `primary`. The main marker of each paper is fixed:

| Paper | Main marker | Used for |
|---|---|---|
| `cbse-30-2-1-W1` | Kshitij | calibration |
| `cbse-30-2-1-W2` | Parth | final test |
| `cbse-30-2-1-W3` | Kshitij | final test |

- Never pick the main marker by sorted order.
- If the main marker's `mark` is empty, skip the item. Never fall back to the second marker's mark.

**Blank and unreadable answers.** A blank answer has `mark` 0 and `notes` starting with `blank`. An unreadable answer has an empty `mark` and `notes` starting with `unreadable`.

**Scans.** `<set_id>/W1.pdf` (likewise `W2.pdf`, `W3.pdf`), one PDF per paper.

**`<set_id>/regions.json`** maps each answer to its place in the scan:

```json
{"Q21": [{"page": 3, "box": [0.08, 0.12, 0.95, 0.31]}]}
```

- `page` starts at 1.
- `box` is `x0, y0, x1, y1` as fractions of the page from 0 to 1, measured from the top left.
- An answer can have several boxes, in reading order. Blank answers have no entry.

**Science and Maths team set (GT-2, K25):**
- `team/questions.json`: same layout as `scheme.json`, plus `"subject"` on each question: `"theory"` for Science or `"maths"`.
- `team/answers/<question_id>/<writer>.png`. `<writer>` is a code such as `T1`, never a real name.
- `team/marks.csv`: same columns as above, with `set_id` written as `team:<writer>`.
- `team/transcripts/<question_id>/<writer>.txt`: the answer typed by a person, for at least 5 answers, all from calibration writers. Plain UTF-8, with line breaks and spelling mistakes kept as written. `[?]` marks illegible text and is left out of the character error rate.

About 30% of items are double-marked, with a different `marker`, to measure human-to-human agreement.

## 4. Timeline (a few days)

| Day | Integrator | Lane A (Rajat) | Lane B (Parth) |
|---|---|---|---|
| 0 | Repo setup; freeze contract + adapter + fake + tests; start GT-1 | Onboard, read, plan, approve | Onboard, read, plan, approve |
| 1 | Continue GT-1; review PRs | A-1, A-2 after frozen adapter | B-1, B-2 |
| 2 | GT-2 team set; review PRs | A-3, A-4 | B-4 migration/auto-mark after contract, B-5 |
| 3 | Merge A-2/A-4; integration support | A-5, A-6 | B-6, B-7; then X-1 after A-2 and A-4 |
| 4 | X-2 measurement with GT; X-3 demo | X-2 results, A-7 if time | X-3 demo polish, B-3 if time |

The critical path is contract/adapter → B-4 → X-1 (which also waits for A-2 and A-4) → X-2. GT-1 and GT-2 are manual marking tasks; if either slips, record X-2 as blocked or skipped rather than extending an accuracy claim from synthetic data.

## 5. Issues to create on the board ("KARMA Phase 2")

### Integrator
- **I-1:** freeze the contracts (`karma/contracts/{marking,fake}.py`, `tests/contracts/`).
- **GT-1:** mark CBSE set *2024 Standard 30-2-1*, per question, with 30% double-marked.
- **GT-2:** the team Class 10 Science and Maths set (about 10 questions × about 5 handwritten answers, plus marks and at least 5 typed transcripts). Formats are in section 3.
- **X-3:** demo script and rehearsal.

### Lane A: engine and evaluation
- **A-1:** maths parser audit fixes in `karma/scoring/maths.py`.
  - `"3 5"` must not become 15.
  - Bound the cost of symbolic expand.
  - `(x²−1)/(x−1)=x+1` must route REFER, not NOT_EVIDENCED.
  - `verify_step` must not abort on unsupported scheme values.
  - Tests in `tests/engine/`.
- **A-2:** `MathsMarker` implementing `MarkingService`.
  - Pipeline: PP-OCRv5 lines → TexTeller → `try_linear` → per-step `verify_step`.
  - Confidence comes from the reading's mean and minimum token confidence and the step outcomes.
  - Unreadable answers return `marks=None` with `route="teacher"`.
- **A-3:** `karma_ml/llm/` llama.cpp **server** runner and client.
  - Separate process, CPU, Qwen3-VL-4B GGUF used for text only.
  - Output constrained by JSON schema or grammar.
  - Timeouts, plus a health check.
- **A-4:** `TheoryMarker` and `EnglishMarker`.
  - Read the prose with PP-OCRv5; measure CER on 5 hand transcriptions.
  - The LLM awards each scheme point with a quoted evidence span. Each quote is verified against the OCR text.
  - Awards are clamped to the scheme.
  - Student text is wrapped as untrusted data, so instructions in an answer are never followed.
  - Unreadable answers route to the teacher.
- **A-5:** the `eval/` harness.
  - Load ground truth and apply the K5 tolerance.
  - Choose a threshold per subject and step kind on a **held-out split**, and write it to `eval/thresholds.json`.
  - Report accuracy on auto-marked items, coverage, human-to-human agreement, compute seconds per question and per booklet, and ₹/booklet (product overview §3 formula).
  - Write a markdown report.
- **A-6:** Demo C CLI: `python -m karma.automark --question q.json --answer a.png`. Plus engine acceptance tests.
- **A-7 (stretch):** export TexTeller to ONNX Runtime, optionally INT8 (K15 #1). Report the speed and accuracy delta.

### Lane B: workflow, API and UI
- **B-1:** core audit fixes.
  - A page added after release must clear `released`.
  - `export()` must re-run `check()`.
  - Compare the stored scheme fingerprint on load.
  - `expected_pages=0` must not release.
  - Export marks as decimals, not `"3/2"`.
- **B-2:** processing robustness. Catch errors per crop, cap retries, add an inference timeout, and never hold the write lock during inference.
- **B-3 (stretch):** a durable SQLite job table instead of the thread worker (K15 #3).
- **B-4:** auto-mark mode.
  - A per-exam admin setting (default off) and its migration.
  - Machine-set marks become command-log ops tagged with model, version, threshold and evidence. They are audited and teacher-overridable, and teacher sign-off is still required.
  - Build `MarkRequest` with the frozen `SchemeAdapter`. Resolve `DocumentPage.view_sha` for the current page revision, read it with `karma_web.storage.read`, crop the normalized answer-region box to PNG, and pass those bytes to the adapter.
  - `autoscore.py` calls `MarkingService`, using the fake for now.
  - **Replay rule:** the op payload stores the returned `MarkResult` (Fractions as strings, without `timings_ms`). Replay applies the recorded payload and **never** calls `MarkingService`, so stored logs replay identically whatever the model does later.
  - An adapter error or a service exception routes the item to the teacher with the reason recorded. It never scores 0.
- **B-5:** `POST /api/mark-question` for the Demo C HTTP endpoint, teacher/admin only. Update the golden snapshots in the same PR.
- **B-6:** UI.
  - Exam auto-mark toggle.
  - AI-marked badge with reason and evidence.
  - Teacher-queue filter for items routed to the teacher.
  - Booklet summary: AI share, items referred, compute time.
- **B-7:** Demo A acceptance test end to end with `FakeMarkingService`.

### Integration
- **X-1 (Lane B, after A-2 and A-4 merge):** wire the real `MarkingService` into Demo A. Feature flag on; the fake remains for tests.
- **X-2 (Lane A + integrator):** run the measurement on GT-1/GT-2 and write `docs/product/06_RESULTS.md`.

## 6. Definition of done for Phase 2

- Both demos run on the dev laptop.
- `06_RESULTS.md` reports accuracy within tolerance on auto-marked items, coverage, teacher minutes, compute and ₹/booklet. Each number is shown as measured, failed or skipped.
- CI is green.
- The contract tests pass for both the fake and the real service.
- Every touched folder's AGENTS.md is current.
- Devlogs are written.
- STATUS is updated.
