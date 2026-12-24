# research/karma_train/models: The three trained trial models, the only model files allowed in git (K27).

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `MANIFEST.tsv` (one `sha256<TAB>file` line per model), `.gitignore`
- `region_detector.pt`, `evidence_detector.pt` (each detector's `best.pt`), `criterion_matcher.joblib` (`matcher.joblib`)

## Public API
- None. The scripts load models from `<KARMA_DATA_DIR>/karma_train/weights/trained/`, so copy them there:
  - `region_detector.pt` to `region_detector/best.pt`
  - `evidence_detector.pt` to `evidence_detector/best.pt`
  - `criterion_matcher.joblib` to `criterion_matcher/matcher.joblib`

## Depends on
- `scripts/check_forbidden_files.py`, which allows only these three names, up to 95 MiB each, with a matching line in `MANIFEST.tsv`.

## Invariants
- Trial models only, not for the product: written training rights for the booklets are unconfirmed.
- Never trained on MAT-03 (D23).
- No student text, names, scans, crops, readings or personal paths inside a model file or beside it. Check a file's contents before adding it: the automatic check does not look inside.
- Loading a `.pt` or `.joblib` file can run code. Load only files from `main` whose checksum matches.
- Add final versions only. Every version stays in the git history for good.

## Test
- `uv run --frozen python scripts/check_forbidden_files.py` and `research/tests/test_model_files.py`

## Last verified
- 2026-12-24; the three trial models added (validation booklets MAT-04 and ENG-02, MAT-03 excluded; contents checked:
  settings, booklet IDs and numbers only, no student text or paths).
