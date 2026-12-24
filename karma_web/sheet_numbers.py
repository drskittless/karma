"""Which question each answer box belongs to (Answer Sheet Tester). Pure: works on text lines already read.

A handwritten margin number is often misread ("36" as "86", "14)" as "(4)"), but a booklet is mostly written in order.
So every line at the left edge offers a few possible numbers with a score, and the best sequence through the booklet
wins. Boxes without a number of their own are later parts of the answer above, or fill an exact gap between two numbers.
Everything here is a suggestion for the user to check."""
from __future__ import annotations

import re

from karma_web import sheet_margin

PAIR = 0.075                                # "Ans 23." stands at most this far under "Q23."
LEFT = 0.25                                 # numbers start in the left quarter of the page
BELOW_TOP = 0.04                            # a number this far under a box's top edge still belongs to the box
_SLIPS = {"8": "3", "9": "47", "5": "32", "4": "97", "0": "6", "1": "7", "7": "1", "6": "0", "2": "7", "3": "8"}
_HEADER = re.compile(r"^\W*se\w*on\W*[A-E]?\W*$", re.I)
_BRACKETS = str.maketrans("（）：，、。", "():,..")


def candidates(text: str) -> dict[int, float]:
    """Question numbers this line may start with, best 1.0. Empty for tables, working and plain text."""
    t = text.translate(_BRACKETS).strip()
    m = re.match(r"\((\d)\)", t)
    if m:                                   # "14)" read as "(4)"; "(1)" alone may also be a part (i)
        return {10 + int(m.group(1)): 0.5}
    t = re.sub(r"^(?:Q(?:uestion|ues)?|Ans)\s*\.?\s*(?:No\.?\s*)?", "", t, flags=re.I)
    m = re.match(r"(\d\d)6\s*\)", t)        # "33(b)" read as "336)"
    if m:
        return {int(m.group(1)): 0.9}
    m = re.match(r"(\d{1,2})(?!\d)\s*(.?)", t)
    if not m or m.group(2) in ("-", "–", "=", "+", "/", "×", "x", "^", "²", "°", "%"):
        return {}
    if re.match(r"[^\W\d]", m.group(2)) and not re.match(r"\d{1,2}\s*(?:[A-D]|[a-d]\s*\))", t):
        return {}                           # "6 cm and 10 cm", "1 sin A": working, not a number ("5A1650" is "5) A 1650")
    digits, sure = m.group(1), 1.0 if m.group(2) in (".", ")", "(", ",", ":", "") else 0.6
    out = {int(digits): sure}
    for i, d in enumerate(digits):
        for other in _SLIPS.get(d, ""):
            out.setdefault(int(digits[:i] + other + digits[i + 1:]), 0.55 * sure)
    if len(digits) == 1:                    # one digit of a two-digit number was lost
        for n in range(1, 6):
            out.setdefault(10 * n + int(digits), 0.4 * sure)
            out.setdefault(10 * int(digits) + n - 1, 0.3 * sure)
            out.setdefault(10 * int(digits) + n + 4, 0.3 * sure)
    return {n: s for n, s in out.items() if n > 0}


def best_sequence(events: list[dict[int, float]]) -> list[int | None]:
    """One number, or None, per event: the highest total score. Going back costs a lot, jumping ahead a little."""
    paths: dict[int, tuple[float, tuple]] = {0: (0.0, ())}          # last number -> (score, choices)
    for offered in events:
        new = {last: (score, (*picks, None)) for last, (score, picks) in paths.items()}
        for n, s in offered.items():
            for last, (score, picks) in paths.items():
                step = -3.0 if n < last else -min(0.35, 0.04 * max(0, n - last - 1))
                if score + s + step > new.get(n, (float("-inf"),))[0]:
                    new[n] = score + s + step, (*picks, n)
        paths = new
    return list(max(paths.values(), key=lambda p: p[0])[1])


def labels(lines: list[dict]) -> list[tuple[float, dict[int, float], bool]]:
    """(y, possible numbers, is it a written label) for each place on one page where an answer may start. "Q23." with
    "Ans 23." just below is one place, and the two readings support each other."""
    found: list[list] = []
    for ln in sorted((ln for ln in lines if ln["box"][0] < LEFT), key=lambda ln: ln["box"][1]):
        y = ln["box"][1] + ln["box"][3] / 2
        number = ln.get("kind") == "number"                     # it stands left of the margin line
        named = sheet_margin.offered(ln) if number else label_numbers(ln["text"])
        offered = named or ({} if number else candidates(ln["text"]))
        if not offered:
            continue
        if found and y - found[-1][3] < PAIR and (named or found[-1][2]) and set(offered) & set(found[-1][1]):
            for n, s in offered.items():
                found[-1][1][n] = found[-1][1].get(n, 0) + s
            found[-1][2], found[-1][3] = found[-1][2] or bool(named), y
        elif found and named and not found[-1][2] and y - found[-1][3] < PAIR:
            found[-1] = [y, offered, True, y]               # a stray digit right above a real label
        else:
            found.append([y, dict(offered), bool(named), y])
    return [(y, offered, named) for y, offered, named, _ in found]


def label_numbers(text: str) -> dict[int, float]:
    """Numbers of a written label: "Q23.", "Ans 23." and the way they are misread ("①23.", "023", "dus23.", "d32.")."""
    t = text.translate(_BRACKETS).strip()
    m = (re.match(r"[QO0①@]\s*\.?\s*(\d{1,2})(?!\d)\s*(?:[.:()\-]|$)", t)
         or re.match(r"(?:[A-Za-z]{0,2}(?:n[sg]?|u[sn]?)t?|d)\s*[.:]?\s*(\d{1,2})(?!\d)\s*(?:[.:()\-]|[a-z]|$)", t, re.I))
    if not m or not int(m.group(1)):
        return {}
    return {n: s * 1.5 for n, s in candidates(m.group(1)).items()}


def anchors_of(pages: list[list[dict]], known: set[int]) -> list[tuple[tuple[int, float], int, float]]:
    """((page index, y), number, score) where each answer starts, in order. In a booklet whose answers carry written
    labels only the labels count: a digit in the working is never a question number."""
    events = [((p, y), {n: s for n, s in offered.items() if not known or n in known}, named)
              for p, lines in enumerate(pages) for y, offered, named in labels(lines)]
    if sum(named for *_, named in events) >= 5:
        events = [e for e in events if e[2]]
    events = [e for e in events if e[1]]
    picked = best_sequence([o for _, o, _ in events])
    return [(at, n, offered[n]) for (at, offered, _), n in zip(events, picked) if n]


def number_boxes(pages: list[tuple[list[dict], list[dict]]], marks: dict[int, str]) -> list[tuple]:
    """`pages`: (answer boxes, text lines) in order. Sets question and question_from ("read" or "order") on each box and
    returns the anchors. `marks` maps the known question numbers to their marks; empty without a paper or scheme.
    A box belongs to the number written inside its upper half or just above it, and otherwise it goes on with the
    question before: what stands above the first number on a page is the end of the previous page's answer."""
    anchors = anchors_of([lines for _, lines in pages], set(marks))
    boxes = sorted((((p, b["box"][1]), b) for p, (answers, _) in enumerate(pages) for b in answers), key=lambda x: x[0])
    boxes = [(at, b) for at, b in boxes if not _HEADER.match(b["reading"] or "-")]
    loose: list[dict] = []                  # boxes with no number of their own since the last anchor
    last = 0

    def settle(until: int | None) -> None:
        if until is not None and len(loose) == until - last - 1 and all(marks.get(n) == "1" for n in range(last + 1, until)):
            for n, b in zip(range(last + 1, until), loose):         # as many boxes as missing one-mark questions
                b["question"], b["question_from"] = f"Q{n}", "order"
        elif last and marks.get(last) != "1":
            for b in loose:                                         # a longer answer goes on in the next boxes
                b["question"], b["question_from"] = f"Q{last}", "order"
        loose.clear()

    for (p, y), b in boxes:
        height = b["box"][3]
        reach = height * (0.5 if height > 0.2 else 0.8)
        if _HEADER.match((b["reading"] or "-").splitlines()[0]):    # "Section C", then the number under it
            reach = max(reach, 2 * BELOW_TOP)
        above = 0.03 if height > 0.1 else 0.012
        if "own" in b:                                              # read left of the margin line
            own = next((a for a in anchors if a[0][0] == p and a[1] == b["own"]), None)
        else:
            own = next((a for a in anchors if (p, y - above) <= a[0] <= (p, y + reach)), None)
        before = own or next((a for a in reversed(anchors) if a[0] <= (p, y)), None)
        if before and before[1] != last:
            settle(before[1])
            last = before[1]
        if own:
            settle(None)
            b["question"], b["question_from"] = f"Q{last}", "read" if own[2] >= 0.6 else "order"
        else:
            loose.append(b)
    settle(None)
    return anchors


def spans(pages: list[list[dict]], anchors: list[tuple]) -> dict[int, list[tuple[int, dict]]]:
    """Question number -> its text lines as (page index, line), from its number to the next one, across pages."""
    out: dict[int, list[tuple[int, dict]]] = {}
    for p, lines in enumerate(pages):
        for ln in sorted(lines, key=lambda ln: (ln["box"][1] + ln["box"][3] / 2, ln["box"][0])):
            at = (p, ln["box"][1] + ln["box"][3] / 2 + 0.004)
            mine = [n for where, n, _ in anchors if where <= at]
            if mine:
                out.setdefault(mine[-1], []).append((p, ln))
    return out
