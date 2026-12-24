"""Follows the labels a student writes in an English booklet (Answer Sheet Tester). Pure: works on text lines already read.

An English answer is named by a path: question 6, choice (B), part (ii). The student writes it as "Ans 6-(B)", "6.(B)(i)"
or only "(ii)", so a label is read together with the ones before it. What is written wins. A part that was misread or a
number that was left out is filled in from the order only when it fits, and then it is marked for checking. Lines such as
"SECTION C" or "LITERATURE TEXT BOOK" are headings: they never become an answer."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

ROMAN = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"]
TOP = 0.125                                 # above this stands the booklet's own print
MARGIN = 0.2                                # labels without "Ans" stand at the left edge
_WIDE = str.maketrans({"（": "(", "）": ")", "：": ":", "，": ",", "。": ".", "ì": "i", "í": "i", "ī": "i", "ū": "ii", "ü": "ii",
                       "|": "i", "!": "i", "l": "i", "I": "i", "\\": "i", "V": "v", "X": "x", "①": "1", "⑦": "7"})
_PREFIX = re.compile(r"^\W*(?:[A-Za-z]?\s?[nu]\s?s|As|Q)\s*[.:\-]*\s*(?=[\d(])", re.I)
_NUMBER = re.compile(r"^\W*(\d{1,2})(?!\d)\s*(?:[.)\-:,]+|f?(?=\()|$)[\s.)\-:,]*", re.I)
_CHOICE = re.compile(r"^\(?\s*([A-Ea-e8])\s*[).]\s*")
_BARE_CHOICE = re.compile(r"^\W*(?:([A-Ea-e])\s*\)|([a-e])\s*\.)\s*")
_LOOSE_PART = re.compile(r"^\W*(ii|iii|iv|vi|vii|viii|ix|xi|xii)\s+(?=\S)")
_PART = re.compile(r"^\W*([ivx1rj]{1,5})\s*[).]+\s*")
_PART_CUT = re.compile(r"^\W*\(\s*([ivx1rj]{1,5})\s*$")
_BLANK = re.compile(r"^\W*\(\s*\W{0,2}\s*\)\s*|^\(\W*$")
_HEADINGS = ["english", "language and literature", "english language and literature", "literature text book", "literature",
             "reading", "reading skills", "writing skills", "creative writing skills", "grammar", "writing"]
_SECTION = re.compile(r"^\W*se\w{2,4}on\W*[A-E]?\W*$", re.I)

Path = tuple[int, str, str]                 # (6, "b", "ii"); "" where a level is not used or not known


def path_of(qid: str) -> Path | None:
    m = re.fullmatch(r"Q(\d+)(?:\(([a-e])\))?(?:\(([ivx]+)\))?", qid)
    return (int(m[1]), m[2] or "", m[3] or "") if m else None


def name(path: Path) -> str:
    return f"Q{path[0]}" + "".join(f"({p})" for p in path[1:] if p)


def heading(text: str) -> bool:
    if _SECTION.match(text):
        return True
    plain = re.sub(r"[^a-z ]", "", text.lower()).strip()
    return len(plain) >= 6 and any(abs(len(h) - len(plain)) <= 3 and SequenceMatcher(None, plain, h, autojunk=False).ratio()
                                   >= (0.72 if len(h) > 12 else 0.85) for h in _HEADINGS)


def read_label(text: str, x: float) -> dict | None:
    """{number, choice, part, named, rest} of the label a line starts with; None when it starts with no label. `part` is
    "?" for brackets whose content was lost."""
    wide = text.translate(str.maketrans({"（": "(", "）": ")", "：": ":", "，": ",", "。": "."}))
    t = "".join(c if c in "()" else str(c).translate(_WIDE) if not c.isalpha() or c in "ìíīūüIlVX" else c for c in wide)
    t = re.sub(r"^[^\x00-\x7f]+", "", t.strip())             # a stroke read as a Chinese sign
    prefix = _PREFIX.match(t)
    if not prefix and x > MARGIN:
        return None
    if prefix:
        t = t[prefix.end():]
    out = {"number": None, "choice": "", "part": "", "named": bool(prefix), "rest": "", "low": False, "weak": False}
    if not prefix:
        t = re.sub(r"^\W*[i1]\s*\.\s*(?=i\b)", "1.", t)       # "1. i." with both strokes read alike
    m = _NUMBER.match(t)
    if m and int(m[1]) and not re.match(r"^\W*\(?\s*1\s*\)\s*(?:\w{2}|$|[A-D]\s?[A-Za-z]{2}|A\)\s*\w)", t):
        out["weak"] = not prefix and not re.search(r"[^\d\s]", m[0])             # a digit alone, without "." or ")"
        out["number"], t = int(m[1]), t[m.end():]
    elif m and prefix is None and re.match(r"^\(?1\)", t) and re.match(r"^\(?1\)\s*[A-Da-d]\s*\)", t):
        out["number"], t = 1, t[m.end():]
    m = _CHOICE.match(t) if out["number"] else _BARE_CHOICE.match(t)
    if m:
        out["choice"], t = next(g for g in m.groups() if g).lower().replace("8", "b"), t[m.end():]
        out["low"] = m[0].strip(" (.)").islower()
    m = _PART.match(t) or _PART_CUT.match(t) or _LOOSE_PART.match(t) or (
        (out["number"] or out["choice"]) and re.match(r"^([ivx]{1,5})\s+", t))
    if m:
        out["part"], t = m[1].replace("1", "i").replace("j", "i"), t[m.end():]
    elif not out["number"] and not out["choice"] and (m := _BLANK.match(t)):
        out["part"], t = "?", t[m.end():]
    if not (out["number"] or out["choice"] or out["part"]):
        return None
    out["rest"] = text[len(text) - len(t):].strip() if len(t) <= len(text) else t.strip()
    return out


def part_scores(read: str) -> dict[str, float]:
    """Which part a reading may mean. A lost or added stroke is common, another letter is not."""
    out = {}
    for part in ROMAN:
        if read == part:
            out[part] = 1.0
        elif read == "?":
            out[part] = 0.3
        else:
            same = SequenceMatcher(None, read.replace("r", "v"), part, autojunk=False).get_matching_blocks()
            kept = sum(b.size for b in same)
            wrong = len(read) - kept
            score = 0.7 - 0.12 * (len(part) - kept) - 0.35 * wrong
            if kept and score > 0.2:
                out[part] = score
    return out


class _Paper:
    """The questions a label may name: the scheme's, or any simple numbering while there is no scheme."""

    def __init__(self, known: set[Path]) -> None:
        self.free = not known
        self.known = known
        paths = known or {(n, c, p) for n in range(1, 16) for c in ("", "a", "b") for p in ["", *ROMAN]}
        self.paths = sorted(paths | {(n, c, "") for n, c, _ in paths} | {(n, "", "") for n, _, _ in paths}, key=self.order)
        self.numbers = {n for n, _, _ in self.paths}
        self.choices = {n: {c for m, c, _ in paths if m == n and c} for n in self.numbers}
        self.parts = {n: {p for m, _, p in paths if m == n and p} for n in self.numbers}

    @staticmethod
    def order(path: Path) -> tuple:
        return path[0], path[1], ROMAN.index(path[2]) if path[2] else -1

    def offers(self, label: dict) -> dict[Path, tuple[float, bool]]:
        """path -> (score, is it exactly what is written). The number may be missing; `step` then decides."""
        read, choice, part = label["number"], label["choice"], label["part"]
        numbers = {n: (1.2 if label["named"] else 1.0 if part or choice else 0.35, True) for n in self.numbers if n == read}
        if read and not numbers:
            digit = str(read)
            numbers = {n: (0.4, False) for n in self.numbers if len(digit) == 2 and str(n) in digit}
        if read == 1 and 11 in self.numbers and not label["named"]:
            numbers[11] = (0.9, False)                          # "11)" with one stroke lost
        if read is None:
            numbers = {n: (0.0, True) for n in self.numbers}
        parts = part_scores(part) if part else {"": 1.0}
        if read is None and choice and not part:
            numbers = {n: s for n, s in numbers.items() if choice in self.choices[n]}      # "(C)" alone is an option
        out = {}
        for n, c, p in self.paths:
            if n not in numbers:
                continue
            score, exact = numbers[n]
            wants, has = self.choices[n], self.parts[n]
            here, there = choice, dict(parts)
            if not self.free and choice and not wants and not part and len(has) in (2, 3) and "abc".find(choice) >= 0:
                here, there = "", {ROMAN["abc".index(choice)]: 0.6}            # "10 (a)" for the scheme's "10 (i)"
                exact = False
            elif not self.free and part in ("i", "ii") and read and wants and not has:
                here, there = "ab"[:1] if part == "i" else "b", {"": 0.6}          # "10 (i)" for the scheme's "10 (a)"
                exact = False
            elif not self.free and choice and not wants:
                here = ""                                       # "3 (B)": an option letter, not a choice
            if p not in there:
                continue
            if here and c != here or not here and c and part == "" and read:
                continue
            if read is None and not part:                       # "(b)" alone: perhaps an option letter
                score = 0.7 if choice in ("a", "b") and label["low"] else 0.5
            else:
                score += (there[p] if p or not read else 0) + (0.4 if here and c else 0)
            if read and not part and not choice and (has or wants):
                score = score if label["named"] else 0.2 if label["rest"] or label["weak"] else 0.5
            exact = exact and not label["weak"]
            out[n, c, p] = (score, exact and (not p or parts.get(p) == 1.0) and (here == choice or not wants))
        if read and read <= len(ROMAN) and not (part or choice or label["named"] or label["weak"]):
            for path in self.paths:                             # "3)" may be the student's way to write part (iii)
                if path[2] == ROMAN[read - 1] and path not in out:
                    out[path] = (0.4, False)
        return out

    def step(self, last: Path | None, new: Path, label: dict, near: bool) -> float | None:
        """What it costs to go from one label to the next; None when it cannot be."""
        if digit_part(label, new):
            label = label | {"number": None}
            if last is None:
                return -0.6 if new[0] == min(self.numbers) else None
        if last is None:
            return 0.0 if label["number"] else -0.6 if new[2] in ("", "i") and new[0] == min(self.numbers) else None
        (n, c, p), (m, d, r) = last, new
        if label["number"] is None and m != n:
            first = r == "i" or not r and label["choice"] and d == label["choice"]
            done = p and ROMAN.index(p) >= 1 or not self.parts[n]
            return -0.75 if m == n + 1 and first and done else None
        if m != n:
            skipped = ROMAN.index(r) if r else 0
            either = label["number"] == 1 and not label["named"] and 11 in self.numbers and n < 11      # perhaps "11)"
            back = -1.5 if label["weak"] or either else -0.7
            return (-0.1 if m == n + 1 else -0.3 if m > n else back) - min(0.4, 0.1 * skipped)
        if new == last:
            return 0.0 if near else -0.6
        if c and d and d != c and not self.parts[n]:            # "answer any four", lettered (a) to (e)
            return -0.15 * (ord(d) - ord(c) - 1) if d > c else -1.2
        if c and d != c:
            return -1.2 if d else None
        if not p:
            return -min(0.4, 0.1 * ROMAN.index(r)) - (0.05 if d and not c and not label["choice"] else 0) if r else 0.0
        if not r:
            return -1.5
        ahead = ROMAN.index(r) - ROMAN.index(p)
        return -min(0.5, 0.15 * (ahead - 1)) if ahead > 0 else -1.5 if label["number"] else -2.5


def digit_part(label: dict, path: Path) -> bool:
    """Is "3)" taken as part (iii) here, and not as question 3?"""
    return bool(label["number"] and path[2] and not label["part"] and not label["choice"])


def in_order(lines: list[dict]) -> list[dict]:
    """Lines from top to bottom, and from left to right where they stand at the same height."""
    rows: list[list[dict]] = []
    for ln in sorted(lines, key=lambda ln: ln["box"][1] + ln["box"][3] / 2):
        if rows and ln["box"][1] + ln["box"][3] / 2 - (rows[-1][0]["box"][1] + rows[-1][0]["box"][3] / 2) < 0.014:
            rows[-1].append(ln)
        else:
            rows.append([ln])
    return [ln for row in rows for ln in sorted(row, key=lambda ln: ln["box"][0])]


def anchors_of(pages: list[list[dict]], known: set[Path]) -> list[dict]:
    """Where each answer starts, in order: {at: (page index, y), path or None, sure, label, line, note}."""
    paper = _Paper(known)
    events = []
    for p, lines in enumerate(pages):
        for ln in in_order(lines):
            y = ln["box"][1] + ln["box"][3] / 2
            label = read_label(ln["text"], ln["box"][0]) if y > TOP else None
            if label:
                events.append({"at": (p, y), "label": label, "line": ln})
    best: dict[Path | None, tuple[float, tuple]] = {None: (0.0, ())}
    for i, e in enumerate(events):
        offers = paper.offers(e["label"])
        skip = 0.6 if e["label"]["named"] else 0.0
        new = {last: (score - skip, (*picks, None)) for last, (score, picks) in best.items()}
        near = i > 0 and (e["label"]["named"] or events[i - 1]["label"]["named"]) and events[i - 1]["at"][0] == e["at"][0] and e["at"][1] - events[i - 1]["at"][1] < 0.14
        for path, (score, exact) in offers.items():
            for last, (total, picks) in best.items():
                step = paper.step(last, path, e["label"], near)
                if step is not None and total + score + step > new.get(path, (float("-inf"),))[0]:
                    new[path] = total + score + step, (*picks, (path, exact))
        best = new
    picked = max(best.values(), key=lambda b: b[0])[1]
    out, last, number_sure, choice_sure = [], None, False, False
    for e, pick in zip(events, picked):
        label, note = e["label"], ""
        if pick is None:
            if label["named"] and label["number"] and label["number"] not in paper.numbers:
                note = f"the student wrote {label['number']}, which is not in the scheme"
                out.append(e | {"path": None, "sure": False, "note": note})
                last = None
            continue
        path, exact = pick
        if digit_part(label, path):
            number_sure = number_sure and last is not None and last[0] == path[0]
        elif label["number"]:
            either = label["number"] == 1 and not label["named"] and 11 in paper.numbers and last is not None and last[0] < 11
            again = number_sure and last is not None and last[0] == path[0]
            number_sure = label["number"] == path[0] and (again or not label["weak"] and not either)
            choice_sure = False if last is None or last[:2] != path[:2] else choice_sure
        elif last is None or path[0] != last[0] or last[1] and path[1] != last[1]:
            number_sure = choice_sure = False
        choice_sure = choice_sure or bool(label["choice"]) and label["choice"] == path[1]
        if not number_sure:
            note = "the question number was not readable and was taken from the order"
        elif paper.choices[path[0]] and not choice_sure:
            note = "it was not readable whether this is choice (A) or (B)"
        elif digit_part(label, path):
            note = f"the student wrote {label['number']}), which was taken as part ({path[2]})"
        elif not exact and label["part"] and not (last == path):
            note = "the part number was not clearly readable and was taken from the order"
        elif last == path and not label["named"] and not p_near(out[-1], e):
            note = "the same label was read twice, so one of them may be another part"
        sure = not note
        if last == path and out and out[-1]["path"] == path and p_near(out[-1], e):        # the label again, "Ans 6-(B)" and "6.(B)" below it
            out[-1]["sure"] = out[-1]["sure"] or sure
            out[-1]["note"] = "" if out[-1]["sure"] else out[-1]["note"]
            out[-1]["again"] = [*out[-1].get("again", []), e["line"]]
            continue
        out.append(e | {"path": path, "sure": sure, "note": note})
        last = path
    return out


def p_near(a: dict, b: dict) -> bool:
    return a["at"][0] == b["at"][0] and b["at"][1] - a["at"][1] < 0.14


def number_boxes(pages: list[tuple[list[dict], list[dict]]], known: set[Path]) -> tuple[list[list[dict]], list[dict]]:
    """`pages`: (answer boxes, text lines) in order. Returns the boxes of each page again, now one per answer: a heading is
    set apart (kind "heading"), a box that holds two answers is cut between them, a label without a box gets one, and each
    box has question, question_from, label and note. The anchors come back too."""
    anchors = anchors_of([lines for _, lines in pages], known)
    paper = _Paper(known)
    labels = {id(ln): a for a in anchors for ln in [a["line"], *a.get("again", [])]}
    out, titles = [], False
    for p, (boxes, lines) in enumerate(pages):
        rows = []
        for ln in sorted((ln for ln in lines if ln["text"].strip()), key=lambda ln: (ln["box"][1] + ln["box"][3] / 2, ln["box"][0])):
            y = ln["box"][1] + ln["box"][3] / 2
            mine = next((a for a in reversed(anchors) if (a["at"][0], a["at"][1] - 0.016) <= (p, y)), None)
            if id(ln) in labels:
                titles, mine = False, labels[id(ln)]
                label = read_label(ln["text"], ln["box"][0])
                role = "text" if re.search(r"\w", label["rest"]) else "label"
            elif _SECTION.match(ln["text"]):
                titles, role = True, "heading"
            else:
                titles = titles and ln["box"][2] < 0.5 and not read_label(ln["text"], ln["box"][0])
                named = _PREFIX.match(ln["text"]) and len(ln["text"]) < 14
                role = "heading" if titles or heading(ln["text"]) else "label" if named else "text"
            rows.append({"line": ln, "y": y, "anchor": mine, "role": role})
        page: list[dict] = []
        for b in boxes:
            x, top, w, h = b["box"]
            inside = [r for r in rows if top <= r["y"] <= top + h and r["line"]["box"][0] < x + w
                      and r["line"]["box"][0] + r["line"]["box"][2] > x]
            texts = [r for r in inside if r["role"] == "text" and re.search(r"\w", r["line"]["text"])]
            if inside and not texts:
                kind = "heading" if any(r["role"] == "heading" for r in inside) else "label"
                page.append(b | {"kind": "heading", "text": " ".join(r["line"]["text"] for r in inside)[:200], "what": kind})
                continue
            groups: list[list] = []
            for r in texts:
                if groups and groups[-1][0] is r["anchor"]:
                    groups[-1][1].append(r)
                else:
                    groups.append([r["anchor"], [r]])
            if len(groups) > 1:                                 # the first lines of a group may only be a loose stroke
                groups = [g for g in groups if len("".join(re.findall(r"\w", " ".join(r["line"]["text"] for r in g[1])))) > 1] or groups[:1]
            if len(groups) > 1 and groups[0][0] is not None and groups[1][0]["at"][0] == p and groups[0][0]["at"] < (p, top - 0.016) \
                    and groups[1][0]["at"][1] - groups[0][1][0]["y"] < 0.035:
                groups[1][1][:0] = groups.pop(0)[1]             # its first line stands a little above its own label
            edges = [top]
            for g in groups:
                own = [r for r in inside if r["anchor"] is g[0] and r["role"] != "heading"]
                edges.append(max(edges[-1], min(r["line"]["box"][1] for r in own) - 0.004))
            first_heading = any(r["role"] == "heading" and r["y"] < (edges[1] if len(edges) > 1 else 0) + 0.01 for r in inside)
            for i, (anchor, _) in enumerate(groups):
                y0 = edges[i + 1] if i or first_heading else top
                y1 = edges[i + 2] if i + 1 < len(groups) else top + h
                if y1 - y0 > 0.008:
                    page.append(_named(b | {"id": b["id"] + (f"-{i + 1}" if i else ""), "box": [x, round(y0, 5), w, round(y1 - y0, 5)]},
                                       anchor, paper))
            if not groups:
                page.append(_named(dict(b), next((a for a in reversed(anchors) if a["at"] <= (p, top + 0.02)), None), paper))
        for n, a in enumerate(a for a in anchors if a["at"][0] == p):       # a written label the box finder passed over
            own = [r["line"]["box"] for r in rows if r["anchor"] is a and r["role"] == "text"]
            if own and not any(b["kind"] == "answer" and any(b["box"][1] <= o[1] + o[3] / 2 <= b["box"][1] + b["box"][3] for o in own) for b in page):
                x0, y0 = min(o[0] for o in own), min(o[1] for o in own)
                x1, y1 = max(o[0] + o[2] for o in own), max(o[1] + o[3] for o in own)
                page.append(_named({"kind": "answer", "id": f"{p + 1}-l{n + 1}", "answer": None, "confidence": 0.0, "from_label": True,
                                    "box": [round(v, 5) for v in (x0, y0, x1 - x0, y1 - y0)], "suggestion": None}, a, paper))
        out.append(sorted(_without_doubles(page), key=lambda b: (b["box"][1], b["box"][0])))
    return out, anchors


def _named(box: dict, anchor: dict | None, paper: _Paper) -> dict:
    """The box with its question. A label that names no question of the scheme leaves it open instead of guessing."""
    path = anchor["path"] if anchor else None
    out = box | {"question": None, "question_from": None, "label": anchor["line"]["text"][:60] if anchor else "",
                 "note": anchor["note"] if anchor else "no question number was found for this text"}
    if path is None:
        return out
    if paper.known and path not in paper.known:
        return out | {"note": anchor["note"] or f"the label reads {name(path)[1:]}, but its part or choice is missing"}
    return out | {"question": name(path), "question_from": "read" if anchor["sure"] else "order"}


def _without_doubles(boxes: list[dict]) -> list[dict]:
    def inside(a, b) -> bool:
        (x, y, w, h), (X, Y, W, H) = a["box"], b["box"]
        common = max(0, min(x + w, X + W) - max(x, X)) * max(0, min(y + h, Y + H) - max(y, Y))
        return common > 0.7 * w * h and (w * h, a["id"]) < (W * H, b["id"])
    return [a for a in boxes if a["kind"] != "answer" or not any(
        b is not a and b["kind"] == "answer" and a["question"] == b["question"] and inside(a, b) for b in boxes)]
