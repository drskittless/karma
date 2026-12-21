"""Line grouping of detector boxes (T029): superscripts and fraction parts stay with their line, neighbouring
lines stay apart. Boxes are synthetic (x0, y0, x1, y1) page pixels; no model is loaded."""
from __future__ import annotations

from karma_ml.hwr.recognizers import Reading, _merge_lines, page_text

LINE = (100, 100, 400, 160)                  # "x + 1 ="


def test_superscript_joins_its_line():
    sup = (405, 70, 430, 112)                # exponent: centre (91) above the line; 30% of its height overlaps
    assert _merge_lines([sup, LINE]) == [[LINE, sup]]


def test_fraction_parts_join_their_line():
    num, den = (420, 80, 480, 125), (420, 135, 480, 182)
    lines = _merge_lines([den, LINE, num])
    assert len(lines) == 1 and set(lines[0]) == {LINE, num, den} and lines[0][0] == LINE


def test_neighbouring_lines_stay_apart():
    below = (100, 170, 400, 230)
    touching = (100, 150, 400, 210)          # overlaps LINE by 10 px = 17% of its height: still its own line
    assert _merge_lines([below, LINE]) == [[LINE], [below]]
    assert _merge_lines([touching, LINE]) == [[LINE], [touching]]


def test_boxes_left_to_right_and_lines_top_down():
    a, b, c = (300, 300, 400, 350), (100, 302, 250, 352), (100, 100, 200, 150)
    assert _merge_lines([a, b, c]) == [[c], [b, a]]
    assert _merge_lines([]) == []


def test_page_text_keeps_exponent_on_its_line():
    rs = [Reading("y=3", 0.9, (100, 170, 300, 230)), Reading("2", 0.8, (205, 70, 230, 112)),
          Reading("x", 0.9, (100, 100, 200, 160))]
    assert page_text(rs) == "x 2\ny=3"
