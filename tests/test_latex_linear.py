"""T031: LaTeX -> linear text whitelist walk (karma/scoring/latex.py)."""
import time

import pytest

from karma.scoring import maths
from karma.scoring.latex import to_linear, try_linear


@pytest.mark.parametrize("latex, linear", [
    (r"$x=\frac{-b}{2a}$", "x=((-b)/(2a))"),
    (r"$$2x^{2}-5x+3=0$$", "2x^2-5x+3=0"),
    (r"\[ b^{2}-4ac \]", "b^2-4a*c"),
    (r"\(x = 3\)", "x=3"),
    (r"(x-3)(x+3)=x^{2}-9", "(x-3)(x+3)=x^2-9"),
    (r"\sqrt{b^{2}-4ac}", "sqrt(b^2-4a*c)"),
    (r"\dfrac{3}{4}+\tfrac12", "((3)/(4))+((1)/(2))"),
    (r"\left(\frac{1}{2}\right)^{2}", "(((1)/(2)))^2"),
    (r"x^{-1}", "x^(-1)"),
    (r"x^23", "x^2*3"),                      # TeX: only the first token is raised
    (r"x_{2}+x_1", "x_2+x_1"),
    (r"2 \times 3 \times 4 \div 6", "2*3*4/6"),
    ("6 × 7 − 8 ÷ 2 × 1", "6*7-8/2*1"),
    (r"x\cdot 5 = 3\cdot x", "x*5=3*x"),
    (r"(10 \cdot 5)^{2}+(14)^{2}", "(10.5)^2+(14)^2"), ("306·25", "306.25"), (r"2\cdot5", "2.5"),
    (r"\frac{250-125}{4.}", "((250-125)/(4))"),
    (r"\sqrt 4 + \sqrt{16}5", "sqrt(4)+sqrt(16)5"),
    ("√225=15", "sqrt(225)=15"),
    ("√(x+1)", "sqrt(x+1)"),
    (r"1\,000 + 1 2 5", "1000+125"),         # TeX ignores spaces between digits
    (r"2ab", "2a*b"),
    (r"-.5x", "-0.5x"),
    (r"\therefore x = 5.", "x=5"),
    (r"\Rightarrow x^{2} \quad = \; 4", "x^2=4"),
    (r"{x}^{2}", "x^2"),
    ("x~=~2", "x=2"),
])
def test_accepts_cbse_steps(latex, linear):
    assert to_linear(latex) == linear
    maths.parse_chain(linear)                # the output is readable by the maths checker


@pytest.mark.parametrize("latex", [
    r"\sqrt[3]{8}", r"x=\frac{5\pm 1}{4}", r"x \le 3", "x<3", r"x \neq 2", r"\sin\theta", "sin^{2}x",
    r"\log 2", "ln x", r"2\pi r", r"\text{Hence } x=2", r"\mathrm{d}x", "50%", r"50\%", r"90^{\circ}",
    "10,000", r"\foo x", "{x+1", "x+1}", "F(x,y)", r"\left[ x \right]", "x^2^3", "{a+b}^2", r"2\frac{1}{2}", "answer", "x'",
    r"x=1{2}", r"{1}{2}", r"x=3\quad 5", r"3\;5", r"3\ 5", "3~5", r"2\cdot .5", r"1\cdot2\cdot3", r"3.2\cdot5", r"\sqrt 16", r"\sqrt 1 6",
    "", "   ", r"\Rightarrow", r"x = 2 \Rightarrow y = 3", "θ=30",
])
def test_refuses(latex):
    with pytest.raises(maths.Unsupported):
        to_linear(latex)
    assert try_linear(latex) == ""


def test_limits():
    assert try_linear("1+" * 151) == ""                              # longer than maths.MAX_CHARS
    assert to_linear("{" * 20 + "x" + "}" * 20) == "x"
    assert try_linear("{" * 21 + "x" + "}" * 21) == ""               # brace depth > 20
    assert try_linear(r"\frac{1}{x}" * 40) == ""                     # output too long for the checker


@pytest.mark.parametrize("hostile", [
    r"\input{/etc/passwd}", r"\def\x{\x}\x", r"\csname foo\endcsname", "{" * 1000 + "}" * 1000,
    "__import__('os').system('calc')", "x" * 100_000, r"\write18{calc}", "$x$ $y$", None, 12,
])
def test_hostile_input_is_refused_quickly(hostile):
    t = time.perf_counter()
    assert try_linear(hostile) == ""
    assert time.perf_counter() - t < 0.5


def test_tower_exponent_is_refused_by_the_checker_not_evaluated():
    line = to_linear(r"10^{10^{10^{10}}}")
    assert line == "10^(10^(10^(10)))"
    t = time.perf_counter()
    assert maths.verify_step(line, "1").status is maths.Status.REFER
    assert time.perf_counter() - t < 0.5


def test_feeds_verify_step():
    v = maths.verify_step(to_linear(r"x = \frac{5 + \sqrt{25-24}}{4}"), "3/2")
    assert v.status is maths.Status.EVIDENCED
    v = maths.verify_step(to_linear(r"\sqrt{225} = 16"), "15")
    assert v.status is maths.Status.NOT_EVIDENCED


def test_ordinary_digit_joins_still_work():
    assert to_linear(r"x=1\,2") == "x=12"      # thin space is digit grouping
    assert to_linear(r"x=3\quad y") == "x=3y"  # spacing next to a letter is harmless
