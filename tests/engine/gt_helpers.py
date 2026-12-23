"""Helpers for the eval tests: synthetic K26 package pieces and the `make_package` fixture (import it into a test
module; this folder has no conftest because tests/conftest.py already uses that name). No real data."""
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from PIL import Image

from eval.thresholds import script_split
from karma_web.pdfs import images_to_pdf

HEADER = "script,question_id,part,max_marks,mark,step_marks_json,page,notes\n"
SCHEME = {"set_id": "set-1", "version": "v1", "tick": "1", "questions": [
    {"id": "Q1", "title": "Find x", "choice_rule": "single",
     "options": [{"id": "A", "steps": [{"id": "A1", "ticks": 2, "description": "x", "check_result": "4"}]}]},
    {"id": "Q2", "title": "Either", "choice_rule": "refer", "options": [
        {"id": "A", "steps": [{"id": "A1", "ticks": 2, "description": "a", "check_result": "1"}]},
        {"id": "B", "steps": [{"id": "B1", "ticks": 2, "description": "b", "check_result": "2"}]}]},
    {"id": "Q3", "title": "", "choice_rule": "single",
     "options": [{"id": "A", "steps": [{"id": "A1", "ticks": 1, "description": "no check value"}]}]},
]}
REGION = {"page": 1, "box": [0.1, 0.1, 0.9, 0.5]}


def script_codes(package: str, side: str, n: int) -> list[str]:
    """The first n script codes S00, S01, ... that fall on `side` ("calibration" or "test") for this package."""
    out, i = [], 0
    while len(out) < n:
        if script_split(package, code := f"S{i:02d}") == side:
            out.append(code)
        i += 1
    return out


def page_png(colour) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (200, 300), colour).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def make_package(tmp_path):
    """make_package(code="maths-t", subject="maths", cal=("S..",), test=(...), rows=[csv rows], regions={...}, ...) -> namespace(path, cal, test)"""
    def make(code="maths-t", subject="maths", *, cal=1, test=1, rows=None, regions=None, scheme=SCHEME, second=None,
             transcripts=None, root=None):
        pkg = Path(root or tmp_path / "groundtruth") / "packages" / code
        (pkg / "scripts").mkdir(parents=True)
        (pkg / "package.json").write_text(json.dumps({"subject": subject}), encoding="utf-8")
        (pkg / "question_paper.pdf").write_bytes(images_to_pdf([page_png("white")]))
        (pkg / "scheme.json").write_text(json.dumps(scheme), encoding="utf-8")
        cals, tests = script_codes(code, "calibration", cal), script_codes(code, "test", test)
        for s in cals + tests:
            (pkg / "scripts" / f"{s}.pdf").write_bytes(images_to_pdf([page_png("white"), page_png("grey")]))
        names = {"{cal}": cals[:1], "{test}": tests[:1], "{cal1}": cals[1:2], "{test1}": tests[1:2]}

        def fill(text):                                  # {cal} is the first calibration script code, {cal1} the second
            for token, code_ in names.items():
                text = text.replace(token, code_[0] if code_ else "X")
            return text
        rows = rows if rows is not None else ["{cal},Q1,,2,2,,1,", "{test},Q1,,2,2,,1,"]
        (pkg / "marks.csv").write_text(fill(HEADER + "".join(r + "\n" for r in rows)), encoding="utf-8")
        regions = regions if regions is not None else {"{cal}": {"Q1": [REGION]}, "{test}": {"Q1": [REGION]}}
        (pkg / "regions.json").write_text(fill(json.dumps(regions)), encoding="utf-8")
        if second is not None:
            (pkg / "marks_second.csv").write_text(fill(HEADER + "".join(r + "\n" for r in second)), encoding="utf-8")
        for (script, qid), text in (transcripts or {}).items():
            (pkg / "transcripts" / fill(script)).mkdir(parents=True, exist_ok=True)
            (pkg / "transcripts" / fill(script) / f"{qid}.txt").write_text(text, encoding="utf-8")
        return SimpleNamespace(path=pkg, cal=cals, test=tests)
    return make
