"""Links between the app and the OCR bake-off (research only): shared normaliser, grouping and reference parity.
Parity needs KARMA_RUN_MODELS=1 and the bake-off data."""
from __future__ import annotations

import json
import os

import pytest
import sympy as sp

from karma.scoring import maths
from karma.scoring.latex import try_linear
from karma_ml.hwr import recognizers as r
from karma_web.config import Settings

TRUTH = r.DATA / "bakeoff" / "truth.jsonl"


def test_truth_lines_agree_with_bakeoff_normaliser():
    if not TRUTH.exists():
        pytest.skip("bake-off truth.jsonl not present")
    from research.ocr_bakeoff import score

    rows = [json.loads(r) for r in TRUTH.read_text(encoding="utf-8").splitlines() if r.strip()]
    linear = parsed = compared = 0
    bad = []
    for r in rows:
        lin = try_linear(r["latex"])
        if not lin:
            continue
        linear += 1
        try:
            ours = [p.value for p in maths.parse_chain(lin)]
        except (maths.Unsupported, maths.InvalidMaths):
            continue
        parsed += 1
        theirs = score.to_sympy(score.normalise(r["latex"]))
        if theirs is None:
            continue
        compared += 1
        if len(ours) != len(theirs) or not all(
                sp.simplify(a - b) == 0 or score._zero(a - b) is True for a, b in zip(ours, theirs)):
            bad.append((r["latex"], lin))
    print(f"\ntruth lines {len(rows)}: linear {linear}, parsed {parsed}, compared {compared}, mismatched {len(bad)}")
    assert linear and parsed and compared
    assert not bad, bad


def test_bakeoff_candidates_use_the_same_grouping():
    from research.ocr_bakeoff import candidates
    from karma_ml.hwr import recognizers
    assert candidates._merge_lines is recognizers._merge_lines


@pytest.mark.skipif(os.environ.get("KARMA_RUN_MODELS") != "1", reason="set KARMA_RUN_MODELS=1 to load TexTeller")
def test_parity_with_bakeoff_reference(tmp_path):
    """Same line boxes as the bake-off's ppocr5_texteller run (texteller 1.0.2, transformers 4.47): >= 98% of line
    strings identical and CER within +-0.005 (score.py normaliser and alignment)."""
    import cv2
    from research.ocr_bakeoff import score
    bake = r.DATA / "bakeoff"
    ref = bake / "preds" / "ppocr5_texteller"
    if not ref.is_dir():
        pytest.skip(f"no bake-off reference outputs in {ref}")
    m = r.TexTellerLines(threads=Settings().hwr_threads)
    out = tmp_path / "texteller_karma"
    out.mkdir()
    same = total = 0
    diffs = []
    for f in sorted(ref.glob("P*.json")):
        doc = json.loads(f.read_text(encoding="utf-8"))
        bgr = cv2.imread(str(bake / "pages" / f"{doc['page']}.png"), cv2.IMREAD_COLOR)
        got = m.read_lines(bgr, [ln["bbox"] for ln in doc["lines"]])
        for ln, g in zip(doc["lines"], got):
            total += 1
            if g.text == ln["text"]:
                same += 1
            else:
                diffs.append((doc["page"], ln["text"], g.text))
        lines = [{"text": g.text, "conf": g.confidence, "bbox": list(g.box)} for g in got if g.text.strip()]
        (out / f.name).write_text(json.dumps({"page": doc["page"], "lines": lines}), encoding="utf-8")
    truth = score.load_truth(bake / "truth.jsonl")
    cer_ref = score.score_candidate(truth, ref)["all"]["cer"]
    cer_new = score.score_candidate(truth, out)["all"]["cer"]
    print(f"\nparity: {same}/{total} identical lines; CER {cer_new:.4f} vs reference {cer_ref:.4f}; diffs {diffs[:10]}")
    assert same / total >= 0.98
    assert abs(cer_new - cer_ref) <= 0.005
