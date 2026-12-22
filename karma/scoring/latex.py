"""T031: TexTeller LaTeX line -> plain linear text for karma.scoring.maths.

A whitelist token walk. Nothing is evaluated: the output is only a string that maths.tokenize/parse
read under their own limits. Anything outside the whitelist raises maths.Unsupported, so the step is
referred to a teacher instead of being guessed. Student content (and the OCR's reading of it) is untrusted.

Accepted: digits and decimals, single letters (a run such as 2ab becomes 2a*b), + - = ( ) * /,
\\times \\cdot -> *, \\div -> /, \\frac/\\dfrac/\\tfrac{a}{b} -> ((a)/(b)), \\sqrt{a} -> sqrt(a),
^{e} / ^d -> ^(e) / ^d, digit-only subscripts (x_{2} -> x_2), unicode − × ÷ · √.
A raised dot between two digits is a decimal point (10 \\cdot 5 -> 10.5), as it is written by hand.
Refused: digits across a brace (1{2}), a spacing command other than \\, between digits, a second raised dot (1\\cdot 2\\cdot 3),
unbraced multi-digit \\sqrt 16.
Dropped: $ $$ \\[ \\] \\( \\) wrappers, \\left \\right, spacing (\\, \\; \\: \\! \\  \\quad \\qquad ~),
grouping braces, a leading \\therefore or \\Rightarrow, one trailing full stop (also before a closing brace).
"""
from __future__ import annotations

import re

from karma.scoring.maths import MAX_CHARS, Unsupported

MAX_BRACE_DEPTH = 20

_TOKEN = re.compile(r"\\[A-Za-z]+|\\.|\s|.", re.S)
_FRACS = {r"\frac", r"\dfrac", r"\tfrac"}
_TIMES = {r"\times", r"\cdot", "×", "·", "*"}
_DIVIDE = {r"\div", "÷", "/"}
_SPACING = {r"\,", r"\;", r"\:", r"\!", "\\ ", r"\quad", r"\qquad", "~"}
_LEADERS = {r"\therefore", r"\Rightarrow"}
_OPS = {"+": "+", "-": "-", "−": "-", "=": "=", "(": "(", ")": ")"}
# letter runs that are words or functions written without a backslash ("sin x", "ans") are refused
_FUNCS = ("sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "exp", "lim")
_WORDS = {"and", "or", "is", "of", "the", "so", "to", "as", "in", "on", "by", "if", "we", "let", "ans", "sol",
          "put", "are", "not", "be", "it", "at"}
_MAX_RUN = 3


def _digit(tok: str) -> bool:
    return len(tok) == 1 and "0" <= tok <= "9"


def _unwrap(s: str) -> str:
    s = s.strip()
    for a, b in (("$$", "$$"), ("$", "$"), ("\\[", "\\]"), ("\\(", "\\)")):
        if len(s) >= len(a) + len(b) and s.startswith(a) and s.endswith(b):
            return s[len(a):len(s) - len(b)].strip()
    return s


class _Walk:
    def __init__(self, tokens: list[str]) -> None:
        self.t, self.i = tokens, 0

    def peek(self) -> str | None:
        while self.i < len(self.t) and (self.t[self.i].isspace() or self.t[self.i] in _SPACING):
            self.i += 1
        return self.t[self.i] if self.i < len(self.t) else None

    def group(self, depth: int, closing: str | None) -> str:
        """Linear text up to `closing` ("}") or the end of input when closing is None."""
        if depth > MAX_BRACE_DEPTH:
            raise Unsupported("braces nested too deeply")
        out: list[str] = []
        last = ""                                 # "sup" right after a superscript, else ""

        def atom(s: str) -> None:
            nonlocal last
            prev = out[-1][-1] if out else ""
            if prev.isdigit() and s[0].isdigit() and last != "sup":
                raise Unsupported("digits across a brace or script boundary are ambiguous")   # 1{2} is 12 in TeX
            # adjacent operands: explicit * except number-then-letter (2x), so x2 is never read as a subscript
            if prev.isalnum() and s[0].isalnum() and not (prev.isdigit() and s[0].isalpha() and last != "sup"):
                out.append("*")
            out.append(s)
            last = ""

        while True:
            tok = self.peek()
            if tok is None:
                if closing:
                    raise Unsupported("unbalanced braces")
                break
            if tok == closing:
                self.i += 1
                break
            self.i += 1
            if _digit(tok) or (tok == "." and self.peek_digit()):
                atom(self.number(tok))
            elif tok.isascii() and tok.isalpha():
                run = tok
                while self.i < len(self.t) and self.t[self.i].isascii() and self.t[self.i].isalpha():
                    run += self.t[self.i]
                    self.i += 1
                low = run.lower()
                if len(run) > _MAX_RUN or low in _WORDS or any(f in low for f in _FUNCS):
                    raise Unsupported(f"word or function {run[:12]!r}")
                for ch in run:
                    atom(ch)
            elif tok in _OPS:
                out.append(_OPS[tok])
                last = ""
            elif tok in _TIMES:
                if tok in (r"\cdot", "·") and out and out[-1][-1:].isdigit() and (
                        _digit(self.peek() or "") or self.peek() == "."):
                    raise Unsupported("a raised dot between digits may be a decimal point")
                out.append("*")
                last = ""
            elif tok in _DIVIDE:
                out.append("/")
                last = ""
            elif tok == "{":
                inner = self.group(depth + 1, "}")
                if re.fullmatch(r"[A-Za-z0-9._]+", inner):
                    atom(inner)
                elif inner:                       # {a+b}^2 is ambiguous on paper, so ^ after it is refused
                    out.append(inner)
                    last = "group"
            elif tok == "^":
                if last in ("sup", "group") or not out:
                    raise Unsupported("misplaced superscript")
                e = self.arg(depth)
                out.append(f"^{e}" if len(e) == 1 else f"^({e})")
                last = "sup"
            elif tok == "_":
                sub = self.arg(depth)
                if not (out and out[-1].isalpha() and len(out[-1]) == 1 and sub.isdigit()):
                    raise Unsupported("only digit subscripts on a letter")
                out[-1] += "_" + sub
            elif tok in _FRACS:
                if out and out[-1][-1:].isdigit() and last != "sup":
                    raise Unsupported("mixed number or product? 2\\frac{1}{2} is ambiguous")
                a, b = self.arg(depth), self.arg(depth)
                atom(f"(({a})/({b}))")
            elif tok == r"\sqrt" or tok == "√":
                nxt = self.peek()
                if nxt == "[":
                    raise Unsupported("only square roots are checked")
                if tok == "√" and nxt == "(":
                    atom("sqrt")                  # √(x+1): the bracket follows as usual
                else:
                    bare = tok == r"\sqrt" and _digit(nxt or "")
                    a = self.arg(depth, digit_run=tok == "√")
                    if bare and _digit(self.peek() or ""):
                        raise Unsupported("unbraced \\sqrt takes one token: \\sqrt 16 is not sqrt(16)")
                    atom(f"sqrt({a})")
            elif tok in (r"\left", r"\right"):
                if self.peek() == ".":
                    self.i += 1
                elif self.peek() not in ("(", ")"):
                    raise Unsupported("only round brackets are checked")
            elif tok in _LEADERS and not out:
                pass
            elif tok == "." and closing and self.peek() == closing:
                pass                                     # a full stop after the last number: \frac{125}{4.}
            elif tok == "}":
                raise Unsupported("unbalanced braces")
            else:
                raise Unsupported(f"unsupported {tok[:12]!r}")
        return "".join(out)

    def peek_digit(self) -> bool:
        return self.i < len(self.t) and _digit(self.t[self.i])

    def number(self, first: str) -> str:
        """Digits (spaces and thin spaces between digits are ignored, as in TeX) with one optional decimal point."""
        s = "0." if first == "." else first
        while True:
            j, odd = self.i, False
            while j < len(self.t) and (self.t[j].isspace() or self.t[j] in _SPACING):
                odd = odd or self.t[j] in _SPACING and self.t[j] != r"\,"
                j += 1
            joins = j < len(self.t) and (_digit(self.t[j]) or (self.t[j] == "." and j + 1 < len(self.t)
                                                               and _digit(self.t[j + 1])))
            if odd and joins:
                raise Unsupported("spacing other than a thin space between digits")   # 3\quad 5 is not 35
            if j < len(self.t) and _digit(self.t[j]):
                s += self.t[j]
            elif j < len(self.t) and self.t[j] == "." and "." not in s and j + 1 < len(self.t) \
                    and _digit(self.t[j + 1]):
                s += "."
            elif j + 1 < len(self.t) and self.t[j] in (r"\cdot", "·") and "." not in s and _digit(
                    self.t[j + 1].strip() or (self.t[j + 2] if j + 2 < len(self.t) else "")):
                s += "."                                                   # 10·5 is how 10.5 is written by hand
            elif j < len(self.t) and self.t[j] == "," and j + 1 < len(self.t) and _digit(self.t[j + 1]):
                raise Unsupported("thousands separators are not checked")
            else:
                return s
            self.i = j + 1

    def arg(self, depth: int, digit_run: bool = False) -> str:
        """Argument of \\frac, \\sqrt, ^ or _: a {group}, or a single digit or letter."""
        tok = self.peek()
        if tok is None:
            raise Unsupported("missing argument")
        self.i += 1
        if tok == "{":
            s = self.group(depth + 1, "}")
        elif _digit(tok):
            s = self.number(tok) if digit_run else tok
        elif tok.isascii() and tok.isalpha():
            s = tok
        else:
            raise Unsupported(f"unsupported argument {tok[:12]!r}")
        if not s:
            raise Unsupported("empty argument")
        return s


def to_linear(latex: str) -> str:
    """Convert one LaTeX line to linear text for maths.verify_step; raise maths.Unsupported otherwise."""
    if not isinstance(latex, str):
        raise Unsupported("not text")
    if len(latex) > MAX_CHARS:
        raise Unsupported("line too long")
    s = _unwrap(latex)
    if s.endswith(".") and not s.endswith(".."):
        s = s[:-1]
    out = _Walk(_TOKEN.findall(s)).group(0, None)
    if not out:
        raise Unsupported("empty")
    if len(out) > MAX_CHARS:
        raise Unsupported("line too long")
    return out


def try_linear(latex: str) -> str:
    """to_linear, or "" when the line is not supported."""
    try:
        return to_linear(latex)
    except Unsupported:
        return ""
