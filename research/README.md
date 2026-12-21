# research/

Experiments that are NOT part of the production app. Nothing under `karma*` imports from here, and nothing here
runs in the pilot. History was preserved with `git mv`.

Run the research tests (not part of the default `pytest`, whose `testpaths` is `tests`):

    $env:PYTHONPATH='.'; C:\path\to\KARMA_ENV\Scripts\python.exe -m pytest -q research/tests

Extra dependencies (pyarrow, pycocotools, onnx) are in `research/requirements.txt`; the ML stack is in
`requirements-ml.txt`. Model and dataset downloads: `bash research/fetch_research_data.sh`.

Contents
- `layout/`: DocLayNet layout detector training and ONNX export (MobileNetV3 SSDlite).
- `theory/`: M13 theory scoring (`scoring_theory.py`), ONNX embedder/NLI models, NLI evaluation and its seed set.
- `ocr_bakeoff/`: the 2026-12 OCR bake-off (candidates, page generator, runner, scorer).
- `hwr/`: handwriting benchmark (`benchmark.py`, `metrics.py`), TrOCR reader (`trocr.py`), smoke-page generator.
- `tests/`: tests for the above, including links between the app and the bake-off normaliser.
