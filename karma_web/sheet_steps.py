"""Looks for each marking point of a Maths scheme in the student's lines (Answer Sheet Tester). Pure.

A point is checked by what can be compared exactly: its equations ("A + B = 45°", "2x = y", in any arrangement) and the
value it ends with. A point that is found is a suggestion; one that is not found may only be misread, so it goes to the
teacher and is never counted as 0. Points that need judgement (a proof, a graph, a reason in words) are only shown."""
from __future__ import annotations

import re
from fractions import Fraction

from karma_web.sheet_final import close, last_value, plain, show

Line = tuple[tuple[tuple[str, Fraction], ...], Fraction]            # 2x - y = 0 as (((x, 1), (y, -1/2)), 0)
_TERM = re.compile(r"([+-]?)\s*(\d+(?:\.\d+)?(?:/\d+)?)?\s*([A-Z]{2}|[A-Za-z])?(?![A-Za-z\d^²³(])")
_FEW = 5                                    # more words than this beside the equations: a reason, for the teacher


def _side(text: str) -> tuple[dict[str, Fraction], Fraction] | None:
    """The sum on one side of "=" as {letter: number in front} and the plain number; None when it is anything else."""
    text = text.replace("°", " ").strip(" .,;:()[]")
    parts: dict[str, Fraction] = {}
    alone, at = Fraction(0), 0
    while at < len(text):
        m = _TERM.match(text, at)
        if not m or not (m[2] or m[3]) or at and not m[1]:
            return None
        try:
            size = Fraction(m[2]) if m[2] else Fraction(1)
        except (ValueError, ZeroDivisionError):
            return None
        size = -size if m[1] == "-" else size
        if m[3]:
            name = "".join(sorted(m[3]))    # AB and BA are the same side
            parts[name] = parts.get(name, Fraction(0)) + size
        else:
            alone += size
        at = m.end()
        while at < len(text) and text[at] == " ":
            at += 1
    return (parts, alone) if text else None


def _flat(text: str) -> str:
    return re.sub(r"\s*([+=-])\s*", r" \1 ", plain(text))


def equations(text: str) -> list[tuple[Line, str]]:
    """Every plain linear equation in the text, in one standard form, with the words it was written in."""
    out, text = [], _flat(text)
    piece = r"(?:-\s*)?(?:\d+(?:\.\d+)?(?:/\d+)?\s*)?(?:[A-Z]{2}|[A-Za-z])?°?"
    total = rf"{piece}(?:\s[+-]\s{piece})*"
    for m in re.finditer(rf"(?<![\w.∠^²/)=]){total}(?:\s*=\s*{total})+(?!\w|\s*[\d^²³(/×*√+\-])", text):
        before = text[:m.start()].rstrip()
        if re.search(r"(?:[√²³+\-×*/^=(]|\d|(?<![A-Za-z])[A-Za-z])$", before) and not re.search(r"\([a-z]\)$", before):
            continue                        # the end of something longer, such as "2x² + 2√6 x + 3 = 0"
        sides = [s.strip() for s in m[0].split("=")]
        for left, right in zip(sides, sides[1:]):
            a, b = _side(left), _side(right)
            if a is None or b is None:
                continue
            parts = {n: a[0].get(n, Fraction(0)) - b[0].get(n, Fraction(0)) for n in {*a[0], *b[0]}}
            parts = {n: v for n, v in sorted(parts.items()) if v}
            if parts:
                first = next(iter(parts.values()))
                out.append(((tuple((n, v / first) for n, v in parts.items()), (b[1] - a[1]) / first), f"{left} = {right}"))
    return out


def _words(text: str) -> int:
    """Words beside the equations, without the small ones that only connect them."""
    rest = _flat(text)
    for _, shown in equations(text):
        rest = rest.replace(shown, " ")
    small = {"and", "or", "so", "thus", "to", "get", "getting", "solving", "the", "is", "are", "of", "cm", "sq", "years", "we"}
    return len([w for w in re.findall(r"[A-Za-z]{2,}", rest) if w.lower() not in small])


def check(steps: list[dict], rows: list[dict], given: str) -> list[dict]:
    """One row per marking point: {text, marks, state, boxes}. state: "found", "missing" (not seen, may be misread) or
    "teacher" (cannot be compared). `given`: the question's text; what stands there proves nothing."""
    known = {e for e, _ in equations(given)}
    wrote = [(e, row) for row in rows for t in row["texts"] for e, _ in equations(t)]
    ends = [(v, row) for row in rows for t in row["texts"] if (v := last_value(plain(t))) is not None]
    numbers = {Fraction(n) for n in re.findall(r"\d+(?:\.\d+)?", plain(given))}
    out = []
    for step in steps:
        text, where, seen = step["description"], [], []
        wanted = list(dict.fromkeys(e for e, _ in equations(text) if e not in known))
        for eq in wanted:
            row = next((r for e, r in reversed(wrote) if e[0] == eq[0] and close(e[1], eq[1])), None)
            if row is None and len(eq[0]) == 1 and len(eq[0][0][0]) == 2 and eq[1] not in numbers:
                row = next((r for v, r in reversed(ends) if close(v, eq[1])), None)     # "BC = 8" with other letters
            seen.append(row is not None)
            where += [row] if row else []
        value = last_value(plain(text))
        if not wanted and value and value not in numbers and not re.search(r"\((?:ii|iii|iv)\)", text):
            row = next((r for v, r in reversed(ends) if close(v, value)), None)
            seen.append(row is not None)
            where += [row] if row else []
        state = "teacher" if not seen else "found" if all(seen) else "missing"
        proof = bool(wanted) and all(not eq[1] and all(n.isupper() for n, _ in eq[0]) for eq in wanted)     # "AP = AS"
        shown = [t for _, t in equations(text)]
        flat = _flat(text)
        open_end = bool(shown) and re.search(r"[\d=√\[]", flat[flat.rfind(shown[-1]) + len(shown[-1]):])        # its end was not compared
        if state == "found" and (proof or open_end or _words(text) > _FEW):
            state = "teacher"                               # its equations are there, its reason needs a person
        boxes = [{"page_no": r["page_no"], "box": r["box"]} for i, r in enumerate(where) if r not in where[:i]]
        out.append({"text": text[:300], "marks": step["marks"], "state": state, "boxes": boxes})
    return out


def choose(options: list[list[dict]], rows: list[dict], given: str) -> tuple[int, list[dict]] | None:
    """(choice, its points) for the choice the student answered; None when an OR question does not show which one."""
    checked = [check(o, rows, given) for o in options]
    if len(checked) == 1:
        return 0, checked[0]
    hits = [sum(p["state"] == "found" or bool(p["boxes"]) for p in points) for points in checked]
    best = max(range(len(hits)), key=hits.__getitem__)
    return (best, checked[best]) if hits[best] and hits.count(hits[best]) == 1 else None


def total(points: list[dict]) -> str:
    return show(sum((Fraction(p["marks"]) for p in points if p["state"] == "found"), Fraction(0)))
