"""Reads an official marking scheme from where things are printed on the page, not from its text order. Pure.

CBSE schemes differ in wording and some print the question numbers only inside pictures, but they share one layout: an
answer starts at the left edge ("Answer", "Sol.", "Solution"), alternatives are split by a line that says OR, and the
marks stand in a column at the right edge. The marks each question is worth (from the paper or the section headings)
check the result: marking points are kept only when their printed marks add up to it.
Input: pieces of text as (page, x0, y0, x1, y1, text) in page fractions, from a PDF or from reading a scan."""
from __future__ import annotations

import re
from fractions import Fraction

MARKS_X = 0.84                              # the marks column starts here
ROW = 0.008                                 # pieces whose middles are this close stand on one line
_START = re.compile(r"^(?:Answers?|Ans|Solutions?|Sol)\b\s*[:.\-]*\s*", re.I)
_NUMBER = re.compile(r"^(?:Q\.?)?(\d{1,2})(?:\(?([a-d])\)?)?[.):]*$", re.I)
_SECTION = re.compile(r"^SECTION\s*[-–—:]?\s*[A-F]$", re.I)
_EACH = re.compile(r"(?:of|carr(?:y|ies|ying))\s+(\d)\s+marks?", re.I)
_CHOICE = re.compile(r"^\(?\s*([A-D])\s*\)", re.I)
_FINAL = re.compile(r"(?:^|\s)=\s*(-?\d+(?:\.\d+)?(?:\s*(?:cm|m))?)\s*\.?$")
_FOOTER = re.compile(r"P\.?\s*T\.?\s*O|\bMS_|P\s*a\s*g\s*e|^\s*\d+/\d+/\d+|^\s*\d{1,2}\s*$", re.I)
_MARK = re.compile(r"\d+\s*½|\d+\.\d+|\d+|½")


def rows_of(pieces: list[tuple]) -> list[dict]:
    """Printed lines from top to bottom: page, y, x, body (left of the marks column), mark (its text) and head (the
    text at the far left with its spaces removed: numbers often come out as "2 3 ( a ).")."""
    rows: list[dict] = []
    for page, x0, y0, x1, y1, text in sorted(pieces, key=lambda p: (p[0], (p[2] + p[4]) / 2)):
        y = (y0 + y1) / 2
        if not rows or rows[-1]["page"] != page or y - rows[-1]["y"] > ROW:
            rows.append({"page": page, "y": y, "parts": []})
        rows[-1]["parts"].append((x0, text))
    out = []
    for r in rows:
        parts = sorted(r["parts"])
        left = [(x, t) for x, t in parts if x < MARKS_X]
        body, mark = " ".join(t for _, t in left), " ".join(t for x, t in parts if x >= MARKS_X)
        if (r["y"] > 0.92 or r["y"] < 0.04) and _FOOTER.search(f"{body} {mark}"):
            continue
        out.append({"page": r["page"], "y": r["y"], "x": left[0][0] if left else 1.0, "body": " ".join(body.split()),
                    "mark": mark, "head": re.sub(r"\s", "", "".join(t for x, t in left if x < 0.14))})
    return out


def mark_value(text: str) -> Fraction:
    """The marks printed on one line of the marks column: "1 + 1", "1½", "Correct figure ½"."""
    total = Fraction(0)
    for m in _MARK.findall(text):
        whole = m.replace("½", "").strip()
        total += (Fraction(whole) if whole else 0) + (Fraction(1, 2) if "½" in m else 0)
    return total


def blocks_of(rows: list[dict]) -> tuple[list[dict], bool]:
    """Every printed answer, in order: its number when one is printed, the letter of its choice, whether it follows OR,
    the marks its section gives, and its lines. The flag says whether the numbers are printed as text."""
    blocks: list[dict] = []
    number, letter, after_or, each = None, "", False, None
    printed = 0
    for r in rows:
        body, head = r["body"], r["head"]
        if _SECTION.match(body):
            each = None
            continue
        m = _EACH.search(body)
        if m and not r["mark"] and re.search(r"section|questions?", body, re.I):
            each = Fraction(m.group(1))
            continue
        if body.upper() == "OR":
            after_or = True
            continue
        n = _NUMBER.match(head) if r["x"] < 0.12 and not _START.match(body) else None
        if n and len(body.replace(" ", "")) == len(head):
            number, letter = int(n.group(1)), (n.group(2) or "").lower()
            printed += 1
            continue
        start = _START.match(body) if r["x"] < 0.12 else None
        if start or (after_or and blocks):
            above = []
            if start and blocks and blocks[-1]["rows"]:     # the top of a stacked fraction stands above "Answer"
                near = blocks[-1]["rows"][-1]
                if near["page"] == r["page"] and r["y"] - near["y"] < 0.013:
                    above = [blocks[-1]["rows"].pop()]
            blocks.append({"number": number, "letter": letter, "or": after_or, "each": each, "rows": []})
            number, letter, after_or = None, "", False
            body = body[start.end():] if start else body
        if blocks and (body or r["mark"]):
            blocks[-1]["rows"].append({**r, "body": body})
            if start:
                blocks[-1]["rows"] += above
    return blocks, printed >= 5


def _questions(blocks: list[dict], printed: bool) -> dict[int, list[dict]]:
    """Blocks grouped into questions. Without printed numbers every block that does not follow OR is the next one."""
    out: dict[int, list[dict]] = {}
    last = 0
    for b in blocks:
        n = b["number"]
        if n is not None and not last <= n <= last + 3:
            n = None                                        # a stray figure at the left edge
        if n is None:
            n = last if last and (b["or"] or printed) else last + 1
        elif n == last and not b["or"] and b["letter"] in ("", "a"):
            out[n][-1]["rows"].extend(b["rows"])            # the same answer goes on
            continue
        out.setdefault(n, []).append(b)
        last = n
    return out


def _steps(rows: list[dict], marks: Fraction | None) -> tuple[list[dict], Fraction]:
    """Marking points: the lines up to and including each printed mark. One point when the marks do not add up."""
    points, text, total = [], [], Fraction(0)
    for r in rows:
        if r["body"]:
            text.append(r["body"])
        value = mark_value(r["mark"])
        if value:
            points.append({"description": " ".join(text), "marks": value})
            total += value
            text = []
    if text and points:
        points[-1]["description"] += " " + " ".join(text)
    whole = " ".join(r["body"] for r in rows if r["body"])
    if marks and total != marks:
        return [{"description": whole, "marks": marks}], total
    return points or ([{"description": whole, "marks": marks}] if marks else []), total


def _expected(rows: list[dict], points: list[dict]) -> str:
    """The option letter, or a plain final value printed on a line of its own. Blank whenever it is not certain: a
    wrong expected answer is worse than none."""
    written = [r for r in rows if r["body"]]
    if len(points) == 1 and points[0]["marks"] == 1:        # a stacked fraction may stand above the letter
        letters = {m.group(1).upper() for r in written if (m := _CHOICE.match(r["body"]))}
        return letters.pop() if len(letters) == 1 else ""
    if len(written) < 2:
        return ""
    end, before = written[-1], written[-2]
    alone = end["page"] != before["page"] or end["y"] - before["y"] > 0.0135        # not part of a stacked fraction
    value = _FINAL.search(end["body"])
    several = re.search(r"=\s*=|\b(?:and|or)\b|[,;]", end["body"]) or any(re.match(r"\(?i{1,3}\s*\)", r["body"]) for r in written)
    return value.group(1) if value and alone and not several else ""


def _usual_marks(groups: dict[int, list[dict]]) -> dict[str, Fraction]:
    """The usual CBSE Class 10 Maths pattern, when neither paper nor scheme states the marks as text: 38 questions,
    20 x 1, 5 x 2, 6 x 3, 4 x 5, 3 x 4. Used only if the printed marks of the short answers bear it out."""
    if sorted(groups) != list(range(1, 39)):
        return {}
    ones = sum(_steps(groups[n][0]["rows"], None)[1] == 1 for n in range(1, 21))
    each = [1] * 20 + [2] * 5 + [3] * 6 + [5] * 4 + [4] * 3
    return {f"Q{n}": Fraction(m) for n, m in enumerate(each, 1)} if ones >= 15 else {}


def layout_draft(pieces: list[tuple], marks: dict[str, Fraction]) -> list[dict]:
    """[{id, marks, checked, options: [{steps: [{description, marks, check_result}]}]}]. `marks`: from the paper, or {}.
    `checked` is true when the printed marks of every alternative add up to what the question is worth."""
    blocks, printed = blocks_of(rows_of(pieces))
    groups, out = _questions(blocks, printed), []
    if not marks and not all(g[0]["each"] for g in groups.values()):
        marks = _usual_marks(groups)
    for n, options in groups.items():
        worth = marks.get(f"Q{n}") or options[0]["each"]
        built, agree = [], True
        for b in options:
            points, total = _steps(b["rows"], worth)
            agree = agree and bool(worth) and total == worth
            answer = _expected(b["rows"], points) if len(options) == 1 and points else ""
            built.append({"steps": [{**p, "check_result": answer if p is points[-1] else ""} for p in points]})
        worth = worth or sum((p["marks"] for p in built[0]["steps"]), Fraction(0))
        out.append({"id": f"Q{n}", "marks": worth, "checked": agree, "options": built})
    return out
