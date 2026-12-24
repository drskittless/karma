"""The final answer of a longer question: in the scheme, and at the end of what the student wrote (Answer Sheet
Tester). Pure: works on text already read.

Only plain values are compared: "x = 1, y = 1", "16 cm", "11000/21 or 523.81", "18 and 12". Anything else (a proof, a
graph, roots with a square root, several parts) has no final value here and goes to the teacher. The two are written
the same way: alternatives separated by ";", the values of one alternative by ","."""
from __future__ import annotations

import re
import unicodedata
from fractions import Fraction

Value = tuple[str, Fraction]                # (name or "", value)
_NUM = r"-?\d+(?:\.\d+)?(?:/\d+)?"
_UNIT = r"(?:°|(?:sq|cu)\b\.?\s*(?:cm|m|units?)\b|(?:cm|mm|km|m|kg|g|litres?|l|hours?|h|minutes?|min|days?|years?|ye\w*|units?|km/h)\b(?:\s*\^?[23²³])?|saplings\b|[a-z]{4,}\b)"
_WIDE = str.maketrans("（）：，、。；＝−–—", "():,,.;=---")


def plain(text: str) -> str:
    """One way of writing for the scheme's print, the page reading and the maths reader's LaTeX."""
    t = "".join(unicodedata.normalize("NFKC", c) if "\U0001d400" <= c <= "\U0001d7ff" else c for c in text)      # 𝑥, 𝟏
    t = t.translate(_WIDE)
    t = re.sub(r"\\d?frac\s*\{\s*(\d+)\s*\}\s*\{\s*(\d+)\s*\}", r" \1/\2 ", t)
    t = re.sub(r"\^\s*\{?\s*\\circ\s*\}?", "°", t)
    t = re.sub(r"\\(?:text|mathrm|operatorname|mathbf|mathit)\s*\{([^{}]*)\}", r" \1 ", t)
    t = re.sub(r"\\(?:Rightarrow|therefore|quad|qquad|,|;|:|!|\[|\]|\(|\)|left|right)|\\\\|[$&~]", " ", t)
    t = re.sub(r"(?<=\d)\s*(?:·|\\cdot)\s*(?=\d)", ".", t)
    t = re.sub(r"(?<=\d)\s*\{?\^?\s*[oO0]\}?\s*(?=$|[,;)])", lambda m: "°" if "^" in m.group() else m.group(), t)
    words = t.split()
    if len(words) > 12 and sum(len(w) == 1 for w in words) > 0.7 * len(words):      # "3 5 . 7 6 y e a r s"
        t = re.sub(r"(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])", " ", "".join(words))
    t = re.sub(r"-(?:\s*-)+", "-", t)
    return " ".join(re.sub(r"(^|[=,(]|\band\b|\bare\b|\bis\b)\s*-\s*(?=\d)", r"\1 -", t).split())


def number(text: str) -> Fraction | None:
    try:
        return Fraction(text) if "/" not in text else Fraction(text.split("/")[0]) / Fraction(text.split("/")[1])
    except (ValueError, ZeroDivisionError):
        return None


def assignments(text: str) -> list[Value]:
    """Every "x = 5" whose right side is just that number: not "A = 45° - B"."""
    out = []
    for m in re.finditer(rf"(?<![A-Za-z∠\d])([A-Za-z])\s*=\s*({_NUM})\s*{_UNIT}?\s*(?=$|[,;.)]|and\b|or\b|so\b|[A-Za-z]\s*=)", text):
        value = number(m.group(2))
        if value is not None:
            out.append((m.group(1).lower() if m.group(1) in "XYZ" else m.group(1), value))
    return out


def last_value(text: str) -> Fraction | None:
    """The value a line ends with: "= 8 x 2 = 16 cm", "so the median is 35.76 years"."""
    m = re.search(rf"(?:=|\bis\b|\bare\b|:|≈)\s*({_NUM})\s*{_UNIT}?\s*(?:\(\s*app?\w*\W*\)?)?\W*$", text, re.I)
    if not m:
        m = re.search(rf"(?:^|[^\d.])({_NUM})\s*(?:°|(?:sq|cu)\b\.?\s*(?:cm|m)|cm?|years?|ye\w*)\s*(?:[\^²³23{{}}]\s*)*\W*$", text)
    return number(m.group(1)) if m else None


def parse(expected: str) -> list[list[Value]]:
    """The expected answer as alternatives, each a list of (name, value). Empty when it is not made of plain values."""
    out = []
    for part in plain(expected).split(";"):
        values = []
        for piece in filter(str.strip, re.split(r",|\band\b", part)):
            m = re.fullmatch(rf"\s*(?:([A-Za-z])\s*=\s*)?({_NUM})\s*{_UNIT}?\s*", piece)
            value = number(m.group(2)) if m else None
            if value is None:
                return []
            values.append((m.group(1) or "", value))
        if values:
            out.append(values)
    return out


def scheme_final(steps: list[dict]) -> str:
    """The final answer one choice of the scheme prints, or "" when no plain value is certain."""
    if not steps or len(re.findall(r"\((?:i{1,3}|iv)\)", " ".join(s["description"] for s in steps))) >= 2:
        return ""                           # several parts, each with its own answer
    text = plain(steps[-1]["description"])
    if re.search(r"√|\bprove|irrational|graph|hence\s+proved|≠", text, re.I):
        return ""
    text = re.sub(r"\s*\bor\s*\(\s*-?\d+\s*,\s*-?\d+\s*\)\W*$", "", text)      # "x = 6, y = 0 or (6, 0)"
    if re.search(r"[∠A-Z]\s*\+\s*∠", text):
        return ""                           # "∠AOB + ∠COD = 180°" is something to prove
    one = rf"[A-Za-z]\s*=\s*{_NUM}\s*°?"
    pair = re.search(rf"(?<![A-Za-z∠\d])({one}(?:\s*(?:,|and)?\s*{one})+)[\s,.]*$", text)
    if pair:
        named = dict(assignments(pair.group(1)))
        return ", ".join(f"{n} = {show(v)}" for n, v in named.items()) if len(named) > 1 else ""
    m = re.search(rf"\bare\s*({_NUM})\s*(?:,|and)\s*({_NUM})\W*$", text)
    if m:
        return f"{m.group(1)}, {m.group(2)}"
    size = r"(?:°|(?:sq|cu)\b\.?\s*(?:cm|m)\b|(?:cm|mm|m|km|kg|g|years?)(?:\s*[23])?\b)"
    if len(set(re.findall(rf"=\s*({_NUM})\s*{size}(?=\s*(?:[A-Z][a-z]|$))", text))) > 1:
        return ""                           # two results, such as two distances
    m = re.search(rf"({_NUM})\s*{size}?\s*or\s*({_NUM})\s*{size}", text)
    if m and close(number(m.group(2)), number(m.group(1))):
        return f"{m.group(1)}; {m.group(2)}"
    m = re.search(rf"\bor\s*(-?\d+\.\d+)\s*(?:{size}|=|$)", text) or re.search(rf"is\s*(-?\d+\.\d+)\s*{size}\W*$", text)
    if m:                                   # the exact value beside it is a fraction, printed on two lines
        return m.group(1)
    m = (re.search(rf"=\s*({_NUM})\s*{size}(?:\s*\d{{1,2}}){{0,3}}\W*$", text) or re.search(r"=\s*(-?\d+\.\d+)\W*$", text)
         or re.search(r"\bnumber is\s*(\d+)\W*$", text))
    if m:
        return m.group(1)
    m = re.search(rf"(?:^|[\s,])([A-Za-z])\s*=\s*({_NUM})\s*°?\W*$", text)
    return f"{m.group(1)} = {m.group(2)}" if m else ""


def show(v: Fraction) -> str:
    return str(v.numerator) if v.denominator == 1 else f"{float(v):g}" if Fraction(f"{float(v):g}") == v else str(v)


def close(a: Fraction | None, b: Fraction | None) -> bool:
    """The same value; a rounded decimal counts when it has at least two decimal places in common."""
    if a is None or b is None:
        return False
    return a == b or (abs(a - b) <= Fraction(1, 100) and abs(a) >= 1 and 1 not in (a.denominator, b.denominator))


def compare(expected: list[list[Value]], rows: list[list[str]]) -> tuple[bool | None, str, list[int]]:
    """(does it match, the final answer as read, the rows it stands in). `rows`: the student's lines from top to bottom,
    each with one or two readings of the same line. None: no final answer was found, or its readings disagree."""
    texts = [[plain(t) for t in row] for row in rows]
    first = (None, "", [])
    for values in expected:
        names = [n for n, _ in values]
        found = _named(values, texts) if all(names) and len(names) > 1 else _single(values[0][1], texts) if len(values) == 1 else _several(values, texts)
        if found[0]:
            return found
        if first[0] is None:
            first = found if found[0] is not None or found[1] else first
    return first


def _named(values: list[Value], texts: list[list[str]]) -> tuple[bool | None, str, list[int]]:
    said, where, right = [], [], True
    for name, want in values:
        i = next((i for i in range(len(texts) - 1, -1, -1) if any(n == name for t in texts[i] for n, _ in assignments(t))), None)
        if i is None:
            return None, "", []
        got = [v for t in texts[i] for n, v in assignments(t) if n == name]
        if len(set(got)) > 1 and any(close(v, want) for v in got):
            return None, f"{name} = " + " or ".join(show(v) for v in dict.fromkeys(got)), [i]      # the two readings disagree
        said.append(f"{name} = {show(got[-1])}")
        where.append(i)
        right &= close(got[-1], want)
    return right, ", ".join(said), sorted(set(where))


def _single(want: Fraction, texts: list[list[str]]) -> tuple[bool | None, str, list[int]]:
    rare = len(re.sub(r"\D", "", show(want)).strip("0")) >= 4       # 35.76 is not on the page by chance; 10 may be
    filled = [i for i, row in enumerate(texts) if any(re.search(r"\w{2}", t) for t in row)]
    for i in reversed(filled[-6:] if rare else []):
        if any(close(number(n), want) for t in texts[i] for n in re.findall(r"(?<![\d.])\d+(?:\.\d+)?(?![\d.])", t)):
            return True, show(want), [i]
    for i in range(len(texts) - 1, -1, -1):
        got = [v for t in texts[i] if (v := last_value(t)) is not None]
        if got:
            if any(close(v, want) for v in got) and not all(close(v, want) for v in got):
                return None, " or ".join(show(v) for v in dict.fromkeys(got)), [i]
            return close(got[0], want), show(got[0]), [i]
    return None, "", []


def _several(values: list[Value], texts: list[list[str]]) -> tuple[bool | None, str, list[int]]:
    """Values without names, such as "18 and 12": all of them in the closing line, in any order."""
    for i in range(len(texts) - 1, -1, -1):
        for t in texts[i]:
            m = re.search(rf"(?:are|is|=|:)\s*({_NUM})\s*(?:,|and|&)\s*({_NUM})\W*$", t)
            if m:
                got = sorted(filter(None, map(number, m.groups())))
                return len(got) == 2 and got == sorted(v for _, v in values), f"{m.group(1)}, {m.group(2)}", [i]
    return None, "", []
