"""Single source of truth for paths. Everything lives under D:\\KARMA_TRAIN (outside OneDrive)."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("KARMA_TRAIN_ROOT", r"D:\KARMA_TRAIN"))          # weights/data/runs live here, never in git
RAW_DATA = Path(os.environ.get("KARMA_TRAIN_RAW", r"D:\data set NOT FINISHED"))          # 12 booklets: Science / Maths / English

WEIGHTS = ROOT / "weights"
PRETRAINED = WEIGHTS / "pretrained"                    # downloaded / existing models (read-only, some are hardlinks)
TRAINED = WEIGHTS / "trained"                          # everything this project trains

DATA = ROOT / "data"                                   # built dataset (rendered pages, crops, annotations)
PAGES = DATA / "pages"
CROPS = DATA / "crops"
ANNOTATIONS = DATA / "annotations.json"
READINGS = DATA / "readings.json"                      # OCR readings of evidence crops (built by extract_readings)
RUNS = ROOT / "runs"                                   # logs + metrics per run

RENDER_DPI = 150

# Whole exam sets are kept together (data README). Validation booklets never appear in training.
VAL_STUDENTS = {"MAT-04", "ENG-02"}

# Pretrained weights
PPOCR_DET = PRETRAINED / "ppocrv5_server_det"
PPOCR_REC = PRETRAINED / "ppocrv5_server_rec"
TROCR_BASE = PRETRAINED / "trocr-base-handwritten"
TROCR_SMALL = PRETRAINED / "trocr-small-handwritten"
TEXTELLER = PRETRAINED / "texteller3"
MINILM = PRETRAINED / "all-MiniLM-L6-v2"
DET_COCO = PRETRAINED / "fasterrcnn_mobilenet_v3_large_fpn_coco" / "fasterrcnn_mobilenet_v3_large_fpn-fb6a3cc7.pth"

# Trained outputs
REGION_DETECTOR = TRAINED / "region_detector"
MATCHER = TRAINED / "criterion_matcher"

DET_CLASSES = ["__background__", "answer_region", "evidence"]   # green, orange

for _p in (TRAINED, DATA, PAGES, CROPS, RUNS):
    _p.mkdir(parents=True, exist_ok=True)
