"""Compares a short English answer with the scheme (Answer Sheet Tester). Pure.

Only two kinds of answers get a suggestion: an option letter, and a fact of a few words that is written exactly as the
scheme prints it. Everything else (reasons, letters, paragraphs, a different wording) is for the teacher, never 0."""
from __future__ import annotations

import re

from karma_web import sheet_choice, sheet_labels

MAX_WORDS = 9
_OPTIONS = re.compile(r"\(\s*([A-Da-d])\s*\)")
_OPEN = re.compile(r"any\s+(?:one|two|three|other|relevant|appropriate)|value\s*p|to be awarded|suggested|½\s*\+|\d\s*\+\s*\d", re.I)


def without_label(rows: list[dict]) -> list[dict]:
    """The rows of an answer without "Ans 6.(B)(ii)" and the like. Rows that hold only a label go."""
    out = []
    for i, row in enumerate(rows):
        text = row["text"]
        for _ in range(3 if i < 3 else 0):
            label = sheet_labels.read_label(text, row["box"][0])
            if not label or not (label["number"] or label["part"] or label["named"]):
                break
            text = label["rest"]
        if re.search(r"\w", text) and not sheet_labels.heading(row["text"]):
            out.append(row | {"text": text})
    return out


def letters(scheme: str) -> list[str]:
    """Option letters the scheme accepts: "(D) – only", "(c) will / (d) should"."""
    start = re.match(r"\W*(?:\(\s*([A-Da-d])\s*\)|([A-D])\s*\))", scheme)
    if not start:
        return []
    more = re.findall(r"/\s*\(\s*([A-Da-d])\s*\)", scheme)
    return [x.upper() for x in dict.fromkeys([start[1] or start[2], *more])]


def option(rows: list[dict]) -> tuple[str, str, dict] | None:
    """(letter, text behind it, row) of the option the student wrote; None unless exactly one is seen."""
    seen = []
    for row in rows:
        m = re.match(r"\W*([A-Da-d])\s*(?:[).]|$)\s*(.*)$", row["text"].replace("）", ")"))
        if m:
            seen.append((m[1].upper(), m[2], row))
    return seen[0] if len(seen) == 1 else None


def facts(scheme: str) -> list[str]:
    """The short answers the scheme accepts, or [] when it asks for more than a fact."""
    text = re.sub(r"\(\s*(?:or\s+)?any other[^)]*\)?|\((?:the answer|no partial)[^)]*\)?", " ", scheme, flags=re.I)
    text = re.sub(r"\(\s*\d\s*\)|\s\d$", " ", text)
    if _OPEN.search(text):
        return []
    parts = [re.sub(r"\([^)]*\)", " ", p).strip(" .;-–") for p in re.split(r"\s*/\s*|;", text)]
    return [" ".join(p.split()) for p in parts if re.search(r"\w", p) and len(p.split()) <= MAX_WORDS] if len(parts) <= 6 else []


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace("’", "").replace("'", ""))


def same(read: str, wanted: str) -> bool:
    """Word for word. One misread character is allowed in words of six letters or more, but never a lost or added one:
    "learn" and "learns" are different answers."""
    a, b = _words(read), _words(wanted)
    return bool(b) and len(a) == len(b) and all(
        x == y or len(x) == len(y) >= 6 and sum(c != d for c, d in zip(x, y)) == 1 for x, y in zip(a, b))


def check(scheme: str, marks: str, rows: list[dict]) -> dict:
    """{marks, reason, final, final_expected, final_ok, final_boxes, confidence, read} for one answer."""
    rows = without_label(rows)
    out = {"marks": None, "confidence": None, "read": [{"text": r["text"], "confidence": round(r["confidence"], 4)} for r in rows[:30]]}
    if not rows:
        return out | {"reason": "Nothing could be read in this answer: the teacher marks."}

    def said(text: str, row: dict, ok: bool | None, wanted: str) -> dict:
        return {"final": text[:120], "final_expected": wanted[:120], "final_ok": ok, "confidence": round(row["confidence"], 4),
                "final_boxes": [{"page_no": row["page_no"], "box": row["box"]}]}

    wanted = letters(scheme)
    if wanted:
        found = option(rows)
        shown = " or ".join(f"({x})" for x in wanted)
        if not found:
            return out | {"final_expected": shown, "reason": f"No single option letter could be read. The scheme says {shown}: the teacher marks."}
        letter, text, row = found
        out |= said(f"({letter})", row, letter in wanted, shown)
        if letter not in wanted:
            return out | {"reason": f"KARMA read option ({letter}), but the scheme says {shown}. The teacher checks it."}
        whole = " ".join([text, *(r["text"] for r in rows[rows.index(row) + 1:])]).strip()
        printed = re.sub(r"\(\s*\d\s*\)\s*$", "", re.split(rf"\(?\s*{letter}\s*\)\s*[-–—]*", scheme, maxsplit=1, flags=re.I)[-1].split(" / (")[0]).strip()
        if whole and len(_words(whole)) > 1 and len(_words(printed)) > 1 and not sheet_choice.similar(whole, printed):
            return out | {"final_ok": None, "reason": f"Option ({letter}) fits the scheme, but the text written beside it could not be matched: the teacher checks it."}
        return out | {"marks": marks, "reason": f"Option ({letter}) matches the scheme."}
    accepted = facts(scheme)
    if not accepted or marks != "1":
        return out | {"reason": "This answer needs a teacher's judgement. The scheme's points are shown beside the reading."}
    text = " ".join(r["text"] for r in rows)
    hit = next((f for f in accepted if same(text, f)), None)
    if hit:
        return out | said(text, rows[0], True, hit) | {"marks": marks, "reason": f"The answer is the same as the scheme's: {hit}."}
    return out | said(text, rows[0], None, " / ".join(accepted)) | {"final_boxes": [], "confidence": None,
                                                                    "reason": "The wording is not exactly the scheme's: the teacher decides whether it means the same."}
