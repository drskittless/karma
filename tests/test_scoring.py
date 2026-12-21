"""Shadow scoring: AT-20, AT-21 and M12/M13 logic. Stub models only: these tests check the decision rules,
not model accuracy."""
import pytest

from karma.fixtures import q21a
from karma.marking.totals import compute
from karma.marking.workspace import Decision
from karma.scoring import maths
from karma.scoring.maths import Status, verify_step
from karma.scoring.shadow import Hidden, ShadowLog

from conftest import ev


# ---- AT-21: student text is never executed ----------------------------------------------------------
@pytest.mark.parametrize("hostile", [
    "__import__('os').system('echo hi')", "eval(1+1)", "exec('x=1')", "open('f')", "lambda: 1",
    "1; import os", "9^99999", "2" * 40, "(" * 60 + "1" + ")" * 60, "abc + 1",
])
def test_at21_parser_refuses_code_and_unbounded_input(hostile, monkeypatch):
    for banned in ("eval", "exec", "sympify", "parse_expr"):
        monkeypatch.setattr(maths.sp, banned, lambda *a, **k: pytest.fail(f"{banned} called"), raising=False)
    with pytest.raises((maths.Unsupported, maths.InvalidMaths)):
        maths.parse(hostile)
    assert verify_step(hostile, "126").status is Status.REFER


def test_maths_division_by_zero_is_invalid():
    with pytest.raises(maths.InvalidMaths):
        maths.parse("5/(3-3)")


# ---- M12 step checks on the real Q21(A) scheme --------------------------------------------------------
def steps():
    q = q21a.scheme().question("Q21")
    return {s.id: s for o in q.options for s in o.steps}


@pytest.mark.parametrize("line,step,expected", [
    ("t60 = 8 + 59(2) = 126", "A1", Status.EVIDENCED),
    ("t_60 = 8 + 59 × 2 = 126", "A1", Status.EVIDENCED),
    ("t60 = 126", "A1", Status.NOT_EVIDENCED),                    # value without the authorised method
    ("t60 = 8 + 59(2) = 128", "A1", Status.NOT_EVIDENCED),        # invalid transition
    ("t51 = 108", "A2", Status.EVIDENCED),                        # scheme asks for the value only
    ("S = 10/2 x (108 + 126) = 1170", "A3", Status.EVIDENCED),
    ("S = 5(234) = 1170", "A3", Status.NOT_EVIDENCED),            # different working, not the listed method
    ("230 = 6 + (n-1)7", "B1", Status.REFER),                     # no automatic check in the scheme
])
def test_m12_q21_steps(line, step, expected):
    s = steps()[step]
    assert verify_step(line, s.check_result, s.check_method).status is expected


# ---- Shadow isolation -----------------------------------------------------------------------------------
def test_shadow_proposals_hidden_and_never_change_marks(released):
    cap, ws = released
    ws.record("o", "Q21", "A", "A1", Decision.NO_AWARD, ev(cap, 7), "ex1", 0)
    before = compute(ws.scheme, ws)
    log = ShadowLog()
    log.add("BK0001", "Q21", "A1", "evidenced", 1, "m12-v0")
    assert compute(ws.scheme, ws) == before
    with pytest.raises(Hidden):
        log.for_examiner("BK0001")
    log.authorise_display("AUTH-REF-PLACEHOLDER")
    assert len(log.for_examiner("BK0001")) == 1
