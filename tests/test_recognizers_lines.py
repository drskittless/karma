"""Line grouping of detector boxes (T029): superscripts and fraction parts stay with their line, neighbouring
lines stay apart. Boxes are synthetic (x0, y0, x1, y1) page pixels; no model is loaded."""
from __future__ import annotations

import cv2
import numpy as np
import pytest

from karma_ml.hwr.recognizers import Reading, _ink, _join_fractions, _merge_lines, page_text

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


TOP, BOTTOM = (100, 40, 400, 110), (230, 108, 300, 175)      # "x = 125" and the 4 under the 125
PEN, RULE = (160, 90, 40), (225, 205, 150)                   # BGR: blue pen, pale printed line


def _page(*strokes):
    img = np.full((220, 500, 3), 255, np.uint8)
    cv2.putText(img, "x = 125", (110, 95), cv2.FONT_HERSHEY_SIMPLEX, 1.8, PEN, 4)
    cv2.putText(img, "4", (245, 168), cv2.FONT_HERSHEY_SIMPLEX, 1.6, PEN, 4)
    for a, b, colour in strokes:
        cv2.line(img, a, b, colour, 4)
    return _ink(img)


@pytest.mark.parametrize("bar", [((225, 108), (310, 108)), ((225, 112), (310, 105)), ((200, 107), (330, 107))])
def test_the_bottom_of_a_fraction_joins_its_top(bar):
    assert _join_fractions(_page((*bar, PEN)), [[TOP], [BOTTOM]]) == [[TOP, BOTTOM]]


@pytest.mark.parametrize("strokes", [
    [], [((0, 108), (499, 108), RULE)], [((0, 108), (499, 108), PEN)], [((225, 108), (245, 108), PEN)],
    [((225, 60), (310, 60), PEN)]], ids=["no bar", "ruled line", "full-width line", "short dash", "stroke too high"])
def test_a_line_without_a_fraction_bar_stays_apart(strokes):
    assert _join_fractions(_page(*strokes), [[TOP], [BOTTOM]]) == [[TOP], [BOTTOM]]


def test_a_line_joins_only_when_every_box_is_directly_under_the_line_above():
    ink = _page(((225, 108), (310, 108), PEN))
    outside, lower = (20, 108, 80, 175), (230, 125, 300, 192)
    assert _join_fractions(ink, [[TOP], [outside, BOTTOM]]) == [[TOP], [outside, BOTTOM]]
    assert _join_fractions(ink, [[TOP], [lower]]) == [[TOP], [lower]]
    assert _join_fractions(ink, []) == []
