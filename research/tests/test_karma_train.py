"""karma_train: alignment, mark decision (no automatic zero), path rules, examiner-ink masking, page rotation,
booklet exclusion and two-stage training items. Fakes and synthetic numbers only: no models, no network, no real
data."""
import importlib
import sys
from pathlib import Path

import numpy as np
import pytest

from research.karma_train import decide as D

THR = 0.8
LOW, HIGH = 0.05, 0.95


def P(rows):
    return np.array(rows, float)


# ---- alignment ----------------------------------------------------------------------------------------------
def test_align_in_order_picks_the_matching_boxes():
    assert D.align(P([[HIGH, LOW, LOW], [LOW, HIGH, LOW], [LOW, LOW, HIGH]])) == [0, 1, 2]


def test_align_criteria_of_one_question_may_share_a_box():
    assert D.align(P([[HIGH, LOW], [HIGH, LOW], [LOW, HIGH]])) == [0, 0, 1]


def test_align_never_goes_backwards_and_never_invents_a_box():
    # the answers are written in the opposite order to the scheme
    a = D.align(P([[LOW, LOW, HIGH], [LOW, HIGH, LOW], [HIGH, LOW, LOW]]))
    used = [j for j in a if j >= 0]
    assert used == sorted(used)
    assert all(j in (-1, 0, 1, 2) for j in a)
    assert len(a) == 3


def test_align_without_boxes_gives_no_box_for_every_criterion():
    assert D.align(np.zeros((3, 0))) == [-1, -1, -1]


# ---- decision: there is no automatic zero ------------------------------------------------------------------
def test_confident_match_is_awarded_the_maximum():
    assert D.decide(HIGH, 0, "x = 4", THR, 2) == (D.AWARD, 2, HIGH)


def test_unclear_match_goes_to_a_teacher_with_no_mark():
    for p in (0.0, 0.01, LOW, 0.5, THR - 1e-9):
        status, mark, _ = D.decide(p, 0, "something", THR, 1)
        assert (status, mark) == (D.TEACHER_REVIEW, None)


def test_no_box_goes_to_a_teacher_with_no_mark():
    assert D.decide(None, -1, "", THR, 1)[:2] == (D.TEACHER_REVIEW, None)
    assert D.decide(HIGH, -1, "text", THR, 1)[:2] == (D.TEACHER_REVIEW, None)
    assert D.decide(HIGH, None, "text", THR, 1)[:2] == (D.TEACHER_REVIEW, None)


def test_empty_or_blank_reading_goes_to_a_teacher_even_if_the_score_is_high():
    for reading in ("", "   ", "\n", None):
        assert D.decide(HIGH, 0, reading, THR, 1)[:2] == (D.TEACHER_REVIEW, None)


def test_missing_or_nan_score_goes_to_a_teacher():
    assert D.decide(float("nan"), 0, "text", THR, 1)[:2] == (D.TEACHER_REVIEW, None)
    assert D.decide(None, 0, "text", THR, 1)[:2] == (D.TEACHER_REVIEW, None)


def test_no_zero_outcome_is_reachable():
    assert not hasattr(D, "ZERO")
    seen = set()
    for p in (None, float("nan"), 0.0, 0.1, 0.5, 0.79, 0.8, 0.99, 1.0):
        for box in (None, -1, 0, 3):
            for reading in ("", " ", "text"):
                for maximum in (1, 2, 5):
                    status, mark, _ = D.decide(p, box, reading, THR, maximum)
                    seen.add(status)
                    assert mark is None or mark == maximum        # never 0, never a partial mark
                    assert (mark is None) == (status == D.TEACHER_REVIEW)
    assert seen == {D.AWARD, D.TEACHER_REVIEW}


def test_out_of_order_answers_never_become_zeros():
    rows = [[LOW, LOW, HIGH], [LOW, HIGH, LOW], [HIGH, LOW, LOW]]
    readings = ["a", "b", "c"]
    marks = []
    for i, j in enumerate(D.align(P(rows))):
        p = rows[i][j] if j >= 0 else None
        marks.append(D.decide(p, j, readings[j] if j >= 0 else "", THR, 1)[1])
    assert 0 not in marks
    assert all(m in (None, 1) for m in marks)


def test_predict_has_no_zero_threshold():
    src = (Path(__file__).resolve().parents[1] / "karma_train")
    for f in ("predict.py", "train_matcher.py", "decide.py"):
        assert "thr_zero" not in (src / f).read_text(encoding="utf-8")


# ---- paths ----------------------------------------------------------------------------------------------------
@pytest.fixture
def cfg(tmp_path, monkeypatch):
    for var in ("KARMA_DATA", "KARMA_APP_DIR", "KARMA_MODELS_DIR"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path / "data"))
    sys.modules.pop("research.karma_train.config", None)
    return importlib.import_module("research.karma_train.config")


def test_import_creates_no_folders(cfg, tmp_path):
    assert not (tmp_path / "data").exists()
    assert not list(tmp_path.iterdir())


def test_every_path_resolves_under_karma_data_dir(cfg, tmp_path):
    root = (tmp_path / "data").resolve()
    for name in ("ROOT", "RAW_DATA", "WEIGHTS", "PRETRAINED", "TRAINED", "DATA", "PAGES", "CROPS", "ANNOTATIONS",
                 "READINGS", "RUNS", "PPOCR_DET", "PPOCR_REC", "TROCR_BASE", "TROCR_SMALL", "TEXTELLER", "MINILM",
                 "DET_COCO", "REGION_DETECTOR", "EVIDENCE_DETECTOR", "MATCHER"):
        assert root in getattr(cfg, name).resolve().parents, name
    assert cfg.ANNOTATIONS.name == "annotations.json" and cfg.READINGS.name == "readings.json"
    assert not (tmp_path / "data").exists()                  # reading paths still creates nothing


def test_ensure_dir_and_out_file_create_folders_only_when_called(cfg, tmp_path):
    cfg.ensure_dir(cfg.CROPS)
    assert cfg.CROPS.is_dir()
    f = cfg.out_file(cfg.MATCHER / "matcher.joblib")
    assert f.parent.is_dir() and not f.exists()


def test_paths_follow_the_environment_at_run_time(cfg, tmp_path, monkeypatch):
    other = tmp_path / "elsewhere"
    monkeypatch.setenv("KARMA_DATA_DIR", str(other))
    assert other.resolve() in cfg.READINGS.resolve().parents


def test_writing_inside_the_repo_is_refused(tmp_path, monkeypatch):
    for var in ("KARMA_DATA", "KARMA_APP_DIR", "KARMA_MODELS_DIR"):
        monkeypatch.delenv(var, raising=False)
    repo = Path(__file__).resolve().parents[2]
    inside = repo / "_karma_train_should_not_exist"
    monkeypatch.setenv("KARMA_DATA_DIR", str(inside))
    sys.modules.pop("research.karma_train.config", None)
    cfg = importlib.import_module("research.karma_train.config")
    for call in (lambda: cfg.ensure_dir(cfg.DATA), lambda: cfg.out_file(cfg.ANNOTATIONS),
                 lambda: cfg.out_file(cfg.READINGS), lambda: cfg.out_file(cfg.MATCHER / "matcher.joblib")):
        with pytest.raises(RuntimeError, match="inside the repository"):
            call()
    assert not inside.exists()
    with pytest.raises(RuntimeError):
        cfg.ensure_dir(repo / "research" / "karma_train" / "data")


def test_no_personal_drive_paths_in_karma_train():
    for f in (Path(__file__).resolve().parents[1] / "karma_train").iterdir():
        if f.suffix in (".py", ".md", ".txt"):
            text = f.read_text(encoding="utf-8")
            assert "D:\\" not in text and "KARMA_TRAIN_ROOT" not in text and "KARMA_TRAIN_RAW" not in text, f.name


# ---- examiner ink is masked ---------------------------------------------------------------------------------
def test_examiner_pink_and_red_are_painted_white_and_student_ink_is_kept():
    from research.karma_train.preprocess import mask_examiner_ink
    img = np.full((60, 100, 3), 255, np.uint8)
    img[5:15, 5:25] = (230, 40, 90)        # pink examiner tick
    img[5:15, 40:60] = (200, 20, 20)       # red examiner mark
    img[30:40, 5:25] = (30, 40, 180)       # blue student ink
    img[30:40, 40:60] = (20, 20, 20)       # black student ink
    img[30:40, 75:95] = (90, 40, 170)      # violet student ink
    out, frac = mask_examiner_ink(img)
    assert (out[7:13, 7:23] == 255).all() and (out[7:13, 42:58] == 255).all()
    for x0, x1 in ((5, 25), (40, 60), (75, 95)):
        assert (out[32:38, x0 + 2:x1 - 2] == img[32:38, x0 + 2:x1 - 2]).all()
    assert 0 < frac < 0.2
    assert img[7, 7, 1] == 40                  # the input is not modified


# ---- pages are rendered upright as reviewed ------------------------------------------------------------------
def _page(rot, w=200, h=100):
    pdfium = pytest.importorskip("pypdfium2")
    doc = pdfium.PdfDocument.new()
    p = doc.new_page(w, h)
    p.set_rotation(rot)
    return doc, p


@pytest.mark.parametrize("orig_rot,review_rot", [(0, 0), (0, 90), (0, 270), (90, 0), (270, 90), (180, 0)])
def test_render_upright_matches_the_review_page_as_displayed(orig_rot, review_rot):
    from research.karma_train.build_dataset import render_upright
    _d1, page = _page(orig_rot)
    _d2, review = _page(review_rot)
    rgb = render_upright(page, review, 1.0)
    rw, rh = review.get_size()
    assert rgb.shape[1] / rgb.shape[0] == pytest.approx(rw / rh, rel=0.02)


def test_render_upright_refuses_a_page_whose_shape_differs():
    from research.karma_train.build_dataset import render_upright
    _d1, page = _page(0, 200, 100)
    _d2, review = _page(0, 100, 200)          # same /Rotate, but the review page is portrait
    with pytest.raises(ValueError, match="does not match the review page"):
        render_upright(page, review, 1.0, "X-01 page 1")


# ---- exclusion and two-stage items ---------------------------------------------------------------------------
def _ann():
    page = lambda boxes: {"file": "pages/x/p001.png", "w": 1000, "h": 800, "boxes": boxes}
    reg = lambda i, xyxy: {"id": i, "label": "answer_region", "xyxy": xyxy, "parent": None}
    ev = lambda i, xyxy, parent: {"id": i, "label": "evidence", "xyxy": xyxy, "parent": parent}
    return {"booklets": [
        {"student": "MAT-01", "split": "train", "pages": [page([
            reg("g1", [100, 100, 500, 300]), ev("e1", [120, 150, 200, 190], "g1"),
            reg("g2", [100, 400, 500, 600]),                                  # unlabelled region: no evidence
        ])]},
        {"student": "MAT-03", "split": "train", "pages": [page([
            reg("g9", [0, 0, 900, 700]), ev("e9", [10, 10, 50, 50], "g9")])]},
        {"student": "MAT-04", "split": "val", "pages": [page([reg("g5", [5, 5, 300, 300])])]},
    ]}


def test_mat03_is_excluded():
    from research.karma_train import config as cfg
    assert "MAT-03" in cfg.EXCLUDE


def test_excluded_booklets_never_reach_training_items():
    from research.karma_train.train_detector import task_items
    for task in ("regions", "evidence"):
        for split in ("train", "val"):
            assert all(item[0] != "MAT-03" for item in task_items(_ann(), task, split))


def test_region_items_are_full_pages_with_answer_regions_only():
    from research.karma_train.train_detector import task_items
    (item,) = task_items(_ann(), "regions", "train")
    assert item[2] is None and [a[0] for a in item[3]] == [[100, 100, 500, 300], [100, 400, 500, 600]]


def test_evidence_items_use_only_labelled_regions_and_crop_relative_boxes():
    from research.karma_train.train_detector import task_items
    (item,) = task_items(_ann(), "evidence", "train", pad=12)
    assert item[2] == (88, 88, 512, 312)                     # g1 padded; unlabelled g2 is not used
    assert item[3] == [([32, 62, 112, 102], 1)]
    assert task_items(_ann(), "evidence", "val") == []       # a region without evidence is never background


def test_region_crop_is_clipped_to_the_page():
    torch = pytest.importorskip("torch")                      # detect imports the model code
    from research.karma_train.detect import region_crop
    assert region_crop([5, 5, 995, 795], 1000, 800, pad=12) == (0, 0, 1000, 800)
    assert region_crop([100, 100, 200, 200], 1000, 800, pad=12) == (88, 88, 212, 212)


def test_matcher_and_reader_skip_excluded_booklets():
    src = Path(__file__).resolve().parents[1] / "karma_train"
    for f in ("train_matcher.py", "extract_readings.py", "eval_two_stage.py", "build_dataset.py"):
        assert "C.EXCLUDE" in (src / f).read_text(encoding="utf-8"), f


def test_minilm_embeds_in_batches():
    pytest.importorskip("rapidfuzz")                      # features imports it at module level
    from research.karma_train.features import MiniLM
    m = MiniLM.__new__(MiniLM)
    sizes = []
    m._embed = lambda texts: (sizes.append(len(texts)), np.ones((len(texts), 384), np.float32))[1]
    out = m.embed([f"t{i}" for i in range(70)], batch=32)
    assert out.shape == (70, 384) and sizes == [32, 32, 6]
    assert m.embed([]).shape == (0, 384)
