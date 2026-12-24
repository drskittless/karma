"""What the Answer Sheet Tester does with a question paper, an answer scheme and the readings (trial, see sheet_tester).

The paper and scheme are read with the same code the exam pages use (schemes_io); answers are marked with the same
markers (marking_service). Everything here is a suggestion: a question the markers cannot decide goes to the teacher
with a reason, never as 0.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field, replace
from fractions import Fraction

from karma.automark import ChoiceMarker, LineReading
from karma.contracts.marking import MarkRequest, SchemeStep, validate_result
from karma_web import (pdfs, processing, reading, scheme_english, scheme_layout, schemes_io, sheet_choice, sheet_english,
                       sheet_final, sheet_labels, sheet_steps)

MIN_TEXT = 200                              # fewer characters than this in a whole PDF: it is a scan
# letters the CBSE PDFs store in a symbol font's private range
_SYMBOLS = {0xF0B0: "°", 0xF061: "α", 0xF062: "β", 0xF070: "π", 0xF071: "θ", 0xF0B4: "×", 0xF05C: "∴", 0xF0D0: "∠",
            0xF044: "Δ", 0xF0DE: "⇒", 0xF07E: "~", 0xF0D6: "√", 0xF0B9: "≠", 0xF0A3: "≤", 0xF0B3: "≥"}
_PRIVATE = {c: _SYMBOLS.get(c, " ") for c in range(0xF000, 0xF100)}
TICK = Fraction(1, 2)                       # schemes_io drafts count marks in halves
_LETTER = re.compile(r"\(?([A-Da-d])\)?")
_START = re.compile(r"^\s*(?:Q\s*\.?\s*)?(\d{1,2})\s*[.)]\s*(\S.*)$")


@dataclass
class Papers:
    """One user's question paper and answer scheme. `scans` holds uploads with no text until the job reads them."""
    texts: dict[str, str]
    scans: dict[str, bytes]
    questions: list[dict]
    pieces: list[tuple] = field(default_factory=list)           # the scheme's text with its place on the page
    pages: int = 0                                              # pages of the scheme, read or not
    report: dict | None = None                                  # what was found in the scheme: scheme_report


def pdf_text(kind: str, data: bytes) -> str:
    """The upload's own text, or "" when it is a scan or a photo."""
    if data[:5] != b"%PDF-":
        return ""
    text = pdfs.text_layer(data) if kind == "scheme" else "\n".join(pdfs.page_texts(data))
    return text if len("".join(text.split())) >= MIN_TEXT else ""


def clean(text: str) -> str:
    return " ".join(text.translate(_PRIVATE).split())


def question_texts(paper: str) -> dict[str, str]:
    """Question number -> its English text. CBSE papers print each question in Hindi first, in a font that extracts as
    noise, so the version with the most ordinary English words wins. Shown for reference, never used for marking."""
    blocks: list[tuple[int, list[str]]] = []
    for line in paper.splitlines():
        m = _START.match(line)
        if m and 1 <= int(m.group(1)) <= 60:
            blocks.append((int(m.group(1)), [m.group(2)]))
        elif blocks and len(blocks[-1][1]) < 14:
            blocks[-1][1].append(line)
    best: dict[str, tuple[int, str]] = {}
    for n, lines in blocks:
        text = clean(" ".join(lines))[:600]
        words = len(re.findall(r"\b(?:the|of|is|in|and|to|a|are|find|if|then|that|what|with|for|on|by)\b", text, re.I))
        words -= len(re.findall(r"[{}$|¥§©ª]", text))
        if words > 0 and words > best.get(f"Q{n}", (0, ""))[0]:
            best[f"Q{n}"] = words, text
    return {q: t for q, (_, t) in best.items()}


_SECTION = re.compile(r"^\s*Section\s*[-–—]?\s*[A-F]\b\D*?(\d{1,2})\s*marks?\s+each", re.I)
_ROW = re.compile(r"^\s*Q?\s*(\d{1,2})\s*(?:\(([a-d])\))?[.):]?\s+(\S.*)$")
_ROW_END = re.compile(r"(?:^|\s)(\d{1,2})\s*$")
_ANSWER = re.compile(r"Answer\s*[:.]?\s*\(?([A-D])\)?\s*\.?\s*$", re.I)


def table_draft(text: str) -> list[dict]:
    """Questions of a scheme typed as a table: under "Section B | 2 marks each", one row per question with its number,
    the marking points (each followed by its marks, such as "(1)") and the total at the end. "23(b)" is a choice."""
    questions: list[dict] = []
    marks, row = None, None

    def close(last_line: str) -> bool:
        end = _ROW_END.search(last_line)
        return bool(end) and int(end.group(1)) == marks

    def store(number: int, body: str) -> None:
        body = " ".join(_ROW_END.sub("", body).split())
        parts = re.split(r"\((\d{1,2})\)(?=[.\s]|$)", body)
        points = [(parts[i].strip(" ."), int(parts[i + 1])) for i in range(0, len(parts) - 1, 2)]
        if sum(m for _, m in points) != marks or not all(d for d, _ in points):
            points = [(body, marks)]
        answer = _ANSWER.search(body)
        steps = [{"description": d, "ticks": 2 * m, "check_result": answer.group(1).upper() if answer else ""} for d, m in points]
        if not questions or questions[-1]["id"] != f"Q{number}":
            questions.append({"id": f"Q{number}", "marks": str(marks), "options": []})
        questions[-1]["options"].append({"steps": steps})
        value = re.search(r"=\s*(-?\d+(?:\.\d+)?)$", steps[-1]["description"])
        if value and not answer and not re.search(r"\bOR\b", body):
            steps[-1]["check_result"] = value.group(1)

    last = 0
    for line in text.splitlines():
        section = _SECTION.match(line)
        if section:
            marks, row = int(section.group(1)), None
            continue
        if marks is None:
            continue
        m = _ROW.match(line) if row is None else None
        if m and last <= int(m.group(1)) <= last + 2 and (int(m.group(1)) != last or m.group(2)):
            row = [int(m.group(1)), re.sub(r"^OR\b\s*", "", m.group(3))]
        elif row:
            row[1] += "\n" + line
        else:
            continue
        if close(line):
            store(*row)
            last, row = row[0], None
    return questions


def paper_marks(paper: str) -> dict[str, Fraction]:
    """Marks per question. Newer papers say it only in the instructions: "In Section-B questions number 21 to 25 ...
    carrying 2 marks each"."""
    found = schemes_io.paper_marks(paper)
    if found:
        return found
    parts = {}
    for m in re.finditer(r"Section\W{0,3}([A-F])\W+questions?\s+(?:numbers?|nos?\.?)\s*(\d{1,2})\s*to\s*(\d{1,2})"
                         r"(.{0,250}?)(\d)\s*marks?\s+each", paper, re.I | re.S):
        parts.setdefault(m.group(1).upper(), (int(m.group(2)), int(m.group(3)), int(m.group(5))))
    rows, out = [parts[k] for k in sorted(parts)], {}
    for i, (first, end, value) in enumerate(rows):
        for n in range(first, (rows[i + 1][0] if i + 1 < len(rows) else end + 1)):
            out[f"Q{n}"] = Fraction(value)
    return out


def build_questions(paper: str, scheme: str, pieces: list[tuple] = ()) -> list[dict]:
    """[{id, marks, text, options: [[{description, marks, expected}]], expected, edited}] from the two texts. A question
    found in only one of them is kept, so a scheme KARMA cannot read never hides the paper's questions. `pieces`: the scheme's text with its place on the
    page. That reading comes first; reading by text order is used only when it finds more questions."""
    paper, scheme = paper.replace("\0", " "), scheme.replace("\0", " ")        # some CBSE papers use it as a space
    if pieces and scheme_english.is_english(scheme):
        return english_questions(paper, list(pieces))[0]
    marks, texts = paper_marks(paper) if paper else {}, question_texts(paper)
    found = schemes_io.draft_from_text(scheme, "TRIAL", "v1", paper)["questions"] if scheme else []
    for q in found:                         # read by text order: only an option letter is certain, never a value
        for step in (s for o in q["options"] for s in o["steps"]):
            if step.get("check_method") != "choice":
                step["check_result"] = ""
    table = table_draft(scheme)
    if len(table) >= 5 and len(table) >= len([q for q in found if q["options"] and q.get("marks")]):
        found = table
    layout = scheme_layout.layout_draft(list(pieces), marks)
    if layout and len(layout) >= len([q for q in found if q["options"] and q.get("marks")]):
        found = [{**q, "marks": str(q["marks"]), "options": [{"steps": [{**s, "ticks": int(s["marks"] / TICK)} for s in o["steps"]]}
                                                             for o in q["options"]]} for q in layout]
    known = {q["id"] for q in found}
    found = found + [{"id": q, "marks": "", "options": []} for q in marks.keys() | texts.keys() if q not in known]
    out = []
    for q in found:
        options = [[{"description": clean(s["description"])[:300], "marks": show(int(s["ticks"]) * TICK),
                     "expected": s.get("check_result", "")} for s in o["steps"]] for o in q["options"]]
        options = [o for o in options if o]
        only = options[0] if len(options) == 1 else []
        total = (schemes_io.parse_marks(q.get("marks")) or marks.get(q["id"])
                 or sum((Fraction(s["marks"]) for s in only), Fraction(0)))
        expected = only[-1]["expected"] if only else ""
        finals = [] if _LETTER.fullmatch(expected) else final_answers(options, total)
        out.append({"id": q["id"], "marks": show(total) if total else "", "text": texts.get(q["id"], ""), "options": options,
                    "finals": finals, "expected": expected or (finals[0] if len(finals) == 1 else ""), "edited": False})
    return sorted(out, key=_order)


def english_questions(paper: str, pieces: list[tuple]) -> tuple[list[dict], dict]:
    total = re.search(r"Maximum\s+Marks\s*:?\s*(\d{2,3})", paper, re.I)
    found, report = scheme_english.draft(pieces, paper_marks(paper) if paper else {}, int(total[1]) if total else None)
    out = [{"id": q["id"], "marks": show(Fraction(q["marks"])) if q["marks"] else "", "text": "", "finals": [], "edited": False,
            "expected": "", "page": q["page"], "rule": clean(q["rule"]),
            "options": [[{"description": clean(s["description"])[:600], "marks": show(Fraction(s["marks"])), "expected": s["check_result"]}
                         for s in o["steps"]] for o in q["options"]]} for q in found]
    return out, report


def scheme_report(p: Papers) -> dict | None:
    """What was read in the scheme, and what is missing: {subject, questions, parts, pages, pages_total, marks, printed_marks,
    problems, blocked}. `blocked`: whole questions are missing or the marks do not add up, so nothing is marked."""
    if "scheme" not in p.texts:
        return None
    read = sorted({piece[0] for piece in p.pieces if str(piece[5]).strip()})
    if p.pieces and scheme_english.is_english(p.texts["scheme"]):
        found = english_questions(p.texts.get("paper", ""), p.pieces)[1]
        subject, numbers, problems = "english", found["numbers"], list(found["problems"])
        parts, marks, printed = found["parts"], found["marks"], found["printed_marks"]
    else:
        have = [q for q in p.questions if q["options"]]
        subject, problems, parts = "maths", [], len(have)
        numbers = sorted({int(m[1]) for q in have if (m := re.match(r"Q(\d+)", q["id"]))})
        marks = show(sum((schemes_io.parse_marks(q["marks"]) or Fraction(0) for q in have), Fraction(0)))
        total = re.search(r"Maximum\s+Marks\s*:?\s*(\d{2,3})", p.texts.get("paper", ""), re.I)
        printed = int(total[1]) if total else None
        without = [q["id"] for q in p.questions if not q["options"] and not q["edited"]]
        if without:
            problems.append(f"In the question paper but not found in the scheme: {', '.join(without)}")
        if printed and numbers and str(printed) != marks:
            problems.append(f"The paper is worth {printed} marks, but the questions found add up to {marks}: some may be missing")
    gaps = [n for n in range(1, max(numbers, default=0)) if n not in numbers]
    if gaps:
        problems.insert(0, f"Missing question number(s): {', '.join(map(str, gaps))}")
    if not numbers:
        problems.insert(0, "No questions were found in the scheme")
    unread = [n for n in range(1, p.pages + 1) if n not in read] if p.pieces else []
    if unread:
        problems.append(f"No text could be read on scheme page(s) {', '.join(map(str, unread))}")
    short = bool(printed) and str(printed) != marks
    return {"subject": subject, "questions": len(numbers), "parts": parts, "pages": len(read), "pages_total": max(p.pages, len(read)),
            "marks": marks, "printed_marks": printed, "problems": problems,
            "blocked": subject == "english" and bool(gaps or not numbers or short or unread)}


def final_answers(options: list[list[dict]], total: Fraction) -> list[str]:
    """The final answer of each choice, "" where the scheme prints no plain value. A case study (4 marks in CBSE
    papers) has several parts, so no single answer stands for all its marks."""
    parts = any(re.search(r"\((?:ii|iii)\)", s["description"]) for o in options for s in o)
    return ["" for _ in options] if parts or total == 4 else [sheet_final.scheme_final(o) for o in options]


def _order(q: dict) -> tuple:
    path = sheet_labels.path_of(q["id"])
    if path and path[2] in sheet_labels.ROMAN:
        return path[0], path[1], sheet_labels.ROMAN.index(path[2])
    return int(re.sub(r"\D.*", "", q["id"][1:]) or 0), q["id"], 0


def show(f: Fraction) -> str:
    return str(f)


def edit_question(questions: list[dict], qid: str, marks: str, expected: str) -> None:
    """The user's own expected answer (alternatives separated by ';') replaces the scheme's steps for this question."""
    total = schemes_io.parse_marks(marks)
    if not total or total <= 0 or total > 100:
        raise ValueError("write the marks as a number, such as 2 or 1.5")
    q = next((q for q in questions if q["id"] == qid), None)
    if q is None:
        q = {"id": qid, "text": "", "options": [], "finals": []}
        questions.append(q)
        questions.sort(key=_order)
    q.update(marks=show(total), expected=expected.strip(), edited=True)


def read_answers(answers: list[dict], lines: list[dict]) -> None:
    """Give each answer box on one page the text lines read inside it."""
    for a in answers:
        x, y, w, h = a["box"]
        inside = [ln for ln in lines if y <= ln["box"][1] + ln["box"][3] / 2 <= y + h
                  and ln["box"][0] < x + w and ln["box"][0] + ln["box"][2] > x]
        a["lines"] = [{"text": ln["text"][:300], "confidence": ln["confidence"], "box": ln["box"]} for ln in inside[:60]]
        a["reading"] = "\n".join(ln["text"] for ln in inside)[:2000]
        a["reading_confidence"] = round(sum(ln["confidence"] for ln in inside) / len(inside), 4) if inside else None


def without_label(lines: list, qid: str) -> list:
    """The lines without the question number written before the first one: "Q1. 3x + 7" is read as "Q1.3x+7", which no
    marker can check. Only a label with its Q or Ans and this question's own number goes; "1.3x" may be a decimal."""
    number = re.match(r"Q(\d+)", qid)
    if not lines or not number:
        return lines
    label = rf"^(\s*(?:\\\[)?\s*)(?:Question|Ques|Q|Ans)\s*\.?\s*(?:No\.?\s*)?{number.group(1)}\s*[.):-]\s*"
    first = replace(lines[0], text=re.sub(label, r"\1", lines[0].text, flags=re.I))
    return [first, *lines[1:]]


def option_values(text: str, letter: str) -> tuple[str, ...]:
    """What the question paper prints for this option: "(A) 1650" may be written in full, not only as "(A)"."""
    found = re.findall(rf"\({letter}\)\s*(.*?)\s*(?=\([A-D]\)|$)", text)
    value = found[0] if len(found) == 1 else ""
    if letter == "D":                       # the last option runs on into the marks and the page footer
        value = re.split(r"\s+1(?:\s|$)|\s+\d+/\d+/\d+", value)[0]
    if re.fullmatch(r"\d+ \d+", value):     # a printed fraction: top and bottom come out as two numbers
        value = value.replace(" ", "/")
    return (value,) if 0 < len(value) <= 60 else ()


def join_crops(rgbs: list):
    """The boxes of one answer, one under the other on white."""
    import numpy as np
    width = max(c.shape[1] for c in rgbs)
    return np.vstack([np.pad(c, ((0, 12), (0, width - c.shape[1]), (0, 0)), constant_values=255) for c in rgbs])


def outer_boxes(todo: list[tuple]) -> list[tuple]:
    """(page, answer) pairs without the boxes that lie inside another box of the same answer."""
    def inside(p, a, q, b) -> bool:
        (x, y, w, h), (X, Y, W, H) = a["box"], b["box"]
        common = max(0, min(x + w, X + W) - max(x, X)) * max(0, min(y + h, Y + H) - max(y, Y))
        return p is q and a is not b and common > 0.8 * w * h and w * h < W * H
    return [(p, a) for p, a in todo if not any(inside(p, a, q, b) for q, b in todo)]


def rows_of(group: list[tuple]) -> list[dict]:
    """The text lines of one answer as rows from top to bottom across its pages: {page_no, box, text, confidence}.
    Pieces at the same height are one row; a line inside two overlapping boxes counts once."""
    seen, rows = set(), []
    lines = [(page.page_no, ln) for page, a in group for ln in a.get("lines", [])]
    for page_no, ln in sorted(lines, key=lambda p: (p[0], p[1]["box"][1] + p[1]["box"][3] / 2)):
        x, y, w, h = ln["box"]
        if (page_no, x, y, w, h) in seen or not ln["text"].strip():
            continue
        seen.add((page_no, x, y, w, h))
        if rows and rows[-1]["page_no"] == page_no and abs(rows[-1]["middle"] - (y + h / 2)) < 0.012:
            rows[-1]["parts"].append(ln)
        else:
            rows.append({"page_no": page_no, "middle": y + h / 2, "parts": [ln]})
    for row in rows:
        parts = sorted(row.pop("parts"), key=lambda ln: ln["box"][0])
        x0, y0 = min(ln["box"][0] for ln in parts), min(ln["box"][1] for ln in parts)
        x1, y1 = max(ln["box"][0] + ln["box"][2] for ln in parts), max(ln["box"][1] + ln["box"][3] for ln in parts)
        row |= {"box": [round(v, 5) for v in (x0, y0, x1 - x0, y1 - y0)], "text": " ".join(ln["text"] for ln in parts),
                "confidence": min(ln["confidence"] for ln in parts)}
    return rows


REREAD = 6                                  # lines read a second time per answer; about 3 seconds each


def check_final(q: dict, rows: list[dict], reread) -> dict | None:
    """Compare the student's final answer with the scheme's. Lines that settle it are read again by the maths reader, so
    two models must not disagree. None when the scheme has no plain final answer. Never says 0: a different or unread
    final answer goes to the teacher, who may still give marks for the working."""
    finals = [q["expected"]] if q["edited"] or not q.get("finals") else q["finals"]
    wanted = [(i, text, sheet_final.parse(text)) for i, text in enumerate(finals, 1)]
    if not any(values for *_, values in wanted) or not all(values or not text for _, text, values in wanted):
        return None
    texts, second = [[row["text"]] for row in rows], {}

    def look() -> list[tuple]:
        return [(i, text, *sheet_final.compare(values, texts)) for i, text, values in wanted if values]

    def again(numbers) -> None:
        for n in numbers:
            if n not in second and len(second) < REREAD and re.search(r"\w", rows[n]["text"]):
                second[n] = reread(rows[n])
                texts[n] = [second[n]["text"], rows[n]["text"]] if second[n] else texts[n]

    found = look()
    again(sorted({n for f in found if f[2] for n in f[4]}))
    if not any(f[2] for f in look()):
        again(range(len(rows) - 1, -1, -1))
    found = look()
    for row, read in zip(rows, texts):
        row["texts"] = read                 # both readings, for the marking points
    right = [f for f in found if f[2]]
    best = right[0] if right else next((f for f in found if f[2] is False), next((f for f in found if f[3]), found[0]))
    choice, text, same, said, where = best
    out = {"marks": None, "final": said, "final_expected": text if right or len(finals) == 1 else "", "final_ok": same,
           "final_boxes": [{"page_no": rows[n]["page_no"], "box": rows[n]["box"]} for n in where],
           "read": [{"text": second[n]["text"] if second.get(n) else row["text"], "confidence": row["confidence"]}
                    for n, row in enumerate(rows)][-30:],
           "confidence": round(min((max(rows[n]["confidence"], (second.get(n) or rows[n])["confidence"]) for n in where), default=0), 4)}
    if len(right) == 1:
        which = f" (choice {choice})" if len(finals) > 1 else ""
        return out | {"marks": show(schemes_io.parse_marks(q["marks"])),
                      "reason": f"The final answer matches the scheme{which}: {text}. Full marks suggested; the working was not checked."}
    if right:
        return out | {"final_ok": None, "reason": "The final answer fits more than one choice of the scheme: the teacher marks."}
    if len(finals) > 1 and same is False:   # it may be the choice whose final answer is not known
        out |= {"final_ok": None}
        return out | {"reason": f"KARMA read the final answer as {said}, which fits no choice it can check: the teacher marks."}
    if same is False:
        return out | {"reason": f"KARMA read the final answer as {said}, but the scheme says {text}. The teacher checks it and the working."}
    if said:
        return out | {"reason": f"The final answer could not be read clearly ({said}): the teacher marks."}
    if len(finals) > 1:
        return out | {"reason": "The final answer fits no choice KARMA can check (the other one may be a proof or have no plain value): the teacher marks."}
    return out | {"reason": "No final answer KARMA can compare was found: the teacher marks."}


class _Lines:
    """The page reading, handed to a marker as if it had just been read."""
    name = "page-reading"

    def __init__(self, lines: list[tuple[str, float]]) -> None:
        self.lines = lines

    def read(self, image: bytes) -> list[LineReading]:
        return [LineReading(t, c, None, None, False) for t, c in self.lines]


def teacher(reason: str) -> dict:
    return {"marks": None, "reason": reason, "read": [], "confidence": None}


class Readers:
    """The app's own reading models, on the caller's thread."""

    def __init__(self, settings) -> None:
        self.settings = settings

    def lines(self, rgb) -> list[dict]:
        """Text lines of one page, top to bottom. Raises reading.ReadingUnavailable."""
        model, why = processing._model(self.settings)
        if model is None:
            raise reading.ReadingUnavailable(why)
        found = processing._read(model, rgb[:, :, ::-1].copy(), self.settings.hwr_model)
        return sorted(processing._lines(found, rgb.shape[1], rgb.shape[0]), key=lambda r: (r["box"][1], r["box"][0]))

    def maths_line(self, rgb) -> dict | None:
        """One handwritten line read by the maths reader, or None when it sees nothing."""
        from karma_web.marking_service import read_maths
        found = read_maths(self.settings, rgb)
        return {"text": " ".join(ln.text for ln in found)[:300], "confidence": min(ln.confidence for ln in found)} if found else None

    def mark(self, req: MarkRequest):
        from karma_web.marking_service import QuestionService
        service = QuestionService(self.settings, lambda lines: without_label(lines, req.question_id))
        result = service.mark(req)
        return result, service.lines_read


def suggest(q: dict | None, crop, subject: str, readers, rows: list[dict], reread=lambda row: None) -> dict:
    """`answer_marks`, and for longer Maths answers what was seen of each marking point."""
    found = answer_marks(q, crop, subject, readers, rows, reread)
    if subject != "maths" or q is None or q["edited"] or not any(len(o) > 1 for o in q["options"]):
        return found
    chosen = sheet_steps.choose(q["options"], [row | {"texts": row.get("texts", [row["text"]])} for row in rows], q["text"])
    if chosen is None:
        return found
    _, points = chosen
    seen, whole = Fraction(sheet_steps.total(points)), schemes_io.parse_marks(q["marks"])
    out = found | {"points": points}
    counted = sum(p["state"] == "found" for p in points)
    if found["marks"]:
        rest = [str(i) for i, p in enumerate(points, 1) if p["state"] != "found"]
        said = "All marking points were seen." if not rest else f"Not confirmed in the working: point {', '.join(rest)}. Please check."
        return out | {"reason": found["reason"].replace(" Full marks suggested; the working was not checked.", f" Full marks suggested. {said}")}
    if seen and whole and seen <= whole:
        return out | {"marks": show(seen), "partial": seen < whole, "confidence": found["confidence"],
                      "reason": f"{counted} of {len(points)} marking points were seen in the working, worth {show(seen)} of {show(whole)}. "
                                "The others were not seen or need a person: the teacher checks them. " + found["reason"]}
    return out


def answer_marks(q: dict | None, crop, subject: str, readers, rows: list[dict], reread) -> dict:
    """A suggestion for one answer, or the reason it goes to the teacher. `rows`: its text from the page reading
    (rows_of). Multiple choice uses that text; for longer answers the final answer is compared first, and `reread` gives
    the maths reader's version of a row. A short answer that is still open is read again from `crop`."""
    from PIL import Image
    if q is None:
        return teacher("Choose the question number first.")
    marks = schemes_io.parse_marks(q["marks"])
    if subject == "english" and marks and (q["edited"] or q["options"]):
        wanted = q["expected"].replace(";", "/") if q["edited"] else " OR ".join(s["description"] for o in q["options"] for s in o)
        if re.fullmatch(r"\(?[A-Da-d]\)?", wanted.strip()):
            wanted = f"({wanted.strip().strip('()')})"
        return sheet_english.check(wanted, show(marks), rows)
    final = check_final(q, rows, reread) if subject == "maths" and marks else None
    if final and (final["marks"] or final["final"] or len(rows) > 8 or len(q["options"]) > 1 and not q["edited"]):
        return final
    if len(q["options"]) > 1 and not q["edited"]:
        return teacher("This question has an OR choice. Type the expected answer for the one the student chose.")
    accepted = tuple(v.strip() for v in q["expected"].split(";") if v.strip())[:8]
    if not accepted or not marks:
        return teacher("The scheme has no final value to compare (a proof, a graph or several parts): the teacher marks. "
                       "You can type an expected answer to try it.")
    choice = _LETTER.fullmatch(accepted[0]) is not None
    if choice and len(accepted) == 1:
        letter = accepted[0].strip("()").upper()
        printed = q["options"][0][0]["description"] if len(q["options"]) == 1 else ""
        after = re.search(rf"\({letter}\)\s*(.{{1,200}})", printed)         # the scheme prints it too
        accepted += option_values(q["text"], letter) + ((after.group(1).strip(),) if after else ())
    if subject == "english" and not choice:
        return teacher("Written English answers are for the teacher.")
    out = io.BytesIO()
    Image.fromarray(crop).save(out, "PNG", compress_level=1)
    req = MarkRequest(question_id=q["id"], subject=subject, question_text=q["text"] or q["id"], max_marks=marks,
                      steps=(SchemeStep(id="S1", description="Expected answer", marks=marks,
                                        kind="mcq" if choice else "maths_value", accepted=accepted),),
                      answer_image=out.getvalue())
    extra: dict = {}
    if choice:
        lines = [{"text": row["text"], "confidence": row["confidence"]} for row in rows]
        seen = sheet_choice.tidy(lines, accepted[0].strip("()").upper(), accepted[1:])
        if not seen:
            return teacher("Nothing could be read in this answer.")
        result = ChoiceMarker(_Lines(seen)).mark(req)
        where = next((row for row in rows if sheet_choice.split(row["text"])), None)
        if where:
            letter = sheet_choice.split(where["text"])[0]
            extra = {"final": f"({letter})", "final_expected": f"({accepted[0].strip('()').upper()})",
                     "final_ok": True if result.marks else None if f"({letter})" == f"({accepted[0].strip('()').upper()})" else False,
                     "final_boxes": [{"page_no": where["page_no"], "box": where["box"]}]}
        lines = [LineReading(ln["text"], ln["confidence"], None, None, False) for ln in lines]
    else:
        result, lines = readers.mark(req)
    validate_result(req, result)
    return {"marks": show(result.marks) if result.marks else None,      # never 0: an unclear answer is not a zero
            "reason": result.reason[:500], "confidence": round(result.confidence, 4),
            "read": [{"text": ln.text[:300], "confidence": round(ln.confidence, 4)} for ln in lines[:30]]} | extra
