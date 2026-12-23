"""karma_train: alignment, mark decision (no automatic zero) and path rules. Fakes and synthetic numbers only:
no models, no network, no real data."""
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
                 "DET_COCO", "REGION_DETECTOR", "MATCHER"):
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
