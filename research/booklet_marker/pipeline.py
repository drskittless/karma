"""Mark one answer booklet against a scheme, with as little teacher work as the models can safely allow.

1. Each page is rendered at 150 DPI and examiner ink is masked (karma_ml.trained, as in training).
2. The trained region detector finds the answer regions; they are put in reading order.
3. PP-OCRv5 reads each region. The question number the student wrote at its start ("7", "Q.21", "22(i)") ties it to
   a scheme question. A region with no number continues the maths answer before it; any other unnumbered region
   is shown to the teacher as unmatched, never guessed.
4. The existing markers decide: ChoiceMarker (one clear, correct letter) and MathsMarker (every step checked).
   Only their "auto" results are marks, and only for answers found by their written number. A clearly read option
   letter that the marker could not accept alone (other writing beside it, or placed by order) becomes "likely
   correct, full marks suggested" or "likely wrong, 0 suggested", which the teacher confirms with one click. Everything else is sent for verification, with the marker's reason
   and, for maths, any partial total it suggests. Nothing is ever a machine 0.
"""
from __future__ import annotations

import gc
import hashlib
import io
import re
import threading
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

from karma.automark import ChoiceMarker, LineReading, MathsMarker, ReaderUnavailable
from karma.automark.choice import CHOICE_THRESHOLD
from karma.automark.service import QuestionMarker
from karma_ml.factory import normalise_box
from karma_ml.trained import RENDER_DPI, TrainedModels, mask_examiner_ink

from .scheme import Question, key

AUTO, LIKELY_RIGHT, LIKELY_WRONG, TEACHER = "auto", "likely_right", "likely_wrong", "teacher"
_READ = re.compile(r"^option \(([A-D])\) read")
_BESIDE = "other writing beside the option letter"
ORDER_MAY_AWARD = False             # an answer placed by order alone never earns a mark without the teacher
# A question number: optional "Q"/"Que", one or two digits, an optional sub-part, then a separator or the end.
# "1650", "2c" (often a misread 20) and "1r18" are refused rather than guessed.
_LABEL = re.compile(r"^\s*(?:q(?:ues(?:tion)?)?\s*(?:no)?\s*[.:]?\s*)?(\d{1,2})(?!\d)"
                    r"(?:\s*\(\s*([a-z]|i{1,3}|iv|v|vi)\s*\)|([a-z]|i{1,3}|iv)(?![a-z0-9]))?"
                    r"(?=\s*[.)\]:-]|\s+\S|\s*$)", re.I)
_SECTION = re.compile(r"^\s*sec(?:tion)?\s*[-–:.]?\s*[a-e]\b\s*[-–:.]?\s*", re.I)   # "SEC-B 21."
_GAP = 12                                            # white px between stacked regions of one answer


@dataclass
class Region:
    page: int                                        # 1-based
    box: tuple[float, float, float, float]           # page pixels
    score: float
    png: bytes = b""
    text: str = ""
    question: str | None = None                      # scheme question id
    how: str = ""                                    # "number", "continues" or "order"


@dataclass
class Outcome:
    question: str
    max_marks: Fraction
    status: str                                      # auto, likely_wrong, teacher
    marks: Fraction | None                           # a mark only when status is auto
    suggested: Fraction | None                       # advice for the teacher, never a mark
    reason: str
    confidence: float
    pages: list[int] = field(default_factory=list)
    image: bytes = b""


class CachedReader:
    """AnswerReader over a karma_ml.hwr recogniser, built on first use; each image is read once."""

    def __init__(self, name: str, build, latex: bool) -> None:
        self.name, self._build, self.latex = name, build, latex
        self._model, self._cache, self._lock = None, {}, threading.Lock()

    def read(self, image: bytes) -> list[LineReading]:
        import cv2
        h = hashlib.sha256(image).hexdigest()
        with self._lock:
            if h in self._cache:
                return self._cache[h]
            bgr = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR)
            if bgr is None:
                raise ReaderUnavailable("image could not be decoded")
            try:
                if self._model is None:
                    self._model = self._build()
                found = self._model.read(bgr)
            except ReaderUnavailable:
                raise
            except Exception as e:                   # missing or altered model files, missing packages
                raise ReaderUnavailable(f"{self.name} unavailable: {type(e).__name__}: {e}") from e
            hh, ww = bgr.shape[:2]
            lines = [LineReading(r.text, float(r.confidence), r.min_conf, normalise_box(r.box, ww, hh), self.latex)
                     for r in found]
            self._cache[h] = lines
            return lines

    def free(self) -> None:
        with self._lock:
            self._model, self._cache = None, {}


def png(rgb: np.ndarray) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, "PNG")
    return buf.getvalue()


def stack(crops: list[np.ndarray]) -> np.ndarray:
    w = max(c.shape[1] for c in crops)
    rows = []
    for i, c in enumerate(crops):
        if i:
            rows.append(np.full((_GAP, w, 3), 255, np.uint8))
        rows.append(np.pad(c, ((0, 0), (0, w - c.shape[1]), (0, 0)), constant_values=255))
    return np.vstack(rows)


def label_of(text: str, questions: list[Question]) -> str | None:
    """Scheme question id for the number a student wrote at the start of an answer, or None."""
    m = _LABEL.match(_SECTION.sub("", text or "", count=1))
    if not m:
        return None
    by_key = {q.key: q.id for q in questions}
    kinds = {q.key: q.kind for q in questions}
    sub = (m[2] or m[3] or "").lower()
    if sub and key(m[1] + sub) in by_key:
        return by_key[key(m[1] + sub)]
    if m[3]:                                         # "2c" glued on may be a misread 20: refuse
        return None
    if m[2] and kinds.get(m[1]) != "mcq":            # "21 (b)" names a part the scheme does not have
        return None
    if m[1] not in by_key and not sub:               # "21." when the scheme has only one part, "21a"
        parts = [k for k in by_key if re.fullmatch(re.escape(m[1]) + r"[a-z]+", k)]
        if len(parts) == 1:
            return by_key[parts[0]]
    if m[1] in by_key:                               # "1 (b)": the bracket is the chosen option
        return by_key[m[1]]
    return None


def assign(regions: list[Region], questions: list[Question]) -> None:
    """Set region.question in place. Regions must be in reading order.

    1. A number written at the start ties a region to that question.
    2. An unnumbered region right after a maths answer continues it.
    Any other region stays unmatched: placing answers by their order was tried and was wrong too often (one misread
    number shifts every answer after it), so it is not done."""
    kinds = {q.id: q.kind for q in questions}
    last = None
    for r in regions:
        q = label_of(r.text, questions)
        if q:
            r.question, r.how, last = q, "number", q
        elif last and kinds[last] == "maths":
            r.question, r.how = last, "continues"
        else:
            last = None


def outcome(q: Question, result, regions: list[Region]) -> Outcome:
    """Turn a marker result into what the teacher sees. Only an "auto" result is a mark; suggestions need a click."""
    pages = sorted({r.page for r in regions})
    by_order = any(r.how == "order" for r in regions)
    where = " (matched to this question by its place in the booklet)" if by_order else ""
    if result.route == "auto" and not (by_order and not ORDER_MAY_AWARD):
        return Outcome(q.id, q.max_marks, AUTO, result.marks, None, result.reason + where, result.confidence, pages)
    if q.kind == "mcq":
        m = _READ.match(result.steps[0].evidence if result.steps else "")
        want = q.steps[0].accepted[0]
        clear = m and result.confidence >= CHOICE_THRESHOLD and (
            result.route == "auto" or result.reason.startswith(("option (", _BESIDE)))
        if clear and m[1] == want:
            note = "with other writing beside it" if result.reason.startswith(_BESIDE) else "as the scheme says"
            return Outcome(q.id, q.max_marks, LIKELY_RIGHT, None, q.max_marks,
                           f"option ({m[1]}) clearly written, {note}{where}", result.confidence, pages)
        if clear:
            return Outcome(q.id, q.max_marks, LIKELY_WRONG, None, Fraction(0),
                           f"option ({m[1]}) clearly written; the scheme says ({want}){where}", result.confidence, pages)
    return Outcome(q.id, q.max_marks, TEACHER, None, result.marks, result.reason + where, result.confidence, pages)


def render(pdf: bytes):
    """Upright-as-stored RGB pages at the training resolution, one at a time."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    try:
        for i in range(len(doc)):
            yield np.asarray(doc[i].render(scale=RENDER_DPI / 72).to_pil().convert("RGB"))
    finally:
        doc.close()


class BookletMarker:
    """Holds the models for one job; mark() runs one booklet. Not thread-safe: one booklet at a time."""

    def __init__(self, models: TrainedModels, threads: int = 6, readers=None) -> None:
        self.models, self.threads = models, threads
        if readers is None:
            from karma_ml.hwr.recognizers import RECOGNISERS
            readers = (CachedReader("pp-ocrv5", lambda: RECOGNISERS["ppocr"](threads=threads), False),
                       CachedReader("texteller", lambda: RECOGNISERS["texteller"](threads=threads), True))
        self.text, self.maths = readers
        self.marker = QuestionMarker(MathsMarker(self.maths, suggest=True), ChoiceMarker(self.text))
        self._regions = None

    def find_regions(self, pdf: bytes, progress=lambda msg: None) -> list[Region]:
        if self._regions is None:
            self._regions = self.models.load("region")
        out = []
        for pno, rgb in enumerate(render(pdf), 1):
            progress(f"finding answers on page {pno}")
            page = mask_examiner_ink(rgb)
            h, w = page.shape[:2]
            for f in self._regions.find(rgb):
                x0, y0, x1, y1 = (int(round(v)) for v in f.box)
                x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
                if x1 - x0 < 16 or y1 - y0 < 16:
                    continue
                out.append(Region(pno, (x0, y0, x1, y1), f.score, png(page[y0:y1, x0:x1])))
        return out

    def mark(self, pdf: bytes, questions: list[Question], progress=lambda msg: None):
        regions = self.find_regions(pdf, progress)
        for i, r in enumerate(regions, 1):
            progress(f"reading answer {i} of {len(regions)}")
            try:
                lines = self.text.read(r.png)
            except ReaderUnavailable:
                lines = []
            r.text = " ".join(l.text for l in lines[:2])
        assign(regions, questions)
        out = []
        for i, q in enumerate(questions, 1):
            progress(f"marking question {q.id} ({i} of {len(questions)})")
            mine = [r for r in regions if r.question == q.id]
            if not mine:
                out.append(Outcome(q.id, q.max_marks, TEACHER, None, None,
                                   "no answer with this question number was found: the teacher checks the booklet",
                                   0.0, []))
                continue
            from PIL import Image
            crops = [np.asarray(Image.open(io.BytesIO(r.png)).convert("RGB")) for r in mine]
            image = mine[0].png if len(mine) == 1 else png(stack(crops))
            o = outcome(q, self.marker.mark(q.request(image)), mine)
            o.image = image
            out.append(o)
        unmatched = [r for r in regions if r.question is None]
        return out, unmatched

    def free(self) -> None:
        self._regions = None
        for r in (self.text, self.maths):
            r.free()
        gc.collect()
