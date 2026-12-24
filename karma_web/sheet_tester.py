"""Answer Sheet Tester (trial, KARMA_SHEET_TESTER=on): one uploaded sheet per user and the boxes found on it.

Nothing here touches exams, booklets, marks, the database or the audit log, and nothing read from a sheet is logged.
Pages live in <app_dir>/sheet_tester until "Clear all", a new upload or a restart. One job runs at a time, on one
long-lived thread, holding one model at a time.

The trained models are reached only through `Models`. Their loader (checksums, examiner-ink masking and the 12 px
padding used in training) belongs in karma_ml/trained (issue #63); until it is connected, NotConnected names the
models as missing.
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
from typing import Protocol

from karma_web import pdfs

DPI = 150                                  # the models were trained on pages rendered at 150 DPI
PHOTO_LONG_SIDE = round(11.69 * DPI)       # a photo has no true DPI: shrink it to the size of an A4 page
MODEL_NAMES = {"region": "Answer finder", "evidence": "Evidence finder"}


class ModelProblem(RuntimeError):
    """A trained model is missing or failed its check. The text is shown on the page."""


class TesterBusy(ValueError):
    """A job is running (409)."""


@dataclass(frozen=True)
class Found:
    box: tuple[float, float, float, float]          # x0, y0, x1, y1 in page pixels
    score: float                                    # the model's own score, not an accuracy
    parent: int | None = None                       # evidence only: index of the answer region it lies in


class Finder(Protocol):
    def find(self, rgb, regions: list[tuple] | None = None) -> list[Found]:
        """rgb: upright page, HxWx3 uint8. regions: answer boxes (page pixels) for the evidence model, else None."""


class Models(Protocol):
    def problem(self, kind: str) -> str: ...        # "" when usable, else the reason; must be cheap
    def load(self, kind: str) -> Finder: ...        # raises ModelProblem


class NotConnected:
    def problem(self, kind: str) -> str:
        return "this version of KARMA cannot load it yet"

    def load(self, kind: str) -> Finder:
        raise ModelProblem(self.problem(kind))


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
    def __init__(self, folder: Path, models: Models | None = None) -> None:
        self.folder, self.models = folder, models or NotConnected()
        self._lock = threading.RLock()              # guards _sheets, page files and the running job
        self._sheets: dict[int, Sheet] = {}
        self._running: Sheet | None = None          # stays set until the worker has really stopped
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None

    # ---- requests -------------------------------------------------------------------------------------------
    def view(self, user: int) -> dict:
        with self._lock:
            sheet = self._sheets.get(user)
            return {"models": [{"name": name, "problem": self.models.problem(kind)}
                               for kind, name in MODEL_NAMES.items()],
                    "busy": self._running is not None, "sheet": sheet and self._sheet_view(sheet)}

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
                self.clear(user)
                self._sheets[user] = Sheet(folder, pages)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise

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

    def run(self, user: int) -> None:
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
            sheet.status, sheet.message, sheet.problems = "running", "Starting", []
            sheet.done, sheet.total = 0, 2 * len(sheet.pages)
            sheet.cancel.clear()
            self._running = sheet
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._serve, name="karma-sheet-tester", daemon=True)
                self._thread.start()
            self._jobs.put(sheet)

    def cancel(self, user: int) -> None:
        with self._lock:
            sheet = self._sheets.get(user)
            if sheet is not None:
                sheet.cancel.set()

    def clear(self, user: int) -> None:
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
            sheet = self._jobs.get()
            try:
                self._check(sheet)
                status, message = ("cancelled", "Cancelled") if sheet.cancel.is_set() else ("done", "Finished")
            except ModelProblem as e:
                status, message = "failed", str(e)
            except Exception as e:                  # the type only: a message could carry text from the sheet
                status, message = "failed", f"The check stopped because of an error ({type(e).__name__})"
            with self._lock:
                sheet.status, sheet.message = status, message
                self._running = None
            sheet = None

    def _check(self, sheet: Sheet) -> None:
        for kind in ("region", "evidence"):         # one model in memory at a time
            if sheet.cancel.is_set():
                return
            sheet.message = f"Loading: {MODEL_NAMES[kind]}"
            try:
                model = self.models.load(kind)
            except ModelProblem as e:
                text = f"{MODEL_NAMES[kind]} is missing: {e}"
                if kind == "region":
                    raise ModelProblem(text) from None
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
            sheet.done = sheet.total

    def _pixels(self, sheet: Sheet, page: Page):
        import numpy as np
        from PIL import Image
        with self._lock:                            # "Clear all" deletes the files under this lock
            if sheet.cancel.is_set():
                return None
            with Image.open(page.path) as img:
                return np.asarray(img.convert("RGB"))

    def _store(self, sheet: Sheet, page: Page, kind: str, model: Finder, rgb) -> None:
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


def _fractions(box, w: int, h: int) -> list[float] | None:
    """Clip a pixel box to the page and give x, y, width, height as fractions; None when nothing is left."""
    if not all(math.isfinite(v) for v in box):
        return None
    x0, x1 = (min(max(float(v), 0.0), w) for v in (box[0], box[2]))
    y0, y1 = (min(max(float(v), 0.0), h) for v in (box[1], box[3]))
    if x1 - x0 < 1 or y1 - y0 < 1:
        return None
    return [round(x0 / w, 5), round(y0 / h, 5), round((x1 - x0) / w, 5), round((y1 - y0) / h, 5)]
