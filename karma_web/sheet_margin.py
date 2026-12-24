"""The question numbers a student wrote left of the red margin line (Answer Sheet Tester).

A CBSE booklet prints a red line down the left side with "Space for writing Question Number" beside it. What stands left
of that line is a number, never working, so the strip is cut out and read on its own: each number gets a box of its own
(kind "number"), and on such a page nothing right of the line can be taken for a question number. Pages without the line
(graph paper, other booklets) are left as they were."""
from __future__ import annotations

import re

import numpy as np

BANDS = 8                                   # the scan may be slanted, so the line is looked for in eight bands
HEADER = 0.12                               # the printed header of the page, with "Space for writing Question Number"
THIN = 0.06                                 # less than two lines of writing
SCALE = 2.2                                 # the small numbers are read better enlarged
SECTION = re.compile(r"^\W*se[ck]\w{1,4}[o0]n?\W*[A-E]?\W*$", re.I)
_WIDE = str.maketrans("（）：，、。", "():,..")


def line_of(rgb: np.ndarray) -> np.ndarray | None:
    """x of the red margin line in each band below the header, or None when the page has no such line."""
    h, w = rgb.shape[:2]
    part = rgb[int(h * HEADER):, :int(w * 0.32)].astype(np.int16)
    if min(part.shape[:2]) < BANDS:
        return None
    r, g, b = part[..., 0], part[..., 1], part[..., 2]
    red = (r - g > 25) & (r - b > 5) & (r > 110)
    near = np.logical_or.reduce([np.roll(red, k, 1) for k in range(-3, 4)])
    share = np.array([band.mean(0) for band in np.array_split(near, BANDS)])
    good = share.max(1) > 0.5               # a pen stroke is never red over half the height of a band
    if good.sum() < 3:
        return None
    x = share.argmax(1)
    middle = int(np.median(x[good]))
    return np.where(good & (abs(x - middle) < 0.03 * w), x, middle)


def strip_of(rgb: np.ndarray, line: np.ndarray) -> np.ndarray:
    """What stands left of the line, on white. `rgb`: the page without the examiner's red ink."""
    h, top = rgb.shape[0], int(rgb.shape[0] * HEADER)
    out = rgb[top:, :int(line.max()) + 30].copy()
    for x, rows in zip(line, np.array_split(np.arange(h - top), BANDS)):
        out[rows[0]:rows[-1] + 1, max(0, x - 6):] = 255
    return out


def x_at(line: np.ndarray, y: float) -> float:
    """x of the line, in pixels, at height y (0 to 1 of the page)."""
    return float(line[min(BANDS - 1, max(0, int((y - HEADER) / (1 - HEADER) * BANDS)))])


def number_boxes_of(rgb: np.ndarray, line: np.ndarray, read, page_no: int, lines: list[dict]) -> list[dict]:
    """A box for each number left of the line. `read(rgb)`: the text lines of an image. `lines`: the reading of the whole
    page, which supports the strip and fills in a number the strip lost. `texts` holds both readings."""
    import cv2
    h, w = rgb.shape[:2]
    strip = strip_of(rgb, line)
    big = cv2.resize(strip, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_CUBIC)
    found = []
    for ln in read(big):
        x, y, bw, bh = ln["box"]
        found.append(ln | {"box": [x * strip.shape[1] / w, HEADER + y * (1 - HEADER), bw * strip.shape[1] / w, bh * (1 - HEADER)]})
    for ln in lines:
        x, y, bw, bh = ln["box"]
        end = x_at(line, y) / w
        if y + bh / 2 > HEADER and x < end - 0.03:              # it may run on into the answer: "Ans20.(D) Assertion"
            text = ln["text"].translate(_WIDE)
            found.append(ln | {"text": text if x + bw < end + 0.02 else re.split(r"(?<=\d)\W*\(|(?<=\d)[.)]\s", text, maxsplit=1)[0][:9],
                               "box": [x, y, min(bw, end - x), bh]})
    out: list[dict] = []
    for ln in found:
        text, (_, y, _, bh) = ln["text"].strip(), ln["box"]
        if not (numbers(text) or _like_label(text)):
            continue                        # a tick, a stray stroke, or a part such as "(i)"
        same = next((b for b in out if abs(b["box"][1] + b["box"][3] / 2 - y - bh / 2) < 0.02), None)
        if same:
            same["texts"].append(text[:60])
        else:
            out.append({"kind": "number", "id": f"{page_no}-n{len(out) + 1}", "answer": None, "box": [round(v, 5) for v in ln["box"]],
                        "confidence": ln["confidence"], "text": text[:60], "texts": [text[:60]], "question": None})
    return sorted(out, key=lambda b: b["box"][1])


def offered(box: dict) -> dict[int, float]:
    """The numbers a number box may stand for; a second reading that agrees makes them surer."""
    out: dict[int, float] = {}
    for i, text in enumerate(box["texts"]):
        for n, s in numbers(text).items():
            out[n] = out.get(n, 0) + (s if i == 0 else 0.5 * s)
    return out


def name_boxes(pages: list[list[dict]], anchors: list[tuple]) -> int:
    """Write the chosen question on each number box; returns how many stay unread."""
    unread = 0
    for p, boxes in enumerate(pages):
        for b in boxes:
            y, may = b["box"][1] + b["box"][3] / 2, offered(b)
            own = next((n for at, n, _ in anchors if at[0] == p and abs(at[1] - y) < 0.075 and n in may), None)
            b["question"] = f"Q{own}" if own else None
            unread += own is None
    return unread


def _like_label(text: str) -> bool:
    letters = re.sub(r"[^a-z]", "", text.lower())
    return 2 <= len(letters) <= 5 and letters[:3] in ("ans", "aus", "dus", "ns", "an", "arg", "us", "ars")


def numbers(text: str) -> dict[int, float]:
    """The question numbers a text left of the line may stand for. The "s" of "Ans" is often read as a digit: "An814." is
    14, "An&7." is 7, and "An29." may be 29 or 9; the order of the booklet decides between them."""
    from karma_web.sheet_numbers import candidates
    t = text.translate(_WIDE).strip()
    if t.startswith("(") or re.search(r"[=+×√/%°]|\d\s*[A-Za-z]{2}", t):
        return {}                           # "(1)" is a part (i)
    t = re.sub(r"^\W*[①@OQ0oD](?=\s*\.?\s*\d)", "Q", t)         # "①6.", "015."
    m = re.match(r"^\W*([A-Za-z]{0,4})\W{0,2}\s*(.*)$", t)
    letters, rest = m.group(1), m.group(2)
    if re.fullmatch(r"[A-Za-z]*?(?:s|S|[a-z]s)l[lI1i]?", letters) and not re.search(r"\d", rest):
        return {11: 1.0}                    # "Ansll."
    if re.fullmatch(r"\W*[lI1]\d\W*", letters[-1:] + rest) and letters[-1:] in ("l", "I"):
        rest, letters = "1" + rest, letters[:-1]                    # "Ansl1."
    groups = re.findall(r"\d+", rest)
    if not groups:
        return {}
    digits, named = "".join(groups), bool(letters)
    lost_s = named and not re.search(r"[sS]$", letters) and letters.upper() != "Q"
    found: dict[int, float] = {}

    def add(number: str, sure: float) -> None:
        for n, s in candidates(number).items():
            found[n] = max(found.get(n, 0), s * sure)

    if len(digits) == 1:
        add(digits, 1.5)
        if re.search(r"s?[tlI]$", letters):                         # "Aust7." is "Aus 17."
            add("1" + digits, 1.2)
    elif len(digits) == 2:
        if len(groups) == 2 and lost_s:                             # "An8.6." is "Ans 6."
            add(digits[1], 1.5)
        else:
            add(digits, 1.3 if lost_s and digits[0] in "2358" else 1.5)
            if lost_s and digits[0] in "2358":
                add(digits[1], 1.3)
    elif len(digits) == 3:
        add(digits[1:], 1.5 if digits[0] in "2358" else 0.9)
    return found


def cut(boxes: list[dict], anchors: list[tuple[float, int]], lines: list[dict], page_no: int, ruled: bool) -> list[dict]:
    """The answer boxes of one page, cut where the student wrote the next number. `anchors`: (y, number) on this page, empty
    for a page without the line. `lines`: the text right of it. SECTION headings get a box of their own, and what is left
    of an answer above or below one stays an answer. A number that no box covers gets one. With anchors, each box carries
    the number written beside it as "own" (None: it goes on with the answer before)."""
    heads = [ln for ln in lines if SECTION.match(ln["text"])]
    rest = [ln for ln in lines if not SECTION.match(ln["text"]) and re.search(r"\w", ln["text"])]
    mid = lambda ln: ln["box"][1] + ln["box"][3] / 2                                            # noqa: E731
    out: list[dict] = [{"kind": "heading", "id": f"{page_no}-h{i}", "answer": None, "box": ln["box"], "confidence": ln["confidence"],
                        "text": ln["text"][:200], "question": None} for i, ln in enumerate(heads, 1)]
    for b in boxes:
        x, top, w, h = b["box"]
        inside = [ln for ln in rest if top <= mid(ln) <= top + h and ln["box"][0] < x + w and ln["box"][0] + ln["box"][2] > x]
        marks = [(y - 0.02, y) for i, (y, n) in enumerate(anchors) if top + 0.03 < y < top + h - 0.01 and (not i or anchors[i - 1][1] != n)]
        breaks = [(ln["box"][1], ln["box"][1] + ln["box"][3]) for ln in heads if top - 0.01 <= mid(ln) <= top + h]
        if not marks and not breaks:
            out.append(dict(b))
            continue
        edges, pieces = sorted([(y0, y0) for y0, _ in marks] + breaks), []
        start = top
        for end, after in [*edges, (top + h, top + h)]:
            has_text = any(start - 0.005 <= mid(ln) <= end for ln in inside)
            has_number = any(start - 0.005 <= y <= end for y, _ in anchors)
            if end - start > 0.012 and (has_text or has_number):
                pieces.append((start, end))
            start = max(start, after)
        for i in range(len(pieces) - 2, -1, -1):            # a thin strip above a number: the top of its figure or fraction
            (y0, y1), (z0, z1) = pieces[i], pieces[i + 1]
            if y1 - y0 < THIN and not any(y0 - 0.005 <= y < y1 for y, _ in anchors):
                pieces[i:i + 2] = [(y0, z1)] if z0 - y1 < 0.005 else [(z0, z1)]
        for i, (y0, y1) in enumerate(pieces):
            out.append(b | {"id": b["id"] + (f"-{i + 1}" if i else ""), "box": [x, round(y0, 5), w, round(y1 - y0, 5)]})
    out = _without_doubles(out)
    ends = sorted([y for y, _ in anchors] + [ln["box"][1] for ln in heads])
    for i, (y, _) in enumerate(anchors, 1):                 # a written number the box finder passed over
        if any(b["kind"] == "answer" and b["box"][1] - 0.02 <= y <= b["box"][1] + b["box"][3] for b in out):
            continue
        end = next((e for e in ends if e > y + 0.01), 1.0)
        own = [ln["box"] for ln in rest if y - 0.02 <= mid(ln) < end - 0.02]
        if own and min(o[1] for o in own) < y + 0.03:
            x0, y0 = min(o[0] for o in own), min(o[1] for o in own)
            x1, y1 = max(o[0] + o[2] for o in own), max(o[1] + o[3] for o in own)
            out.append({"kind": "answer", "id": f"{page_no}-l{i}", "answer": None, "confidence": 0.0, "from_label": True,
                        "box": [round(v, 5) for v in (x0, y0, x1 - x0, y1 - y0)], "question": None, "question_from": None, "suggestion": None})
    if ruled:
        answers, taken = [b for b in out if b["kind"] == "answer"], set()
        for b in answers:
            y0, y1 = b["box"][1], b["box"][1] + b["box"][3]
            b["own"] = next((n for y, n in anchors if y0 - 0.012 <= y <= max(y1, y0 + 0.02)), None)
            taken.add(b["own"])
        for b in answers:                                   # or the free number just above the box
            if b["own"] is None:
                b["own"] = next((n for y, n in anchors if b["box"][1] - 0.06 <= y < b["box"][1] and n not in taken), None)
    return sorted(out, key=lambda b: (b["box"][1], b["box"][0]))


def _without_doubles(boxes: list[dict]) -> list[dict]:
    """Without the answer boxes that lie almost wholly inside another one."""
    def inside(a: dict, b: dict) -> bool:
        (x, y, w, h), (X, Y, W, H) = a["box"], b["box"]
        common = max(0, min(x + w, X + W) - max(x, X)) * max(0, min(y + h, Y + H) - max(y, Y))
        return common > 0.8 * w * h and (w * h, a["id"]) < (W * H, b["id"])
    return [a for a in boxes if a["kind"] != "answer" or not any(b is not a and b["kind"] == "answer" and inside(a, b) for b in boxes)]
