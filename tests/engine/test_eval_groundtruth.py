import builtins
import importlib.util
import json
from fractions import Fraction as F
from pathlib import Path

import pytest

from eval.groundtruth import (GroundTruthError, counts, discover, human_agreement, load_marks_csv, load_package,
                              load_regions, load_scheme, load_transcript, load_transcripts)
from eval.thresholds import script_split
from gt_helpers import HEADER, SCHEME, make_package  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[2]
BOX = {"page": 1, "box": [0, 0, 1, 1]}


def write(path, *rows, header=HEADER):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(header + "".join(r + "\n" for r in rows), encoding="utf-8")
    return path


def items(tmp_path, *rows, name="m.csv"):
    return load_marks_csv(write(tmp_path / name, *rows), "pkg")


def test_parses_fractions_empty_marks_and_steps(tmp_path):
    got = items(tmp_path, 'S01,Q1,,2,1.5,"{""A1"": ""1.5""}",3,fine', "S01,Q2,A,3,,,3,unreadable", "S01,Q3,,1/2,0,,4,")
    assert [i.mark for i in got] == [F(3, 2), None, F(0)]
    assert got[0].step_marks == {"A1": F(3, 2)} and got[1].step_marks is None and got[2].max_marks == F(1, 2)
    assert got[1].key == ("pkg", "S01", "Q2", "A")
    assert counts(got) == {"rows": 3, "blank": 0, "marked": 2, "no_mark": 1}


@pytest.mark.parametrize("row", [
    "S01,Q1,,2,2.5,,1,",              # mark above max
    "S01,Q1,,0,0,,1,",                # non-positive max
    "S01,Q1,,two,1,,1,",              # not a number
    "S01,Q1,,2,-1,,1,",               # negative
    ",Q1,,2,1,,1,",                   # no script
    "../S01,Q1,,2,1,,1,",             # a path, not a code
    "S 01,Q1,,2,1,,1,",               # not a code
    "S01,,,2,1,,1,",                  # no question id
    "S01,Q1,,2,1,{bad json,1,",       # bad step json
    "S01,Q1,,2,1,[1],1,",             # step json not an object
    "S01,Q1,,2,1,,1",                 # short row
    "S01,Q1,,1/0,1,,1,",              # zero denominator
])
def test_bad_rows_rejected_with_row_number(tmp_path, row):
    with pytest.raises(GroundTruthError) as err:
        load_marks_csv(write(tmp_path / "m.csv", "S01,Q0,,2,1,,1,", row), "pkg")
    assert err.value.errors and err.value.errors[0].startswith("row 3:")


def test_duplicate_missing_columns_and_bad_package_code(tmp_path):
    with pytest.raises(GroundTruthError, match="duplicate"):
        items(tmp_path, "S01,Q1,,2,1,,1,", "S01,Q1,,2,2,,1,")
    assert len(items(tmp_path, "S01,Q1,A,2,1,,1,", "S01,Q1,B,2,2,,1,")) == 2          # the part is part of the key
    old = "set_id,question_id,part,max_marks,marker,mark,step_marks_json,page,notes\n"
    with pytest.raises(GroundTruthError, match="missing columns: script"):
        load_marks_csv(write(tmp_path / "old.csv", header=old), "pkg")
    with pytest.raises(GroundTruthError):
        load_marks_csv(write(tmp_path / "ok.csv", "S01,Q1,,2,1,,1,"), "../pkg")


def test_split_skips_the_other_sides_rows_unparsed(tmp_path):
    cal, test = (next(f"S{i}" for i in range(99) if script_split("pkg", f"S{i}") == s) for s in ("calibration", "test"))
    p = write(tmp_path / "m.csv", f"{cal},Q1,,2,2,,1,", f"{test},Q1,,2,999,,1,")        # the test row is invalid
    assert [i.script for i in load_marks_csv(p, "pkg", "calibration")] == [cal]
    with pytest.raises(GroundTruthError):
        load_marks_csv(p, "pkg", "test")


def test_blank_means_zero_with_blank_note_and_empty_mark_is_not_zero(tmp_path):
    got = items(tmp_path, "S01,Q1,,2,0,,1,blank page", "S01,Q2,,2,0,,1,wrong answer", "S01,Q3,,2,,,1,blank?")
    assert [i.is_blank for i in got] == [True, False, False]       # an empty mark is never a blank 0
    assert counts(got) == {"rows": 3, "blank": 1, "marked": 1, "no_mark": 1}


def test_human_agreement_compares_marks_with_second_by_key(tmp_path):
    marks = items(tmp_path, "S01,Q1,,2,2,,1,", "S01,Q2,,2,1.5,,1,", "S01,Q3,,2,,,1,", "S01,Q4,,2,1,,1,", name="a.csv")
    second = items(tmp_path, "S01,Q1,,2,0,,1,", "S01,Q2,,2,1,,1,", "S01,Q3,,2,2,,1,", "S01,Q4,,2,,,1,", "S02,Q1,,2,2,,1,",
                   name="b.csv")
    assert human_agreement(marks, second) == (1, 2)       # Q1 differs by more than K5 (0.5 of 2), Q2 agrees; Q3 and Q4 have an empty side
    assert human_agreement(marks, []) is None
    assert human_agreement(marks, items(tmp_path, "S01,Q1,,4,2,,1,", name="c.csv")) is None    # a different maximum


def test_package_json_subject_must_be_maths_or_theory(tmp_path):
    for subject, ok in [("maths", True), ("theory", True), ("english", False), ("Maths", False), (None, False)]:
        folder = tmp_path / f"p-{ok}-{subject}"
        folder.mkdir()
        (folder / "package.json").write_text(json.dumps({"subject": subject}), encoding="utf-8")
        if ok:
            assert load_package(folder).subject == subject and load_package(folder).code == folder.name
        else:
            with pytest.raises(GroundTruthError, match="no English"):
                load_package(folder)
    (tmp_path / "dot.name").mkdir()
    (tmp_path / "dot.name" / "package.json").write_text('{"subject": "maths"}', encoding="utf-8")
    with pytest.raises(GroundTruthError, match="package code"):
        load_package(tmp_path / "dot.name")                    # a folder name that is not a code
    with pytest.raises(GroundTruthError, match="unreadable"):
        load_package(tmp_path / "nothing-here")
    (tmp_path / "bad-json").mkdir()
    (tmp_path / "bad-json" / "package.json").write_text("{", encoding="utf-8")
    with pytest.raises(GroundTruthError):
        load_package(tmp_path / "bad-json")


def regions_file(tmp_path, data):
    p = tmp_path / "regions.json"
    p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return p


def test_regions_load_with_several_boxes_in_reading_order(tmp_path):
    got = load_regions(regions_file(tmp_path, {"S01": {"Q21": [{"page": 3, "box": [0.1, 0.1, 0.9, 0.3]},
                                                              {"page": 4, "box": [0, 0, 1, 0.2]}]}}))
    first, second = got["S01"]["Q21"]
    assert (first.page, first.box) == (3, (0.1, 0.1, 0.9, 0.3)) and second.page == 4 and second.box == (0.0, 0.0, 1.0, 0.2)


@pytest.mark.parametrize("data", [
    "[]", "not json",
    {"../S01": {"Q1": [BOX]}},                                      # script is not a code
    {"S01": []},                                                    # not keyed by question
    {"S01": {"Q1": []}},                                            # blank answers have no entry, not an empty one
    {"S01": {"": [BOX]}},
    {"S01": {"Q1": [{"page": 0, "box": [0, 0, 1, 1]}]}},            # pages start at 1
    {"S01": {"Q1": [{"page": 1.5, "box": [0, 0, 1, 1]}]}},
    {"S01": {"Q1": [{"page": True, "box": [0, 0, 1, 1]}]}},
    {"S01": {"Q1": [{"page": "1", "box": [0, 0, 1, 1]}]}},
    {"S01": {"Q1": [{"page": 1, "box": [0, 0, 1]}]}},               # three numbers
    {"S01": {"Q1": [{"page": 1, "box": [0, 0, 1, 1.2]}]}},          # beyond the page
    {"S01": {"Q1": [{"page": 1, "box": [-0.1, 0, 1, 1]}]}},
    {"S01": {"Q1": [{"page": 1, "box": [0.5, 0, 0.5, 1]}]}},        # x0 == x1
    {"S01": {"Q1": [{"page": 1, "box": [0, 0.9, 1, 0.1]}]}},        # y0 > y1
    {"S01": {"Q1": [{"page": 1, "box": [0, 0, "1", 1]}]}},
    {"S01": {"Q1": [{"page": 1}]}},
    {"S01": {"Q1": [{"page": 1, "box": [0, 0, 1, 1], "extra": 1}]}},
    {"S01": {"Q1": [[1, [0, 0, 1, 1]]]}},
])
def test_regions_validated_strictly(tmp_path, data):
    with pytest.raises(GroundTruthError):
        load_regions(regions_file(tmp_path, data))


def test_regions_scripts_filter_leaves_other_scripts_unvalidated(tmp_path):
    p = regions_file(tmp_path, {"S01": {"Q1": [BOX]}, "S02": {"Q1": []}})
    assert set(load_regions(p, {"S01"})) == {"S01"}
    with pytest.raises(GroundTruthError):
        load_regions(p)


def test_transcripts_load_for_the_requested_scripts_only(tmp_path):
    for script in ("S01", "S02"):
        (tmp_path / "transcripts" / script).mkdir(parents=True)
        (tmp_path / "transcripts" / script / "Q1.txt").write_text(f"text {script} [?]\nline", encoding="utf-8")
    assert load_transcripts(tmp_path, {"S01"}) == {("S01", "Q1"): "text S01 [?]\nline"}
    assert load_transcript(tmp_path, "S01", "Q9") is None and load_transcripts(tmp_path, {"S03"}) == {}
    for script, qid in [("../S01", "Q1"), ("S01", "../Q1"), ("S01", "a/b"), ("S01", ".."), ("S/01", "Q1"), ("S01", "")]:
        with pytest.raises(GroundTruthError):
            load_transcript(tmp_path, script, qid)
    with pytest.raises(GroundTruthError):
        load_transcripts(tmp_path, {"../x"})


def test_scheme_loads_through_the_app_reader_as_a_draft(tmp_path):
    p = tmp_path / "scheme.json"
    p.write_text(json.dumps(SCHEME), encoding="utf-8")
    scheme = load_scheme(p)
    assert scheme.set_id == "set-1" and scheme.status.value == "draft"


def test_discover_lists_only_the_requested_split_and_never_opens_a_script(make_package, monkeypatch):
    pkg = make_package(cal=2, test=3)
    root = pkg.path.parents[1]
    opened = []
    real_open, real_read = builtins.open, Path.read_bytes
    monkeypatch.setattr(builtins, "open", lambda f, *a, **k: (opened.append(str(f)), real_open(f, *a, **k))[1])
    monkeypatch.setattr(Path, "read_bytes", lambda self: (opened.append(str(self)), real_read(self))[1])
    cal, notes = discover(root, "calibration")
    fin, _ = discover(root, "final")
    assert [(p.code, p.subject, p.scripts) for p in cal] == [("maths-t", "maths", tuple(sorted(pkg.cal)))]
    assert fin[0].scripts == tuple(sorted(pkg.test)) and not set(cal[0].scripts) & set(fin[0].scripts)
    assert not [p for p in opened if p.endswith(".pdf")] and not notes


def test_discover_empty_sides_unknown_subjects_and_bad_folders(make_package, tmp_path):
    pkg = make_package(cal=2, test=0)
    make_package("sci-1", "theory", cal=0, test=1, root=pkg.path.parents[1])
    (pkg.path.parent / "english-1").mkdir()
    (pkg.path.parent / "english-1" / "package.json").write_text('{"subject": "english"}', encoding="utf-8")
    (pkg.path.parent / "not.a.code").mkdir()
    root = pkg.path.parents[1]
    final, notes = discover(root, "final")
    assert [(p.code, len(p.scripts)) for p in final] == [("maths-t", 0), ("sci-1", 1)]
    assert "package maths-t: no test scripts" in notes and any("english-1" in n for n in notes)
    assert any("not.a.code" in n for n in notes)
    cal, notes = discover(root, "calibration")
    assert [len(p.scripts) for p in cal] == [2, 0] and "package sci-1: no calibration scripts" in notes
    assert discover(tmp_path / "nope", "final") == ([], ["no packages folder under nope"])
    with pytest.raises(ValueError):
        discover(tmp_path, "everything")
    only = make_package("only", cal=0, test=1, root=tmp_path / "other").path.parents[1]
    empty, notes = discover(only, "calibration")
    assert "no calibration scripts found" in notes and not empty[0].scripts


def _validate():
    spec = importlib.util.spec_from_file_location("gt_validate", ROOT / "scripts" / "groundtruth" / "validate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.main


def test_validate_cli_package_checks_and_exit_codes(make_package, tmp_path, capsys):
    main = _validate()
    good = make_package(rows=["{cal},Q1,,2,2,,1,", "{test},Q1,,2,,,1,unreadable", "{test},Q2,,2,0,,1,blank"],
                        regions={"{cal}": {"Q1": [BOX]}, "{test}": {"Q1": [BOX]}}, second=["{cal},Q1,,2,1,,1,"])
    assert main([str(good.path)]) == 0
    out = capsys.readouterr().out
    assert ("maths-t (maths): 2 scripts (1 calibration, 1 test), 3 rows, 1 marked, 1 blank, "
            "1 with no agreed mark, 1 double-marked") in out
    assert main([str(good.path.parent)]) == 0                                  # the packages folder
    bad = make_package("bad-pkg", rows=["{cal},Q1,,2,2,,1,", "{cal},Q9,,2,2,,1,", "{test},Q1,,2,0,,1,blank"],
                       regions={"{cal}": {"Q1": [BOX]}, "{test}": {"Q1": [BOX]}}, root=tmp_path / "second")
    assert main([str(bad.path)]) == 1
    out = capsys.readouterr().out
    assert "1 marked answers with no entry in regions.json" in out and "1 blank answers that have a regions.json entry" in out
    assert "1 rows whose question_id is not in scheme.json" in out
    csv_bad = write(tmp_path / "x" / "marks.csv", "S01,Q1,,2,9,,1,")
    assert main([str(csv_bad)]) == 1 and "row 2" in capsys.readouterr().out
    assert main([str(tmp_path / "missing")]) == 2
