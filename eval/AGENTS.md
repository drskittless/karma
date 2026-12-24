# eval: Evaluation harness (A-5): K5 tolerance, metrics, held-out thresholds, ground-truth loaders, runner and report.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `tolerance.py`, `metrics.py`, `thresholds.py`, `thresholds.json`
- `groundtruth.py`, `harness.py`, `report.py`

## Public API
- `tolerance`: `tolerance(max_marks)`, `within(ai, human, max_marks)`. Marks are `Fraction`; floats raise `TypeError`.
- `metrics`: `wilson_lower`, `cer`, `cer_distance`, `Outcome`, `outcome_from_result`, `summarise`, `summarise_auto`. A summary also counts auto marks that are the `same` as, `more` than and `less` than the teacher's (exact, no tolerance) and their `mean_difference`.
- `thresholds`: `script_split(package, script)`, `select_threshold`, `select_thresholds`, `load_thresholds`, `write_thresholds`.
- `groundtruth`: `GtItem` (keyed by package, script, question_id, part), `GtPackage`, `Region`, `load_marks_csv(path, package, split=None)`, `counts`, `human_agreement(marks, second)`, `load_scheme`, `load_scheme_doc`, `load_package`, `load_regions`, `load_transcript(s)`, `discover(root, mode)`, `check_code`, `GroundTruthError`. Format: K26 data packages, `docs/team/PHASE2_SPLIT.md` section 3.
- `harness`: `run(pairs, service, split)` (any `MarkingService`), `evaluate`, `summarise_at`, `gather_package`, `gather`, `eval_scheme`, `crop_answer`, `measure_cer`, `main(argv)`: `python -m eval.harness [--final] [--write-thresholds] [--out DIR]`.
  - `gather_package` turns one package's scripts on one split into `(GtItem, MarkRequest)` pairs: it renders the script PDF at 150 dpi (the app's viewer default) with `karma_web.pdfs.render_pages`, crops each `regions.json` box, stacks several boxes top to bottom into one PNG (within `karma_ml.factory.MAX_IMAGE_PIXELS`) and calls `from_scheme` with the part as `option_id`.
  - The scheme loads as a draft; `eval_scheme` activates the in-memory copy as `groundtruth-eval` with the app's own problems list (`schemes_io.incomplete`) so `from_scheme` accepts it. Nothing is written back; a scheme that cannot be activated is a `GroundTruthError`. `set_id` is the scheme's own.
  - Counted, never scored 0: an empty `mark` (skipped), a blank answer (mark 0, notes start `blank`: counted and not evaluated, since it has no region and so no image), a mark with no region, a theory item while no theory marker is wired (`THEORY_SKIP`, A-4c), and any `ValueError`/`SchemeError`/`KeyError` from the adapter, the PDF or the crop (skipped with the reason).
  - Default service: `QuestionMarker(MathsMarker(TexTellerReader, threshold 0), ChoiceMarker(None, threshold 0))`; maths only. There is no text reader in `karma_ml.factory`, so choice answers are referred.
  - `at_limits(pairs, service_at, split)` summarises the marker at each of `LIMITS` (calibration only). It marks again at every limit, since the marker's other checks use the limit too; `_ReadOnce` keeps the readings so each image is read once.
  - CER: `measure_cer(transcripts, read_text)` uses `metrics.cer_distance`, which excludes `[?]` spans; the CLI reports it skipped (no handwriting text reader wired, A-4c). Transcripts are read for calibration scripts only.
- `report`: `MetricRow`, `PackageRow`, `build_report`, `package_markdown`, `limits_markdown`, `to_markdown` (aggregates and per-package counts of auto, teacher, skipped, blank and agreement; statuses measured, failed, skipped; an empty split is stated plainly).
- `thresholds.json`: the calibrated confidence threshold per subject and step kind.
  - `status: "uncalibrated"` (or a null/missing threshold) means never auto-mark. Consumers must treat it that way.

## Depends on
- The standard library, `karma.contracts`, `karma.paths`, `karma.marking.scheme`, `karma_web.schemes_io` and `karma_web.pdfs` (pure; `pypdfium2` and Pillow are imported lazily). `karma.automark` and `karma_ml.factory` are imported lazily, only inside the CLI run path. Never import `research`; nothing in `karma`, `karma_ml` or `karma_web` imports `eval`.
- Data stays in `KARMA_DATA_DIR`: no student text or ground truth in this folder. Per-item detail goes only to `<KARMA_DATA_DIR>/runs/<timestamp>/`; `--out` inside the repo is refused.

## Invariants
- Held-out split (K26): by script, `share = int(sha256(f"{package}/{script}")[:8], 16) / 2**32`; calibration if `share < 0.4`, else test. A script never changes sides. With few scripts one side can be empty; the report then says so and gives no threshold or result.
- Packages are anonymous: no names of students, writers or markers anywhere. Codes are letters, digits, `-` and `_`; a code never becomes a path unchecked. Subjects are `maths` and `theory`; there is no English ground truth.
- Thresholds are fitted on calibration outcomes only; `select_threshold(s)` raises on any other split.
- Tolerance K5 is 10% of the maximum rounded up to the next 0.5, inclusive. Marks use exact `Fraction`.
- An item is auto at threshold t when eligible (route `auto` at threshold 0) and `confidence >= t`; this mirrors `MathsMarker`.
- `import eval` shadows the builtin only inside a module that imports it by that name.

- Calibration mode never opens a test-split script: `discover` lists only the file names of the requested side, `load_marks_csv(split=)` skips the other side's rows unparsed and `load_regions(scripts=)` ignores the other side. `--final` reads thresholds.json (error if uncalibrated) and never writes it. A metric with no data is `skipped` with a reason, never invented.
- An exception in one item makes it ineligible (counted in errors); it never stops the run.

## Test
- `uv run --frozen python -m pytest -q tests/engine -k eval`

## Last verified
- 2026-12-24; owners and public API checked against code.
