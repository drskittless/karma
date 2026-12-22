"""M12 step-wise mathematics: restricted parser + bounded SymPy checks.

Student text is never executed or passed to eval/sympify/parse_expr. A hand-written recursive-descent parser
accepts only numbers, single-letter variables (optionally subscripted, e.g. t60, t_60), + - * / ^, brackets,
sqrt and implicit multiplication, with hard limits on length, depth, digits and exponents.

verify_step() proposes EVIDENCED / NOT_EVIDENCED / REFER for one scheme step. A matching final value alone
does not evidence a step that names a method (report p.4).
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from enum import Enum

import sympy as sp

MAX_CHARS, MAX_TOKENS, MAX_DEPTH, MAX_DIGITS, MAX_EXP = 300, 120, 40, 15, 12
MAX_LOG10 = 60                  # a power whose result could exceed 10^60 is referred, never evaluated
MAX_TERMS = 2000                # estimated terms after sp.expand; above this the step is referred
MAX_CANCEL_TERMS = 200          # same estimate for the numerator/denominator handed to sp.cancel


class Unsupported(ValueError):
    """Text the checker will not interpret; the step goes to an examiner."""


class InvalidMaths(ValueError):
    """Mathematically invalid operation such as division by zero."""


# id captures whole words so "eval" or "xy" is seen as one word and refused (sent to an examiner)
_TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<sqrt>sqrt(?![A-Za-z])|√)|(?P<id>[A-Za-z]+(?:_?\d+)?)|(?P<op>\*\*|[-+*/^()=×÷·−]))")


def tokenize(text: str) -> list[tuple[str, str]]:
    if len(text) > MAX_CHARS:
        raise Unsupported("line too long")
    text = text.replace("−", "-").replace("×", "*").replace("·", "*").replace("÷", "/").replace("**", "^")
    # "10/2 x (108 + 126)": a spaced lowercase x between operands is multiplication
    text = re.sub(r"(?<=[\d)])\s+x\s+(?=[\d(])", " * ", text)
    out, pos = [], 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise Unsupported(f"unsupported character {text[pos:].strip()[:1]!r}")
        kind = m.lastgroup
        val = m.group(kind)
        if kind == "id" and len(val) > 1 and not re.fullmatch(r"[A-Za-z]_?\d+", val):
            raise Unsupported("multi-letter names are not accepted")
        out.append((kind, val))
        pos = m.end()
        if len(out) > MAX_TOKENS:
            raise Unsupported("too many tokens")
    return out


@dataclass
class Parsed:
    value: sp.Expr
    literals: Counter            # numeric literals used, e.g. {8:1, 59:1, 2:1}
    bare: bool                   # a single number or a single symbol


class _Parser:
    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.t, self.i, self.depth, self.lits, self.npow = tokens, 0, 0, Counter(), 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self, val=None):
        tok = self.peek()
        if tok[0] is None or (val is not None and tok[1] != val):
            raise Unsupported(f"expected {val or 'more input'}")
        self.i += 1
        return tok

    def _enter(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise Unsupported("expression nested too deeply")

    def expr(self):
        self._enter()
        v = self.term()
        while self.peek()[1] in ("+", "-"):
            op = self.take()[1]
            r = self.term()
            v = v + r if op == "+" else v - r
        self.depth -= 1
        return v

    def _starts_atom(self):
        k, v = self.peek()
        return k in ("num", "id", "sqrt") or v == "("

    def term(self):
        v = self.factor()
        while True:
            k, op = self.peek()
            if op in ("*", "/"):
                self.take()
                r = self.factor()
            elif self._starts_atom():           # implicit multiplication: 59(2), 2x (but never "3 5")
                if self.t[self.i - 1][0] == "num" and self.peek()[0] == "num":
                    raise Unsupported("two numbers side by side are ambiguous")
                op, r = "*", self.factor()
            else:
                return v
            if op == "/":
                if r == 0:
                    raise InvalidMaths("division by zero")
                v = v / r
            else:
                v = v * r

    def factor(self):
        if self.peek()[1] in ("+", "-"):
            sign = self.take()[1]
            v = self.factor()
            return -v if sign == "-" else v
        return self.power()

    def power(self):
        n0 = self.npow
        base = self.atom()
        if self.peek()[1] == "^":
            self.take()
            if self.npow != n0:
                raise Unsupported("a power of a power is not checked")
            e = self.factor()
            if not (e.is_Integer and abs(int(e)) <= MAX_EXP):
                raise Unsupported("only small integer exponents are checked")
            if base == 0 and e < 0:
                raise InvalidMaths("division by zero")
            if base.is_number and base != 0:
                if base.is_Rational:
                    size = max(abs(base.p).bit_length(), base.q.bit_length()) * 0.30103
                else:
                    size = abs(math.log10(abs(float(sp.N(base)))))
                if size * abs(int(e)) > MAX_LOG10:
                    raise Unsupported("power too large to check")
            self.npow += 1
            return base ** e
        return base

    def atom(self):
        k, v = self.take()
        if k == "num":
            if len(v.replace(".", "")) > MAX_DIGITS:
                raise Unsupported("number too long")
            n = sp.Rational(v)
            self.lits[n] += 1
            return n
        if k == "id":
            return sp.Symbol(v.replace("_", ""))
        if k == "sqrt":
            self._enter()
            arg = self.atom()
            self.depth -= 1
            if arg.is_number and arg < 0:
                raise InvalidMaths("square root of a negative number")
            return sp.sqrt(arg)
        if v == "(":
            inner = self.expr()
            self.take(")")
            return inner
        raise Unsupported(f"unexpected {v!r}")


def parse(text: str) -> Parsed:
    toks = tokenize(text)
    if not toks:
        raise Unsupported("empty")
    if any(v == "=" for _, v in toks):
        raise Unsupported("use parse_chain for equations")
    p = _Parser(toks)
    v = p.expr()
    if p.i != len(toks):
        raise Unsupported(f"unexpected {toks[p.i][1]!r}")
    return Parsed(sp.nsimplify(v) if v.is_number else v, p.lits, len(toks) == 1)


def parse_chain(line: str) -> list[Parsed]:
    return [parse(part) for part in line.split("=")]


def _terms(e: sp.Expr) -> int:
    """Upper-bound estimate of the number of terms sp.expand(e) would produce (never expands anything)."""
    if e.is_Add:
        return sum(_terms(x) for x in e.args)
    if e.is_Mul:
        n = 1
        for x in e.args:
            n *= _terms(x)
        return n
    if e.is_Pow:
        k = _terms(e.base)
        if e.exp.is_Integer and k > 1:
            n = abs(int(e.exp))
            return math.comb(n + k - 1, k - 1)           # multinomial: terms of a k-term sum raised to n
        return k
    return 1


def _check_size(e: sp.Expr, cap: int = MAX_TERMS) -> None:
    if _terms(e) > cap:
        raise Unsupported("expression too large to check")


EQUAL, DIFFERENT, UNDECIDED = "equal", "different", "undecided"


def _compare(a: sp.Expr, b: sp.Expr) -> str:
    """EQUAL, DIFFERENT, or UNDECIDED when the expressions are too large for the bounded checks."""
    try:
        diff = a - b
        _check_size(diff)
        d = sp.expand(diff)
        if d == 0:
            return EQUAL
        if not d.free_symbols:
            return EQUAL if abs(sp.N(d, 30)) < sp.Float("1e-20") else DIFFERENT
        num, den = sp.fraction(sp.together(d))             # (x^2-1)/(x-1) - (x+1) only vanishes after cancelling
        _check_size(num, MAX_CANCEL_TERMS)
        _check_size(den, MAX_CANCEL_TERMS)
        return EQUAL if sp.cancel(d) == 0 else DIFFERENT
    except Unsupported:
        return UNDECIDED


def equal(a: sp.Expr, b: sp.Expr) -> bool:
    return _compare(a, b) == EQUAL


class Status(str, Enum):
    EVIDENCED = "evidenced"
    NOT_EVIDENCED = "not_evidenced"
    REFER = "refer"


@dataclass(frozen=True)
class StepVerdict:
    status: Status
    reason: str


def _show(x) -> str:
    try:
        t = str(x)
    except ValueError:               # int-to-str digit limit
        return "<very large number>"
    return t if len(t) <= 60 else t[:57] + "..."


def verify_step(line: str, check_result: str, check_method: str = "") -> StepVerdict:
    """Propose whether one written line evidences a scheme step. Proposal only (shadow mode)."""
    if not check_result:
        return StepVerdict(Status.REFER, "step has no automatic check in the signed scheme")
    try:
        parts = parse_chain(line)
    except (Unsupported, InvalidMaths) as e:
        return StepVerdict(Status.REFER, f"cannot interpret: {e}")
    try:
        target = parse(check_result).value
    except (Unsupported, InvalidMaths) as e:
        return StepVerdict(Status.REFER, f"scheme value not checkable: {e}")
    too_big = StepVerdict(Status.REFER, "expression too large to check")
    # a leading lone symbol is a label ("t60 = ..."), not a claim of equality to check
    start = 1 if parts[0].bare and not parts[0].value.is_number and len(parts) > 1 else 0
    for a, b in zip(parts[start:], parts[start + 1:]):
        c = _compare(a.value, b.value)
        if c == UNDECIDED:
            return too_big
        if c == DIFFERENT:
            return StepVerdict(Status.NOT_EVIDENCED, f"invalid transition {_show(a.value)} = {_show(b.value)}")
    vals = parts[start:]
    hits = [_compare(p.value, target) for p in vals]
    if EQUAL not in hits:
        return too_big if UNDECIDED in hits else StepVerdict(Status.NOT_EVIDENCED, f"value {check_result} not reached")
    if check_method:
        try:
            need = parse(check_method)
        except (Unsupported, InvalidMaths) as e:
            return StepVerdict(Status.REFER, f"scheme value not checkable: {e}")
        cands = [p for p in vals if not p.bare and not (need.literals - p.literals)]
        hits = [_compare(p.value, need.value) for p in cands]
        if EQUAL not in hits:
            return too_big if UNDECIDED in hits else StepVerdict(Status.NOT_EVIDENCED, "final value without the authorised method")
    return StepVerdict(Status.EVIDENCED, "chain valid; value and method present")
