"""Answer Sheet Tester (trial, KARMA_SHEET_TESTER=on): a question paper, an answer scheme and one
handwritten booklet per user, the boxes found on it, their readings and suggested marks (sheet_marking).

Nothing here touches exams, booklets, marks, the database or the audit log, and nothing read from a sheet is logged.
Pages live in <app_dir>/sheet_tester until "Clear all", a new upload or a restart. One job runs at a time, on one
long-lived thread, holding one model at a time.

The trained models come from karma_ml/trained, which does the checksums, the examiner-ink masking and the 12 px
padding used in training. A missing or altered model is named on the page.
"""
from __future__ import annotations

import io
import math
import queue
import shutil
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from karma_ml.trained import REGION_PAD, Detector, ModelUnavailable, TrainedModels, mask_examiner_ink, region_crop
from karma_web import pdfs, reading, sheet_labels, sheet_margin, sheet_marking, sheet_numbers
from karma_web.sheet_marking import Papers, Readers

DPI = 150                                  # the models were trained on pages rendered at 150 DPI
PHOTO_LONG_SIDE = round(11.69 * DPI)       # a photo has no true DPI: shrink it to the size of an A4 page
MODEL_NAMES = {"region": "Answer finder", "evidence": "Evidence finder"}


class TesterBusy(ValueError):
    """A job is running (409)."""


@dataclass
class Page:
    page_no: int
    path: Path
    size: tuple[int, int]                           # width, height
    revision: int = 1
    checked: bool = False                           # both passes finished on this image
    boxes: list[dict] = field(default_factory=list)


@dataclass
class Sheet:
    folder: Path
    pages: list[Page]
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "ready"                           # ready, running, done, cancelled, failed
    message: str = ""
    done: int = 0
    total: int = 0
    problems: list[str] = field(default_factory=list)
    cancel: threading.Event = field(default_factory=threading.Event)


def _open_photo(data: bytes):
    """PNG or JPEG only; the size is checked before the pixels are decoded."""
    from PIL import Image, ImageOps
    try:
        img = Image.open(io.BytesIO(data), formats=("PNG", "JPEG"))
        if img.width * img.height > pdfs.MAX_IMAGE_PIXELS:
            raise pdfs.PdfError("image too large")
        img = ImageOps.exif_transpose(img).convert("RGB")       # phone photos store their turn separately
    except pdfs.PdfError:
        raise
    except Exception:
        raise pdfs.PdfError("this image is damaged or cannot be read") from None
    img.thumbnail((PHOTO_LONG_SIDE, PHOTO_LONG_SIDE))
    return img


def _pages(data: bytes):
    """PIL images of the upload, one at a time."""
    from PIL import Image
    if data[:5] != b"%PDF-":
        yield _open_photo(data)
        return
    pdfs.check_page_sizes(data, DPI)
    for png in pdfs.render_pages(data, DPI):
        yield Image.open(io.BytesIO(png))


class SheetTester:
    def __init__(self, folder: Path, models: TrainedModels, readers: Readers) -> None:
        self.folder, self.models, self.readers = folder, models, readers
        self._lock = threading.RLock()              # guards _sheets, page files and the running job
        self._sheets: dict[int, Sheet] = {}
        self._papers: dict[int, Papers] = {}
        self._running: Sheet | None = None          # stays set until the worker has really stopped
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None

    # ---- requests -------------------------------------------------------------------------------------------
    def view(self, user: int) -> dict:
        with self._lock:
            sheet = self._sheets.get(user)
            return {"models": [{"name": name, "problem": self.models.problem(kind)}
                               for kind, name in MODEL_NAMES.items()],
                    "busy": self._running is not None, "sheet": sheet and self._sheet_view(sheet),
                    **self._papers_view(user)}

    def _papers_view(self, user: int) -> dict:
        p = self._papers.get(user) or Papers({}, {}, [])
        return {kind: "scan" if kind in p.scans else "read" if kind in p.texts else None for kind in ("paper", "scheme")
                } | {"questions": [dict(q) for q in p.questions], "scheme_report": p.report}

    def _sheet_view(self, s: Sheet) -> dict:
        return {"id": s.id, "status": "stopping" if s.status == "running" and s.cancel.is_set() else s.status,
                "message": s.message, "done": s.done, "total": s.total, "problems": list(s.problems),
                "pages": [{"page_no": p.page_no, "revision": p.revision, "checked": p.checked,
                           "boxes": list(p.boxes)} for p in s.pages]}

    def upload(self, user: int, data: bytes) -> None:
        self._refuse_running(user)
        folder = self.folder / uuid.uuid4().hex
        folder.mkdir(parents=True)
        try:
            pages = []
            for i, img in enumerate(_pages(data), 1):
                path = folder / f"{i}_1.png"
                img.save(path, "PNG")
                pages.append(Page(i, path, img.size))
            with self._lock:
                self._refuse_running(user)
                self._drop_sheet(user)
                self._sheets[user] = Sheet(folder, pages)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def upload_paper(self, user: int, kind: str, data: bytes) -> None:
        """The question paper or the answer scheme. A scan is read when the user presses Run."""
        if data[:5] == b"%PDF-":
            pdfs.check_page_sizes(data, DPI)
        else:
            _open_photo(data)
        text = sheet_marking.pdf_text(kind, data)
        pieces = pdfs.text_pieces(data) if text and kind == "scheme" else []
        count = len(pdfs.page_texts(data)) if pieces else 0
        with self._lock:
            self._refuse_running(user)
            p = self._papers.setdefault(user, Papers({}, {}, []))
            p.texts.pop(kind, None)
            p.scans.pop(kind, None)
            if kind == "scheme":
                p.pieces, p.pages = pieces, count
            if text:
                p.texts[kind] = text
            else:
                p.scans[kind] = data
            self._rebuild(user)

    def _rebuild(self, user: int) -> None:
        p = self._papers[user]
        p.questions = sheet_marking.build_questions(p.texts.get("paper", ""), p.texts.get("scheme", ""), p.pieces)
        p.report = sheet_marking.scheme_report(p)
        for a in self._answers(user):
            a["suggestion"] = None

    def _answers(self, user: int) -> list[dict]:
        sheet = self._sheets.get(user)
        return [b for p in sheet.pages for b in p.boxes if b["kind"] == "answer"] if sheet else []

    def edit_question(self, user: int, qid: str, marks: str, expected: str) -> None:
        with self._lock:
            self._refuse_running(user)
            sheet_marking.edit_question(self._papers.setdefault(user, Papers({}, {}, [])).questions, qid, marks, expected)
            for a in self._answers(user):
                if a["question"] == qid:
                    a["suggestion"] = None

    def number(self, user: int, answer_id: str, qid: str | None) -> None:
        with self._lock:
            self._refuse_running(user)
            a = next((a for a in self._answers(user) if a["id"] == answer_id), None)
            if a is None:
                raise LookupError("answer not found")
            if qid and qid not in {q["id"] for q in self._papers.get(user, Papers({}, {}, [])).questions}:
                raise ValueError("add this question first")
            for other in self._answers(user):               # an answer in several boxes is marked as one
                if other["question"] in (a["question"], qid):
                    other["suggestion"] = None
            if qid and a["question"] == qid:                # confirmed: it holds for every box of this question
                path, number_only = sheet_labels.path_of(qid), "question number" in (a.get("note") or "")
                for other in self._answers(user):               # a confirmed number also holds for its other parts
                    same = other["question"] and sheet_labels.path_of(other["question"])
                    if other["question"] == qid or (number_only and path and same and same[:2] == path[:2] and other.get("note") == a["note"]):
                        other["question_from"], other["suggestion"] = "you", None
            a["question"], a["question_from"], a["suggestion"] = qid or None, "you" if qid else None, None

    def turn(self, user: int, page_no: int, degrees: int) -> None:
        """Turn one page clockwise. Its boxes belonged to the old image, so they go."""
        from PIL import Image
        with self._lock:
            self._refuse_running(user)
            page = self._page(user, page_no)
            with Image.open(page.path) as img:
                turned = img.rotate(-degrees, expand=True)
            old, page.path = page.path, page.path.with_name(f"{page_no}_{page.revision + 1}.png")
            turned.save(page.path, "PNG")
            old.unlink(missing_ok=True)
            page.revision, page.size, page.checked, page.boxes = page.revision + 1, turned.size, False, []

    def image(self, user: int, page_no: int) -> bytes:
        with self._lock:
            return self._page(user, page_no).path.read_bytes()

    def run(self, user: int, subject: str = "maths") -> None:
        with self._lock:
            sheet = self._sheets.get(user)
            if sheet is None:
                raise ValueError("upload an answer sheet first")
            if self._running is not None:
                raise TesterBusy("another answer sheet is being checked; try again when it has finished")
            problem = self.models.problem("region")
            if problem:
                raise ValueError(f"{MODEL_NAMES['region']} is missing: {problem}")
            for p in sheet.pages:
                p.checked, p.boxes = False, []
            self._start(sheet, 3 * len(sheet.pages), lambda: self._check(user, sheet, subject))

    def suggest(self, user: int, subject: str, answer_id: str | None) -> None:
        """Suggest marks for one answer, or for every answer that has a question number."""
        with self._lock:
            sheet = self._sheets.get(user)
            if self._running is not None:
                raise TesterBusy("KARMA is busy with an answer sheet; try again when it has finished")
            todo = self._groups(sheet, answer_id) if sheet else []
            if not todo:
                raise ValueError("no answer has a question number yet")
            self._start(sheet, len(todo), lambda: self._suggest(user, sheet, subject, todo))

    @staticmethod
    def _groups(sheet: Sheet, answer_id: str | None = None) -> list[list[tuple[Page, dict]]]:
        """The answer boxes of each numbered question, in booklet order; only one question when `answer_id` is given."""
        every = [(p, b) for p in sheet.pages for b in p.boxes if b["kind"] == "answer"]
        wanted = dict.fromkeys(b["question"] for _, b in every if b["question"] and answer_id in (None, b["id"]))
        return [[(p, b) for p, b in every if b["question"] == q] for q in wanted]

    def _start(self, sheet: Sheet, total: int, job) -> None:
        sheet.status, sheet.message, sheet.problems = "running", "Starting", []
        sheet.done, sheet.total = 0, total
        sheet.cancel.clear()
        self._running = sheet
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._serve, name="karma-sheet-tester", daemon=True)
            self._thread.start()
        self._jobs.put((sheet, job))

    def cancel(self, user: int) -> None:
        with self._lock:
            sheet = self._sheets.get(user)
            if sheet is not None:
                sheet.cancel.set()

    def clear(self, user: int) -> None:
        with self._lock:
            self._papers.pop(user, None)
            self._drop_sheet(user)

    def _drop_sheet(self, user: int) -> None:
        with self._lock:
            sheet = self._sheets.pop(user, None)
            if sheet is not None:
                sheet.cancel.set()                  # the worker drops the job and its results
                shutil.rmtree(sheet.folder)

    def _refuse_running(self, user: int) -> None:
        with self._lock:
            sheet = self._sheets.get(user)
            if sheet is not None and sheet is self._running:
                raise TesterBusy("this answer sheet is being checked; cancel first")

    def _page(self, user: int, page_no: int) -> Page:
        sheet = self._sheets.get(user)
        page = next((p for p in sheet.pages if p.page_no == page_no), None) if sheet else None
        if page is None:
            raise LookupError("page not found")
        return page

    # ---- the one worker -------------------------------------------------------------------------------------
    def _serve(self) -> None:
        while True:
            sheet, job = self._jobs.get()
            try:
                job()
                status, message = ("cancelled", "Cancelled") if sheet.cancel.is_set() else ("done", "Finished")
            except (ModelUnavailable, reading.ReadingUnavailable) as e:
                status, message = "failed", str(e)
            except Exception as e:                  # the type only: a message could carry text from the sheet
                status, message = "failed", f"The check stopped because of an error ({type(e).__name__})"
            with self._lock:
                sheet.status, sheet.message = status, message
                self._running = None
            sheet = job = None

    def _check(self, user: int, sheet: Sheet, subject: str) -> None:
        self._read_scans(user, sheet)
        self._find(sheet)
        if not sheet.cancel.is_set():
            self._read(user, sheet, subject)
        with self._lock:
            known = user in self._papers and any(q["options"] for q in self._papers[user].questions)
            todo = self._groups(sheet) if known and not sheet.cancel.is_set() else []
            sheet.total += len(todo)
        try:
            self._suggest(user, sheet, subject, todo)
        except reading.ReadingUnavailable as e:             # the boxes and readings are still useful
            sheet.problems.append(f"Marks were not suggested: {e}")

    def _read_scans(self, user: int, sheet: Sheet) -> None:
        import numpy as np
        with self._lock:
            scans = dict(self._papers[user].scans) if user in self._papers else {}
        for kind, data in scans.items():
            lines, pieces = [], []
            for i, img in enumerate(_pages(data), 1):
                if sheet.cancel.is_set():
                    return
                sheet.message = f"Reading the {'question paper' if kind == 'paper' else 'answer scheme'}: page {i}"
                found = self.readers.lines(np.asarray(img.convert("RGB")))
                lines += [ln["text"] for ln in found]
                pieces += [(i, x, y, x + w, y + h, ln["text"]) for ln in found for x, y, w, h in [ln["box"]]]
            with self._lock:
                p = self._papers.get(user)
                if p is None or sheet.cancel.is_set():
                    return
                del p.scans[kind]
                p.texts[kind] = "\n".join(lines) or " "
                if kind == "scheme":
                    p.pieces, p.pages = pieces, i
                self._rebuild(user)

    def _read(self, user: int, sheet: Sheet, subject: str) -> None:
        """Read every page once, then give each answer its reading and question number."""
        rules = {}                                              # page number -> the red margin line
        for page in sheet.pages:
            rgb = self._pixels(sheet, page)
            if rgb is None:
                return
            sheet.message = f"Reading: page {page.page_no} of {len(sheet.pages)}"
            try:
                clean, numbers = mask_examiner_ink(rgb), []
                lines = self.readers.lines(clean)
                rule = sheet_margin.line_of(rgb) if subject == "maths" else None
                if rule is not None:
                    numbers = sheet_margin.number_boxes_of(clean, rule, self.readers.lines, page.page_no, lines)
                    rules[page.page_no] = rule / rgb.shape[1]
            except reading.ReadingUnavailable as e:
                sheet.problems.append(f"The handwriting was not read: {e}")
                return
            with self._lock:
                if sheet.cancel.is_set():
                    return
                sheet_marking.read_answers([b for b in page.boxes if b["kind"] == "answer"], lines)
                page.boxes = page.boxes + [{"kind": "line", "id": f"{page.page_no}-t{i}", "answer": None, "box": ln["box"],
                                            "confidence": ln["confidence"], "text": ln["text"][:300]}
                                           for i, ln in enumerate(lines, 1)] + numbers
                sheet.done += 1
        with self._lock:
            qs = self._papers[user].questions if user in self._papers else []
            report = self._papers[user].report if user in self._papers else None
            if report and report["questions"] and report["subject"] != subject:
                sheet.problems.append(f"This looks like {'an English' if report['subject'] == 'english' else 'a Maths'} scheme, "
                                      f"but the sheet was checked as {subject.capitalize()}. Choose the other subject and press Run.")
            if subject == "english":
                self._number_english(sheet, {path for q in qs if (path := sheet_labels.path_of(q["id"]))})
                return
            marks = {int(q["id"][1:]): q["marks"] for q in qs if q["id"][1:].isdigit()}
            self._number_maths(sheet, marks, rules)

    @staticmethod
    def _number_maths(sheet: Sheet, marks: dict[int, str], rules: dict) -> None:
        """Follow the numbers left of the margin line where a page has one; the answer boxes are cut to fit them. The
        caller holds the lock."""
        kinds = [{k: [b for b in p.boxes if b["kind"] == k] for k in ("answer", "line", "number")} for p in sheet.pages]
        sources = [k["number"] if p.page_no in rules else k["line"] for p, k in zip(sheet.pages, kinds)]
        anchors = sheet_numbers.anchors_of(sources, set(marks))
        for i, (page, k) in enumerate(zip(sheet.pages, kinds)):
            text = k["line"]
            if page.page_no in rules:                           # the number itself is not part of the answer
                line = rules[page.page_no]
                text = [ln for ln in text if ln["box"][0] + ln["box"][2] > sheet_margin.x_at(line, ln["box"][1]) + 0.01]
            own = [(at[1], n) for at, n, _ in anchors if at[0] == i] if page.page_no in rules else []
            _rearrange(page, sheet_margin.cut(k["answer"], own, text, page.page_no, page.page_no in rules), text, k["number"] + k["line"])
        sheet_numbers.number_boxes([([b for b in p.boxes if b["kind"] == "answer"], s) for p, s in zip(sheet.pages, sources)], marks)
        unread = sheet_margin.name_boxes([k["number"] if p.page_no in rules else [] for p, k in zip(sheet.pages, kinds)], anchors)
        if unread:
            sheet.problems.append(f"{unread} question number(s) left of the margin could not be read. They are marked \"No. ?\" on the page.")
        if rules and marks:
            missing = sorted(set(marks) - {n for _, n, _ in anchors})
            if missing:
                sheet.problems.append("No number was read for question(s) " + ", ".join(map(str, missing))
                                      + ". They may be unanswered, or their number was not readable.")

    @staticmethod
    def _number_english(sheet: Sheet, known: set) -> None:
        """Follow the student's labels; the boxes are cut or renamed to fit them. The caller holds the lock."""
        lines = [[b for b in p.boxes if b["kind"] == "line"] for p in sheet.pages]
        found, _ = sheet_labels.number_boxes([([b for b in p.boxes if b["kind"] == "answer"], ln)
                                              for p, ln in zip(sheet.pages, lines)], known)
        for page, boxes, ln in zip(sheet.pages, found, lines):
            _rearrange(page, boxes, ln, ln)
        every = [b for p in sheet.pages for b in p.boxes if b["kind"] == "answer"]
        doubt = len({b["question"] for b in every if b["question_from"] == "order"})
        loose = sum(b["question"] is None for b in every)
        if doubt:
            sheet.problems.append(f"{doubt} question number(s) were not clearly readable. They are marked with \"?\" and get no marks until you confirm them.")
        if loose:
            sheet.problems.append(f"{loose} box(es) could not be matched to a question. Choose the number for each, or leave it for the teacher.")

    def _suggest(self, user: int, sheet: Sheet, subject: str, todo: list) -> None:
        for n, group in enumerate(todo, 1):
            sheet.message = f"Suggesting marks: question {n} of {len(todo)}"
            with self._lock:
                qs = self._papers[user].questions if user in self._papers else []
                q = next((dict(q) for q in qs if q["id"] == group[0][1]["question"]), None)
                report = self._papers[user].report if user in self._papers else None
            stop = ""
            if report and report["blocked"] and not (q and q["edited"]):
                stop = "The answer scheme is not complete, so KARMA does not mark: " + "; ".join(report["problems"][:3])
            elif subject == "english" and any(a["question_from"] == "order" for _, a in group):
                stop = "Confirm the question number first: " + next(a["note"] for _, a in group if a["question_from"] == "order") + "."
            if stop:
                with self._lock:
                    for _, a in group:
                        a["suggestion"] = sheet_marking.teacher(stop)
                    sheet.done += 1
                continue
            crops, pixels = [], {}
            for page, a in sheet_marking.outer_boxes(group):
                rgb = self._pixels(sheet, page)
                if rgb is None:
                    return
                w, h = page.size
                if page.page_no not in pixels:
                    pixels[page.page_no] = mask_examiner_ink(rgb)
                x, y, bw, bh = a["box"]
                x0, y0, x1, y1 = region_crop((x * w, y * h, (x + bw) * w, (y + bh) * h), w, h, REGION_PAD)
                crops.append(pixels[page.page_no][y0:y1, x0:x1].copy())

            def reread(row: dict, pixels=pixels) -> dict | None:
                if sheet.cancel.is_set():
                    return None
                rgb = pixels[row["page_no"]]
                h, w = rgb.shape[:2]
                x, y, bw, bh = row["box"]
                x0, y0, x1, y1 = region_crop((x * w, y * h, (x + bw) * w, (y + bh) * h), w, h, REGION_PAD)
                return self.readers.maths_line(rgb[y0:y1, x0:x1].copy())

            found = sheet_marking.suggest(q, sheet_marking.join_crops(crops), subject, self.readers,
                                          sheet_marking.rows_of(group), reread)
            with self._lock:
                if sheet.cancel.is_set():
                    return
                for _, a in group:
                    a["suggestion"] = found
                sheet.done += 1

    def _find(self, sheet: Sheet) -> None:
        for kind in ("region", "evidence"):         # one model in memory at a time
            if sheet.cancel.is_set():
                return
            sheet.message = f"Loading: {MODEL_NAMES[kind]}"
            try:
                model = self.models.load(kind)
            except ModelUnavailable as e:
                text = f"{MODEL_NAMES[kind]} is missing: {e}"
                if kind == "region":
                    raise ModelUnavailable(text) from None
                sheet.problems.append(text)         # answer boxes are still useful
                break
            for page in sheet.pages:
                rgb = self._pixels(sheet, page)
                if rgb is None:
                    return
                sheet.message = f"{MODEL_NAMES[kind]}: page {page.page_no} of {len(sheet.pages)}"
                self._store(sheet, page, kind, model, rgb)
            model = None
        else:
            return
        with self._lock:
            for page in sheet.pages:
                page.checked = True
            sheet.done = 2 * len(sheet.pages)

    def _pixels(self, sheet: Sheet, page: Page):
        import numpy as np
        from PIL import Image
        with self._lock:                            # "Clear all" deletes the files under this lock
            if sheet.cancel.is_set():
                return None
            with Image.open(page.path) as img:
                return np.asarray(img.convert("RGB"))

    def _store(self, sheet: Sheet, page: Page, kind: str, model: Detector, rgb) -> None:
        w, h = page.size
        regions = [b for b in page.boxes if b["kind"] == "answer"]
        if kind == "region":
            found = model.find(rgb)
        else:
            found = model.find(rgb, [(x * w, y * h, (x + bw) * w, (y + bh) * h)
                                     for x, y, bw, bh in (b["box"] for b in regions)]) if regions else []
        rows = []
        for f in found:
            box = _fractions(f.box, w, h)
            if box is None or not math.isfinite(f.score):
                continue
            row = {"kind": "answer" if kind == "region" else "evidence", "box": box,
                   "confidence": round(min(1.0, max(0.0, float(f.score))), 4), "answer": None}
            if kind == "region":
                row |= {"reading": "", "lines": [], "reading_confidence": None, "question": None, "question_from": None, "suggestion": None}
            if kind == "evidence":
                if f.parent is None or not 0 <= f.parent < len(regions):
                    continue
                row["answer"] = regions[f.parent]["id"]
            rows.append(row)
        if kind == "region":
            rows.sort(key=lambda r: (r["box"][1], r["box"][0]))
        for i, row in enumerate(rows, 1):
            row["id"] = f"{page.page_no}-{'a' if kind == 'region' else 'e'}{i}"
        with self._lock:
            if sheet.cancel.is_set():
                return
            page.boxes = page.boxes + rows
            page.checked = kind == "evidence"
            sheet.done += 1


def _rearrange(page: Page, boxes: list[dict], text: list[dict], others: list[dict]) -> None:
    """Put the new answer and heading boxes on the page: each answer gets its text, each evidence box the answer it lies in."""
    answers = [b for b in boxes if b["kind"] == "answer"]
    sheet_marking.read_answers(answers, text)
    evidence = []
    for e in (b for b in page.boxes if b["kind"] == "evidence"):
        x, y = e["box"][0] + e["box"][2] / 2, e["box"][1] + e["box"][3] / 2
        home = next((a["id"] for a in answers if a["box"][0] <= x <= a["box"][0] + a["box"][2]
                     and a["box"][1] <= y <= a["box"][1] + a["box"][3]), None)
        if home:
            evidence.append(e | {"answer": home})
    page.boxes = boxes + evidence + others


def _fractions(box, w: int, h: int) -> list[float] | None:
    """Clip a pixel box to the page and give x, y, width, height as fractions; None when nothing is left."""
    if not all(math.isfinite(v) for v in box):
        return None
    x0, x1 = (min(max(float(v), 0.0), w) for v in (box[0], box[2]))
    y0, y1 = (min(max(float(v), 0.0), h) for v in (box[1], box[3]))
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None
    return [round(x0 / w, 5), round(y0 / h, 5), round((x1 - x0) / w, 5), round((y1 - y0) / h, 5)]
