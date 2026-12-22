import importlib.util
import json
from fractions import Fraction as F
from pathlib import Path

import pytest

from eval.groundtruth import (FormatUndefined, GroundTruthError, GtItem, blank_count, discover, human_agreement,
                              load_marks_csv, load_regions, load_scheme, load_team_questions, primary_marks,
                              select_main_marks)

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


W1, W2, W3 = "cbse-30-2-1-W1", "cbse-30-2-1-W2", "cbse-30-2-1-W3"


def _marks(tmp_path, *rows):
    return load_marks_csv(write(tmp_path / "m.csv", *rows))


def test_second_marker_never_replaces_parth_on_w2(tmp_path):
    items = _marks(tmp_path, f"{W2},Q1,a,2,Asha,0,,1,", f"{W2},Q1,a,2,Parth,2,,1,", f"{W2},Q2,a,2,Asha,1,,1,",
                   f"{W2},Q2,a,2,Parth,1.5,,1,")
    assert [(i.question_id, i.marker, i.mark) for i in primary_marks(items)] == [("Q1", "Parth", F(2)), ("Q2", "Parth", F(3, 2))]
    assert human_agreement(items) == (1, 2)       # Q1 (2 vs 0) differs by more than K5 (0.5 on max 2); Q2 (1.5 vs 1) agrees


def test_empty_main_mark_is_skipped_not_replaced(tmp_path):
    items = _marks(tmp_path, f"{W2},Q1,a,2,Parth,,,1,", f"{W2},Q1,a,2,Asha,2,,1,", f"{W2},Q2,a,2,Parth,1,,1,")
    chosen, notes = select_main_marks(items)
    assert [(i.question_id, i.mark) for i in chosen] == [("Q2", F(1))]
    assert notes == [f"set {W2}: 1 items skipped, main marker Parth's mark empty"]
    assert human_agreement(items) is None          # Q1 has no main mark; Q2 has no second marker


def test_item_without_a_main_marker_row_is_skipped(tmp_path):
    items = _marks(tmp_path, f"{W2},Q1,a,2,Asha,2,,1,", f"{W2},Q2,a,2,Parth,1,,1,")
    chosen, notes = select_main_marks(items)
    assert [i.question_id for i in chosen] == ["Q2"]
    assert notes == [f"set {W2}: 1 items skipped, no row by main marker Parth"]


def test_w1_and_w3_use_kshitij(tmp_path):
    items = _marks(tmp_path, f"{W1},Q1,a,2,Aaron,0,,1,", f"{W1},Q1,a,2,Kshitij,2,,1,", f"{W3},Q1,a,2,Parth,0,,1,",
                   f"{W3},Q1,a,2,Kshitij,1,,1,")
    assert [(i.set_id, i.marker, i.mark) for i in primary_marks(items)] == [(W1, "Kshitij", F(2)), (W3, "Kshitij", F(1))]


def test_set_with_no_main_marker_named_yields_nothing_and_a_note(tmp_path):
    items = _marks(tmp_path, "team:w1,Q1,a,2,Amy,1,,1,", "team:w2,Q1,a,2,Amy,1,,1,", "team:w1,Q1,a,2,Bob,1,,1,")
    chosen, notes = select_main_marks(items)
    assert chosen == [] and notes == ["no main marker named for set team: 2 items skipped"]
    assert human_agreement(items) is None


def test_override_supplies_a_main_marker(tmp_path):
    items = _marks(tmp_path, "team:w1,Q1,a,2,Amy,1,,1,", "team:w1,Q1,a,2,Bob,2,,1,", f"{W2},Q1,a,2,Asha,2,,1,",
                   f"{W2},Q1,a,2,Parth,0,,1,")
    chosen, notes = select_main_marks(items, {"team": "Bob", W2: " Asha "})
    assert [(i.set_id, i.marker) for i in chosen] == [(W2, "Asha"), ("team:w1", "Bob")] and notes == []
    assert human_agreement(items, {"team": "Bob"}) == (0, 2)
    assert [i.marker for i in primary_marks(items, {"team": "Bob"})] == ["Parth", "Bob"]


def test_primary_is_not_special_and_match_is_exact(tmp_path):
    items = _marks(tmp_path, f"{W2},Q1,a,2,primary,2,,1,", f"{W2},Q1,a,2,Parth,1,,1,")
    assert [i.marker for i in primary_marks(items)] == ["Parth"]
    with pytest.raises(GroundTruthError, match=r"no rows by main marker 'Parth' \(markers present: parth, primary\)"):
        primary_marks(_marks(tmp_path, f"{W2},Q1,a,2,primary,2,,1,", f"{W2},Q1,a,2,parth,1,,1,"))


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
    good = write(tmp_path / "good" / "marks.csv", f"{W2},Q1,a,2,Parth,1,,1,", f"{W2},Q1,a,2,Asha,1,,1,", "team:w,Q1,a,2,m1,1,,1,")
    (good.parent / "scheme.json").write_text(json.dumps(SCHEME), encoding="utf-8")
    assert main([str(good.parent)]) == 0
    out = capsys.readouterr().out
    assert "1 double-marked" in out and "1 main-marker marks" in out and "note: no main marker named for set team" in out
    bad = write(tmp_path / "bad.csv", "s,Q1,a,2,m1,9,,1,")
    assert main([str(bad)]) == 1 and "row 2" in capsys.readouterr().out
    assert main([str(tmp_path / "missing")]) == 2
