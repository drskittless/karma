import importlib.util
import json
from fractions import Fraction as F
from pathlib import Path

import pytest

from eval.groundtruth import (FormatUndefined, GroundTruthError, GtItem, blank_count, discover, human_agreement,
                              load_marks_csv, load_regions, load_scheme, load_team_questions, primary_marks)

HEADER = "set_id,question_id,part,max_marks,marker,mark,step_marks_json,page,notes\n"
SCHEME = {"set_id": "cbse-30-2-1-W1", "version": "v1", "tick": "1",
          "questions": [{"id": "Q1", "options": [{"id": "A", "steps": [{"id": "A1", "ticks": 2}]}]}]}
ROOT = Path(__file__).resolve().parents[2]


def write(path, *rows, header=HEADER):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "".join(r + "\n" for r in rows), encoding="utf-8")
    return path


def test_parses_fractions_blank_and_steps(tmp_path):
    p = write(tmp_path / "marks.csv", 's,Q1,a,2,m1,1.5,"{""A1"": ""1.5""}",3,fine', "s,Q1,b,3,m1,,,3,", "s,Q2,,1/2,m1,0,,4,")
    items = load_marks_csv(p)
    assert [i.mark for i in items] == [F(3, 2), None, F(0)]
    assert items[0].step_marks == {"A1": F(3, 2)} and items[1].step_marks is None and items[2].max_marks == F(1, 2)
    assert blank_count(items) == 1


@pytest.mark.parametrize("row", [
    "s,Q1,a,2,m1,2.5,,1,",            # mark above max
    "s,Q1,a,0,m1,0,,1,",              # non-positive max
    "s,Q1,a,two,m1,1,,1,",            # not a number
    "s,Q1,a,2,m1,-1,,1,",             # negative
    "s,Q1,a,2,,1,,1,",                # no marker
    "s,Q1,a,2,m1,1,{bad json,1,",     # bad step json
    "s,Q1,a,2,m1,1,[1],1,",           # step json not an object
    "s,Q1,a,2,m1,1,,1",               # short row
    "s,Q1,a,1/0,m1,1,,1,",            # zero denominator
])
def test_bad_rows_rejected_with_row_number(tmp_path, row):
    with pytest.raises(GroundTruthError) as err:
        load_marks_csv(write(tmp_path / "m.csv", "s,Q0,a,2,m1,1,,1,", row))
    assert err.value.errors and err.value.errors[0].startswith("row 3:")


def test_duplicate_and_missing_columns_rejected(tmp_path):
    with pytest.raises(GroundTruthError, match="duplicate"):
        load_marks_csv(write(tmp_path / "m.csv", "s,Q1,a,2,m1,1,,1,", "s,Q1,a,2,m1,2,,1,"))
    with pytest.raises(GroundTruthError, match="missing columns: notes"):
        load_marks_csv(write(tmp_path / "n.csv", header="set_id,question_id,part,max_marks,marker,mark,step_marks_json,page\n"))


def test_primary_selection_and_agreement(tmp_path):
    items = load_marks_csv(write(
        tmp_path / "m.csv",
        "s,Q1,a,2,zed,2,,1,", "s,Q1,a,2,amy,0,,1,",             # no 'primary': sorted first (amy) wins
        "s,Q2,a,2,zed,1,,1,", "s,Q2,a,2,primary,2,,1,",         # 'primary' wins over sorted order
        "s,Q3,a,2,amy,,,1,", "s,Q3,a,2,bob,1,,1,",              # blank is skipped
        "s,Q4,a,2,amy,1,,1,"))
    chosen = {i.question_id: (i.marker, i.mark) for i in primary_marks(items)}
    assert chosen == {"Q1": ("amy", F(0)), "Q2": ("primary", F(2)), "Q3": ("bob", F(1)), "Q4": ("amy", F(1))}
    assert human_agreement(items) == (0, 2)       # Q1 (0 vs 2) and Q2 (2 vs 1) differ by more than K5 (0.5 on max 2)
    assert human_agreement(items[-1:]) is None


def test_scheme_loads_through_the_app_reader(tmp_path):
    p = tmp_path / "scheme.json"
    p.write_text(json.dumps(SCHEME), encoding="utf-8")
    assert load_scheme(p).set_id == "cbse-30-2-1-W1"


def test_discover_respects_mode_and_missing_root(tmp_path):
    for name in ("cbse-30-2-1-W1", "cbse-30-2-1-W2", "cbse-30-2-1-W3", "mystery"):
        (tmp_path / name).mkdir()
    cal, notes = discover(tmp_path, "calibration")
    fin, _ = discover(tmp_path, "final")
    assert [s.set_id for s in cal] == ["cbse-30-2-1-W1"] and any("mystery" in n for n in notes)
    assert [s.set_id for s in fin] == ["cbse-30-2-1-W2", "cbse-30-2-1-W3"]
    assert discover(tmp_path / "nope", "final") == ([], [f"ground truth folder not found: nope"])
    with pytest.raises(ValueError):
        discover(tmp_path, "everything")


def test_discover_team_writers_split_without_opening_files(tmp_path, monkeypatch):
    for w in "abcde":
        (tmp_path / "team" / "answers" / "Q1").mkdir(parents=True, exist_ok=True)
        (tmp_path / "team" / "answers" / "Q1" / f"w{w}.png").write_bytes(b"x")
    opened = []
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: opened.append(self))
    cal, _ = discover(tmp_path, "calibration")
    fin, _ = discover(tmp_path, "final")
    assert not opened
    assert len(cal[0].writers) == 2 and len(fin[0].writers) == 3 and not set(cal[0].writers) & set(fin[0].writers)


def test_gt2_formats_report_undefined(tmp_path):
    with pytest.raises(FormatUndefined, match="undefined"):
        load_team_questions(tmp_path / "questions.json")
    with pytest.raises(FormatUndefined, match="undefined"):
        load_regions(tmp_path / "regions.json")


def _validate():
    spec = importlib.util.spec_from_file_location("gt_validate", ROOT / "scripts" / "groundtruth" / "validate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.main


def test_validate_cli_exit_codes(tmp_path, capsys):
    main = _validate()
    good = write(tmp_path / "good" / "marks.csv", "s,Q1,a,2,m1,1,,1,", "s,Q1,a,2,m2,1,,1,")
    (good.parent / "scheme.json").write_text(json.dumps(SCHEME), encoding="utf-8")
    assert main([str(good.parent)]) == 0
    assert "1 double-marked" in capsys.readouterr().out
    bad = write(tmp_path / "bad.csv", "s,Q1,a,2,m1,9,,1,")
    assert main([str(bad)]) == 1 and "row 2" in capsys.readouterr().out
    assert main([str(tmp_path / "missing")]) == 2
