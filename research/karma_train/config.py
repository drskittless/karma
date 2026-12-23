"""Single source of truth for paths. Everything lives under <KARMA_DATA_DIR>/karma_train (see karma/paths.py).

Paths are resolved when first read, never at import, and importing this module creates no folders. Scripts create
the folders they write to with ensure_dir() / out_file(), which refuse any location inside the repository checkout
(the repo is public; student data, readings and weights must never land in it).
"""
from pathlib import Path

from karma import paths

_REPO_ROOT = Path(__file__).resolve().parents[2]

RENDER_DPI = 150

# Whole exam sets are kept together (data README). Validation booklets never appear in training.
VAL_STUDENTS = {"MAT-04", "ENG-02"}

# Booklets never used for training or evaluation. MAT-03 (2024 Basic 430-4-3) is recorded in
# docs/product/reference/DECISIONS_D1-D41.md as local demo only, no training.
EXCLUDE = {"MAT-03": "recorded as local demo only, no training (DECISIONS_D1-D41.md)"}

DET_CLASSES = ["__background__", "answer_region", "evidence"]   # green, orange (labels in annotations.json)
REGION_PAD = 12                                                  # px of context around an answer-region crop


def _root():
    return paths.data_dir() / "karma_train"      # weights/data/runs live here, never in git


# name -> function(); resolved on attribute access (module __getattr__) so the environment is read at run time
_LAZY = {
    "ROOT": _root,
    "RAW_DATA": lambda: _root() / "raw",                            # booklets: <Subject>/<ID>/ (student data, private)
    "WEIGHTS": lambda: _root() / "weights",
    "PRETRAINED": lambda: _root() / "weights" / "pretrained",       # downloaded / existing models (read-only)
    "TRAINED": lambda: _root() / "weights" / "trained",             # everything this project trains
    "DATA": lambda: _root() / "data",                               # built dataset (rendered pages, crops, annotations)
    "PAGES": lambda: _root() / "data" / "pages",
    "CROPS": lambda: _root() / "data" / "crops",
    "ANNOTATIONS": lambda: _root() / "data" / "annotations.json",
    "READINGS": lambda: _root() / "data" / "readings.json",         # OCR readings of evidence crops (extract_readings)
    "RUNS": lambda: _root() / "runs",                               # logs + metrics per run
    "PPOCR_DET": lambda: _root() / "weights" / "pretrained" / "ppocrv5_server_det",
    "PPOCR_REC": lambda: _root() / "weights" / "pretrained" / "ppocrv5_server_rec",
    "TROCR_BASE": lambda: _root() / "weights" / "pretrained" / "trocr-base-handwritten",
    "TROCR_SMALL": lambda: _root() / "weights" / "pretrained" / "trocr-small-handwritten",
    "TEXTELLER": lambda: _root() / "weights" / "pretrained" / "texteller3",
    "MINILM": lambda: _root() / "weights" / "pretrained" / "all-MiniLM-L6-v2",
    "DET_COCO": lambda: (_root() / "weights" / "pretrained" / "fasterrcnn_mobilenet_v3_large_fpn_coco"
                         / "fasterrcnn_mobilenet_v3_large_fpn-fb6a3cc7.pth"),
    "REGION_DETECTOR": lambda: _root() / "weights" / "trained" / "region_detector",       # stage A: full pages
    "EVIDENCE_DETECTOR": lambda: _root() / "weights" / "trained" / "evidence_detector",   # stage B: region crops
    "MATCHER": lambda: _root() / "weights" / "trained" / "criterion_matcher",
}


def __getattr__(name):
    if name in _LAZY:
        return _LAZY[name]()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def check_outside_repo(path):
    """Return the resolved path, or raise if it is the repository checkout or inside it."""
    p = Path(path).expanduser().resolve()
    if p == _REPO_ROOT or _REPO_ROOT in p.parents:
        raise RuntimeError(f"{p} is inside the repository checkout ({_REPO_ROOT}); data, readings and weights must "
                           "stay out of git. Set KARMA_DATA_DIR to a folder outside the repo.")
    return p


def ensure_dir(path):
    """Create a folder (and parents) after checking it is outside the repo. Call from scripts, never at import."""
    p = check_outside_repo(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def out_file(path):
    """Check an output file is outside the repo, create its folder and return the path."""
    p = check_outside_repo(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p
