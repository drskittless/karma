"""Document processing for uploaded PDFs (M04 capture, M07/M08 reading, M10 question mapping, M23 durable jobs).

For each page of an uploaded document:
1. use the page image (booklets: the capture page revision; reference PDFs: rendered here)
2. printed text: the PDF text layer when the page has one
3. otherwise the configured reading model (PP-OCRv5 by default, D20). For answer booklets the page orientation is
   chosen by reading at 0/90/270 degrees and keeping the angle with the highest mean model confidence; pages with
   too little text to decide take the booklet's majority angle (D23). The rotated image is a derived working copy;
   the original PDF and render are kept unchanged.
4. question-number candidates ("markers") on booklet pages, used only to *suggest* answer regions.

Not run: the page-layout detector (M07). It was trained on DocLayNet printed documents (0.175 mAP there) and has not
been validated on answer booklets, so its boxes would be unverified; this is reported in each document's message.

Every reading is a raw, unconfirmed machine reading. Nothing here produces a mark. If the model is unavailable the
page is stored with text_source 'none' and the examiner transcribes manually. A busy or timed-out model is temporary:
pages still needing OCR are not stored, the document is 'failed', and processing it again reads them (jobs.py
retries automatically, MAX_ATTEMPTS in total).

The durable queue is in jobs.py. Pages are committed one by one so interrupted work can resume.
"""
from __future__ import annotations

import io
import re
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from karma_web import pdfs, reading, storage
from karma_web.db import Booklet, Document, DocumentJob, DocumentPage
from karma_web.jobs import Jobs as Jobs, enqueue

KINDS = ("answer_booklet", "question_paper", "answer_key")
ANGLES = (0, 90, 270)
MIN_LINES_TO_DECIDE = 3                    # fewer lines than this at every angle: use the booklet majority angle
MIN_TEXT_LAYER_CHARS = 20
JOB_WAIT_S = 600.0                         # total inference deadline per background call
MATHS_MAX_ATTEMPTS = 3
MATHS_MAX_READS = 3                        # reads of one page in one run, however often it is turned
MATHS_COVER_TOL = 0.005                    # page fraction: rounding between a text line and its maths line
LAYOUT_NOTE = ("layout detector not run: trained on printed documents (DocLayNet), not validated on answer "
               "booklets; answer regions are drawn or accepted by the examiner")


# ---------------------------------------------------------------------------------------------------------------
def register(s: Session, root, *, kind: str, exam_id: int, data: bytes, filename: str, pages: int, actor: str,
             log, booklet_pk: int | None = None) -> Document:
    """Store the original PDF and register its document. Call inside `audited`."""
    assert kind in KINDS
    sha = storage.put(s, root, data, "application/pdf", filename)
    if kind != "answer_booklet":                            # one current question paper / answer key per exam
        for old in s.scalars(select(Document).where(Document.exam_id == exam_id, Document.kind == kind,
                                                    Document.superseded.is_(False))).all():
            old.superseded = True
    d = Document(doc_id=uuid.uuid4().hex, kind=kind, exam_id=exam_id, booklet_pk=booklet_pk, sha256=sha,
                 filename=(filename or "")[:256], size=len(data), pages=pages, uploaded_by=actor)
    if kind == "answer_booklet":
        d.status, d.message = "failed", "booklet upload incomplete"  # queued with the final page_add command
    s.add(d)
    s.flush()
    if kind != "answer_booklet":
        enqueue(s, d)
    log.append(actor, "document_uploaded", doc_id=d.doc_id, kind=kind, exam_id=exam_id, sha256=sha, pages=pages,
               size=len(data))
    return d


def current_document(s: Session, exam_id: int, kind: str) -> Document | None:
    return s.scalars(select(Document).where(Document.exam_id == exam_id, Document.kind == kind,
                                            Document.superseded.is_(False)).order_by(Document.id.desc())).first()


def booklet_document(s: Session, booklet_pk: int) -> Document | None:
    return s.scalars(select(Document).where(Document.booklet_pk == booklet_pk).order_by(Document.id.desc())).first()


def being_read(s: Session, booklet_pk: int) -> bool:
    """Whether the booklet's document is waiting or being read: it then has a job row."""
    d = booklet_document(s, booklet_pk)
    return d is not None and s.scalar(select(DocumentJob.document_id).where(DocumentJob.document_id == d.id)) is not None


def page_views(s: Session, booklet_pk: int) -> dict[tuple[int, int], DocumentPage]:
    d = booklet_document(s, booklet_pk)
    if d is None:
        return {}
    return {(p.page_no, p.revision): p
            for p in s.scalars(select(DocumentPage).where(DocumentPage.document_id == d.id)).all()}


# ---------------------------------------------------------------------------------------------------------------
# Question number at the start of a line: "Q30", "Ques 30", "Question No. 30", "Ans30", "Ans. 30", "A30", or a bare
# "30." / "30)". OCR often reads the "s" of "Ans" as 8 or 5 ("An830." = "Ans30."), so those are accepted in the prefix.
_QMARK = re.compile(r"^\s*(?:(Q|Ques|Question|Ans|An[s85]|A)\s*(?:No)?\s*[.:-]?\s*)?(\d{1,2})\s*(?:[.):-]|\s|$)(.*)$", re.I)
_LABEL = re.compile(r"question\s*number|space\s*for\s*writing", re.I)


def find_markers(lines: list[dict], page_no: int | None = None) -> list[dict]:
    """Question-number candidates written in the answer sheet's question-number column (left side).

    CBSE sheets print "Space for writing Question Number" above that column: when the label is read, a candidate must
    start inside the label's column and below it (the printed page number sits above it, so it is never a question
    number). Without the label: left 30% of the page, and a bare number equal to the page number in the top 10% is
    ignored. Candidates only; a teacher accepts or dismisses every suggestion built from them."""
    labels = [ln["box"] for ln in lines if _LABEL.search(ln["text"])]
    if labels:
        x0 = min(b[0] for b in labels) - 0.03
        x1 = max(b[0] + b[2] for b in labels) + 0.03
        top = max(b[1] + b[3] for b in labels)
    out = []
    for ln in lines:
        x, y, w, h = ln["box"]
        m = _QMARK.match(ln["text"])
        if not m:
            continue
        if labels:
            if not (x0 <= x <= x1) or y < top - 0.005:
                continue
        elif x > 0.3:
            continue
        explicit, rest = bool(m.group(1)), m.group(3).strip()
        num = int(m.group(2))
        if not explicit and page_no is not None and num == page_no and y < 0.1:
            continue                                        # printed page number
        if explicit or len(rest) == 0 or ln["text"].strip()[len(m.group(2)):][:1] in (".", ")"):
            out.append({"number": num, "y": round(y, 4), "text": ln["text"][:120],
                        "confidence": ln.get("confidence")})
    return out


def answer_areas(pages: list, views: dict, qids: set[str]) -> list[dict]:
    """Answer areas from question numbers, in page order. An answer runs from its number to the next number (or the
    page bottom); a page whose top has no number continues the last question seen (`continued`=True), e.g. Q30 on
    page 23 carries on to page 24. Pages with no reading at all are skipped. If the sheet has 3+ labelled numbers
    ("Ans 30", "Q30"), bare numbers are ignored for that sheet."""
    out, last = [], None
    pages = sorted(pages, key=lambda p: p.page_no)
    # a student who labels answers "Ans 30" / "Q30" consistently: a bare number in the column is working, not a label
    labelled = sum(1 for p in pages for m in (getattr(views.get((p.page_no, p.revision)), "markers", None) or [])
                   if not m["text"].lstrip()[:1].isdigit())
    for p in pages:
        v = views.get((p.page_no, p.revision))
        if v is None:
            continue
        # every question number read bounds an answer (also those not in the scheme); areas only for scheme questions
        ms = sorted((m for m in (v.markers or []) if not (labelled >= 3 and m["text"].lstrip()[:1].isdigit())),
                    key=lambda m: m["y"])
        first_y = ms[0]["y"] if ms else 0.985
        # below the printed header (page number, "Space for writing Question Number" label)
        top = max([ln["box"][1] + ln["box"][3] for ln in (v.lines or []) if _LABEL.search(ln["text"])] or [0.04])
        if last in qids and first_y - 0.005 - top >= 0.03 and any(
                top <= ln["box"][1] < first_y - 0.005 for ln in (v.lines or []) if not _LABEL.search(ln["text"])):
            out.append({"page_no": p.page_no, "revision": p.revision, "question_id": last, "continued": True,
                        "y0": top, "y1": first_y - 0.005, "evidence": f"continues {last} from an earlier page"})
        for i, m in enumerate(ms):
            y0 = max(0.0, m["y"] - 0.01)
            y1 = ms[i + 1]["y"] - 0.005 if i + 1 < len(ms) else 0.985
            last = f"Q{m['number']}"
            if last in qids and y1 - y0 >= 0.03:
                out.append({"page_no": p.page_no, "revision": p.revision, "question_id": last, "continued": False,
                            "y0": y0, "y1": y1, "evidence": m["text"]})
    for a in out:
        a["box"] = [0.02, round(a["y0"], 4), 0.96, round(a["y1"] - a["y0"], 4)]
        v = views[(a["page_no"], a["revision"])]
        a["lines"] = [ln for ln in (v.lines or []) if a["y0"] <= ln["box"][1] + ln["box"][3] / 2 <= a["y1"]]
        ml = getattr(v, "maths_lines", None)                # None = maths reader not run on this page
        a["maths_lines"] = None if ml is None else [
            ln for ln in ml if a["y0"] <= ln["box"][1] + ln["box"][3] / 2 <= a["y1"]]
        # a line was lost, or a maths read was tried and did not finish (no line lost and no attempt = never tried)
        a["maths_incomplete"] = bool(getattr(v, "maths_incomplete", False)
                                     or ml is None and getattr(v, "maths_attempts", 0))
    return out


def _decode(png: bytes):
    import cv2
    import numpy as np
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)


def _rotate(img, angle: int):
    import cv2
    return img if angle == 0 else cv2.rotate(img, {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180,
                                                   270: cv2.ROTATE_90_COUNTERCLOCKWISE}[angle])


def _png(img) -> bytes:
    import cv2
    ok, buf = cv2.imencode(".png", img)
    return buf.tobytes()


def page_quality(png: bytes) -> dict:
    """Cheap scan checks on the original page image: sharpness (variance of the Laplacian) and the share of dark
    pixels in a 1.5% border strip (writing cut off at the edge). Flags are prompts to check, not verdicts."""
    import cv2
    import numpy as np
    g = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    if g is None:
        return {"flags": ["unreadable image"]}
    h, w = g.shape
    b = max(2, int(min(h, w) * 0.015))
    dark = g < 110
    edge = np.concatenate([dark[:b].ravel(), dark[-b:].ravel(), dark[:, :b].ravel(), dark[:, -b:].ravel()])
    q = {"sharpness": round(float(cv2.Laplacian(g, cv2.CV_64F).var()), 1),
         "edge_ink": round(float(edge.mean()), 4), "flags": []}
    if q["edge_ink"] > 0.08:
        q["flags"].append("check edges: content may be clipped")
    return q


def flag_blur(rows) -> None:
    """Mark pages much less sharp than the booklet's median page (relative, so scanner DPI does not matter)."""
    vals = sorted(r.quality.get("sharpness", 0) for r in rows if r.quality and "sharpness" in r.quality)
    if len(vals) < 3:
        return
    med = vals[len(vals) // 2]
    for r in rows:
        q = dict(r.quality or {})
        flags = [f for f in q.get("flags", []) if not f.startswith("check focus")]
        if "sharpness" in q and med > 0 and q["sharpness"] < 0.35 * med:
            flags.append("check focus: much less sharp than the other pages")
        q["flags"] = flags
        r.quality = q


def auto_score(s: Session, booklet_pk: int, unread=None) -> dict | bool | None:
    """Machine draft scores for teacher snippet review, when the exam allows AI suggestions and has an active scheme.
    A scoring failure is recorded and never blocks capture or manual marking. When `unread()`, asked in the scoring
    transaction, says a page still needs the maths reader, nothing is scored and False is returned."""
    from karma_web import autoscore, schemes_io
    from karma_web.db import Exam
    from karma_web.state import audited, load
    b = s.get(Booklet, booklet_pk)
    try:
        with audited(s) as log:
            if unread is not None and unread():
                return False
            e = s.get(Exam, b.exam_id, populate_existing=True)
            row = autoscore.active_scheme(s, b.exam_id)
            if not e.ai_suggestions or row is None:
                return None
            scheme = schemes_io.load(row.doc, row.author, row.status, row.reviewer, row.signer, row.fingerprint)
            st = load(s, b)
            return autoscore.score_booklet(s, log, b, st.capture.current(), row, scheme,
                                           set(st.ws.marks) if st.ws else set())
    except Exception as ex:                                    # manual marking stays available
        s.rollback()
        with audited(s) as log:
            log.append("system", "machine_scoring_failed", booklet_id=b.booklet_id, error=f"{type(ex).__name__}: {ex}"[:500])
        return None


def shown_sha(page, view: DocumentPage | None) -> str:
    """The image the screens show for a page revision: the oriented working copy, or the scan while unprocessed."""
    return view.view_sha if view else page.image_ref.removeprefix("file:")


def rotate_view(s: Session, settings, row: DocumentPage, degrees: int, actor: str) -> None:
    """Rotate the working copy clockwise by `degrees` (90/180/270). The original render is never changed; line
    boxes and question-number markers are transformed into the new frame."""
    png, _ = storage.read(s, row.view_sha)
    img = _rotate(_decode(png), degrees)
    total = (row.rotation + degrees) % 360
    row.view_sha = row.image_sha if total == 0 else storage.put(
        s, settings.storage_dir, _png(img), "image/png", f"oriented_{row.image_sha[:12]}_r{total}.png")
    def tf(box):
        x, y, w, h = box
        return {90: [1 - y - h, x, h, w], 180: [1 - x - w, 1 - y - h, w, h], 270: [y, 1 - x - w, h, w]}[degrees]
    row.lines = [{**ln, "box": [round(v, 4) for v in tf(ln["box"])]} for ln in (row.lines or [])]
    row.maths_lines = None                       # read at the old angle: re-read on the next processing run
    row.maths_attempts, row.maths_incomplete = 0, False
    row.markers = find_markers(row.lines, row.page_no)
    row.rotation, row.rotation_basis = total, f"manual by {actor}"


def _lines(readings, W: int, H: int) -> list[dict]:
    return [{"text": r.text, "confidence": round(float(r.confidence), 4),
             "box": [round(r.box[0] / W, 4), round(r.box[1] / H, 4), round((r.box[2] - r.box[0]) / W, 4),
                     round((r.box[3] - r.box[1]) / H, 4)]} for r in readings]


def _read(model, img, key: str = ""):
    """One model call through reading's per-model lock (shared with interactive region readings)."""
    return reading.run_inference(key, model.read, img, timeout=JOB_WAIT_S)


def _read_all_angles(model, img, key: str = "") -> dict[int, tuple[float, list, object]]:
    out = {}
    for a in ANGLES:
        im = _rotate(img, a)
        r = _read(model, im, key)
        txt = [x for x in r if x.text.strip()]             # blank detector boxes carry no orientation evidence
        conf = sum(x.confidence for x in txt) / len(txt) if txt else 0.0
        out[a] = (conf, r, im)
    return out


# ---------------------------------------------------------------------------------------------------------------
def process_document(Sessions, settings, doc_pk: int) -> None:
    """Process every page that has no DocumentPage row yet. Safe to call again (resumes; idempotent per page)."""
    from karma_web.state import audited, begin_write, load
    with Sessions() as s:
        d = s.get(Document, doc_pk)
        if d is None or d.status == "processed" and not _missing_pages(s, d, settings):
            return
        d.status, d.message = "processing", ""
        s.commit()
        try:
            data, _ = storage.read(s, d.sha256)
            texts = pdfs.page_texts(data)
            if d.kind == "answer_booklet":
                st = load(s, s.get(Booklet, d.booklet_pk))
                if sum(p.revision == 1 for p in st.capture.history) < d.pages:
                    raise ValueError("booklet upload incomplete")
                todo = [(p.page_no, p.revision, p.image_ref.removeprefix("file:")) for p in st.capture.current()]
            else:
                pngs = pdfs.render_pages(data, settings.render_dpi)
                begin_write(s)
                todo = []
                for i, png in enumerate(pngs, 1):
                    todo.append((i, 1, storage.put(s, settings.storage_dir, png, "image/png",
                                                   f"{d.kind}_{d.doc_id[:8]}_p{i}.png")))
                s.commit()
            done = {(p.page_no, p.revision) for p in s.scalars(
                select(DocumentPage).where(DocumentPage.document_id == d.id)).all()}
            temporary = None                                   # busy / timed out: leave OCR pages for a later run
            try:
                model, model_err = _model(settings)
            except (reading.ReadingBusy, reading.ReadingTimedOut) as ex:
                model, model_err, temporary = None, "", ex
            skipped = False
            undecided = []                                     # booklet pages too sparse to choose an angle
            counts = Counter()
            for page_no, rev, sha in todo:
                if (page_no, rev) in done:
                    continue
                t0 = time.perf_counter()
                layer = texts[page_no - 1] if rev == 1 and page_no - 1 < len(texts) else ""
                row = DocumentPage(document_id=d.id, page_no=page_no, revision=rev, image_sha=sha, view_sha=sha,
                                   rotation=0, text_source="none", text="", lines=[], markers=[])
                if len(layer.strip()) >= MIN_TEXT_LAYER_CHARS:
                    row.text_source, row.text, row.rotation_basis = "pdf_text", layer, "pdf"
                    counts["pdf_text"] += 1
                elif temporary:
                    skipped = True
                    continue
                elif model is not None and not model_err:
                    png, _ = storage.read(s, sha)
                    img = _decode(png)
                    try:
                        if d.kind == "answer_booklet":
                            res = _read_all_angles(model, img, settings.hwr_model)
                            best = max(res, key=lambda a: res[a][0])
                            if max(len(v[1]) for v in res.values()) < MIN_LINES_TO_DECIDE:
                                undecided.append((page_no, rev, sha, res))
                                continue
                            _fill(s, settings, row, best, res[best], model, f"best of {len(ANGLES)} angles")
                        else:
                            r = _read(model, img, settings.hwr_model)
                            row.lines = _lines(r, img.shape[1], img.shape[0])
                            row.text = _text(r)
                            row.text_source, row.rotation_basis = f"model:{model.name}", "as scanned"
                    except (reading.ReadingBusy, reading.ReadingTimedOut) as ex:
                        temporary, skipped = ex, True
                        continue
                    except reading.ReadingUnavailable as ex:
                        model_err = str(ex)
                        counts["none"] += 1
                    else:
                        counts["model"] += 1
                else:
                    counts["none"] += 1
                if d.kind == "answer_booklet":
                    row.markers = find_markers(row.lines, row.page_no)
                    row.quality = page_quality(storage.read(s, sha)[0])
                row.seconds = round(time.perf_counter() - t0, 3)
                s.add(row)
                d.pages_done = len(done) + 1
                done.add((page_no, rev))
                s.commit()
            if skipped:
                raise temporary                                 # 'failed', so the missing pages can be re-run
            if undecided:                                       # majority angle of the decided pages
                angles = Counter(p.rotation for p in s.scalars(select(DocumentPage).where(
                    DocumentPage.document_id == d.id, DocumentPage.rotation_basis.like("best%"))).all())
                maj = angles.most_common(1)[0][0] if angles else 0
                for page_no, rev, sha, res in undecided:
                    row = DocumentPage(document_id=d.id, page_no=page_no, revision=rev, image_sha=sha, view_sha=sha,
                                       text_source="none", lines=[], markers=[])
                    _fill(s, settings, row, maj, res[maj], model, "booklet majority (too little text on page)")
                    row.markers = find_markers(row.lines, row.page_no)
                    row.quality = page_quality(storage.read(s, sha)[0])
                    s.add(row)
                    done.add((page_no, rev))
                    counts["model"] += 1
                    d.pages_done = len(done)
                    s.commit()                              # per page, so API writes are not kept waiting
            if d.kind == "answer_booklet":
                flag_blur(s.scalars(select(DocumentPage).where(DocumentPage.document_id == d.id)).all())
                s.commit()
            maths_note = ""                                      # maths reader stage (maths-routed exams only)
            if d.kind == "answer_booklet":
                keys, run = [(p, r) for p, r, _ in todo], _MathsRun()
                maths_note = _maths_pass(s, settings, d, keys, run)
                # a page turned since then is read before the booklet is scored
                while auto_score(s, d.booklet_pk, lambda: _maths_due(s, settings, d, keys, run)[1]) is False:
                    maths_note = _maths_pass(s, settings, d, keys, run)
            d = s.get(Document, doc_pk)
            notes = []
            if counts["pdf_text"]:
                notes.append(f"PDF text layer on {counts['pdf_text']} page(s)")
            if counts["model"]:
                notes.append(f"{model.name} raw reading on {counts['model']} page(s) — unconfirmed, examiner checks")
            if counts["none"]:
                notes.append(f"no reading on {counts['none']} page(s): {model_err or 'no text found'}; "
                             "use manual transcription")
            if maths_note:
                notes.append(maths_note)
            notes.append(LAYOUT_NOTE)
            with audited(s) as log:
                d.status, d.message = "processed", "; ".join(notes)
                d.pages_done = len(done)
                d.processed_at = datetime.now(timezone.utc)
                log.append("system", "document_processed", doc_id=d.doc_id, kind=d.kind, pages=d.pages_done,
                           pdf_text=counts["pdf_text"], model_read=counts["model"], unread=counts["none"],
                           model=model.name if model else None)
        except Exception as e:                                 # report, never pretend success
            s.rollback()
            d = s.get(Document, doc_pk)
            if d is None:                                      # deleted while processing (exam deleted)
                return
            d.status, d.message = "failed", f"{type(e).__name__}: {e}"[:2000]
            s.commit()


def _fill(s, settings, row, angle, res, model, basis):
    conf, readings, im = res
    row.rotation, row.rotation_basis = angle, basis
    if angle:
        from karma_web.state import begin_write
        png = _png(im)
        begin_write(s)
        row.view_sha = storage.put(s, settings.storage_dir, png, "image/png",
                                   f"oriented_{row.image_sha[:12]}_r{angle}.png")
    row.lines = _lines(readings, im.shape[1], im.shape[0])
    row.text = _text(readings)
    row.text_source = f"model:{model.name}"


def content_boxes(v: DocumentPage, spans=None) -> list[list[float]]:
    """Answer-content line boxes (page fractions) on one oriented page, from its stored PP-OCR lines: below the
    printed header, right of the question-number column (a line that starts in the column is clipped to the column's
    right edge, or past the question number when the column label was not read), inside `spans` [(y0, y1)] when
    given. The column label and the header are never answer content."""
    lines = v.lines or []
    labels = [ln["box"] for ln in lines if _LABEL.search(ln["text"])]
    top = max([b[1] + b[3] for b in labels] or [0.04])
    col = max(b[0] + b[2] for b in labels) if labels else None
    marks = {(m["text"], m["y"]) for m in (v.markers or [])}
    out = []
    for ln in lines:
        x, y, w, h = ln["box"]
        cy = y + h / 2
        if _LABEL.search(ln["text"]) or cy <= top or (spans is not None and not any(a <= cy <= b for a, b in spans)):
            continue
        x1 = x + w
        if col is not None:
            x = max(x, col)
        elif (ln["text"][:120], round(y, 4)) in marks:            # "22) 2x = 8": skip the question number
            m = _QMARK.match(ln["text"])
            n = len(ln["text"]) - len(m.group(3)) if m else 0
            x = x + w * n / max(1, len(ln["text"]))
        if x1 - x >= 0.01:
            out.append([x, y, x1 - x, h])
    return out


def _maths_model(settings):
    """(model, registry name) for the maths reader; raises reading.ReadingUnavailable when off or missing."""
    return reading.maths_model(settings), settings.maths_model


def _maths_pending(row: DocumentPage) -> bool:
    return row.maths_lines is None and row.maths_attempts < MATHS_MAX_ATTEMPTS


def _read_maths_crops(model, key, img, boxes, name):
    from karma.scoring.latex import try_linear

    readings, failures, unavailable = [], [], None              # unavailable: the ReadingUnavailable that stopped us
    try:
        readings = reading.run_inference(key, model.read_lines, img, boxes, timeout=JOB_WAIT_S)
    except reading.ReadingUnavailable as ex:
        return [], [{"error": _maths_error(ex)}], ex
    except Exception as ex:
        if len(boxes) == 1:
            failures.append({"box_px": boxes[0], "error": _maths_error(ex)})
        else:
            for box in boxes:
                try:
                    readings.extend(reading.run_inference(key, model.read_lines, img, [box], timeout=JOB_WAIT_S))
                except Exception as crop_ex:
                    failures.append({"box_px": box, "error": _maths_error(crop_ex)})
                    if isinstance(crop_ex, reading.ReadingUnavailable):
                        unavailable = crop_ex
                        failures.append({"error": _maths_error(ex)})      # also why the whole page failed before
                        break

    h, w = img.shape[:2]
    out = []
    for r in readings:
        try:
            x0, y0, x1, y1 = r.box
            out.append({"latex": r.text, "text": try_linear(r.text),
                        "confidence": round(float(r.confidence), 4),
                        "min_conf": None if r.min_conf is None else round(float(r.min_conf), 4),
                        "box": [round(x0 / w, 4), round(y0 / h, 4), round((x1 - x0) / w, 4),
                                round((y1 - y0) / h, 4)], "model": name})
        except Exception as ex:
            failures.append({"error": _maths_error(ex)})
    return out, failures, unavailable


def _maths_error(ex: Exception) -> str:
    return f"{type(ex).__name__}: {ex}"[:500]


@dataclass
class _MathsRun:
    """What one processing run remembers between maths passes."""
    reads: Counter = field(default_factory=Counter)             # page -> reads started
    settled: dict = field(default_factory=dict)                 # page -> _maths_state as this run left it
    seen: set = field(default_factory=set)
    unavailable: Exception | None = None                        # the ReadingUnavailable that stopped the reader
    err: str = ""


def _maths_state(row: DocumentPage) -> tuple:
    """What a turn changes. Two turns restore the image and leave no attempts, but still clear the reading."""
    return row.view_sha, row.maths_attempts, row.maths_lines is None, row.maths_incomplete


def _covered(row: DocumentPage, boxes: list, spans=None) -> bool:
    """Is every answer line under a stored maths line of its own answer? With `spans` [(y0, y1)] of the answers on the
    page, a maths line belongs to an answer by its centre (as in answer_areas), so a tall box of the next answer does
    not count. A line goes uncovered after a page turn (of this page, or of an earlier one the answer continues from),
    or when it is merged into a box of another answer."""
    tol, got = MATHS_COVER_TOL, [ln["box"] for ln in row.maths_lines]
    for bx, by, bw, bh in boxes:
        cx, cy = bx + bw / 2, by + bh / 2
        over = [y + h / 2 for x, y, w, h in got
                if x - tol <= cx <= x + w + tol and y - tol <= cy <= y + h + tol]
        mine = [(a, b) for a, b in spans or [] if a <= cy <= b] or [(0, 1)]   # two where answers meet
        if not all(any(a - tol <= m <= b + tol for m in over) for a, b in mine):
            return False
    return True


def _maths_due(s: Session, settings, d: Document, keys: list[tuple[int, int]], run: _MathsRun) -> tuple[list, list]:
    """(pages of `keys`, those to read now with their answer line boxes), from fresh rows: a page can be turned or
    rescanned at any time. A page is due while unread, or when its complete reading misses a line the answer now has.
    Both lists are empty for an exam the maths reader does not read. Call under the write lock."""
    from karma_web import autoscore
    from karma_web.state import load

    st = load(s, s.get(Booklet, d.booklet_pk))
    if st.exam.reader_kind() != "maths" or not settings.maths_model:
        return [], []
    views = {(p.page_no, p.revision): p for p in s.scalars(
        select(DocumentPage).where(DocumentPage.document_id == d.id).execution_options(populate_existing=True)).all()}
    current = [k for k in ((p.page_no, p.revision) for p in st.capture.current()) if k in views]
    sc = autoscore.active_scheme(s, st.exam.id)
    spans = None
    if sc is not None:
        spans = {}
        qids = {q["id"] for q in (sc.doc or {}).get("questions", [])}
        for a in answer_areas([views[k] for k in current], views, qids):
            spans.setdefault((a["page_no"], a["revision"]), []).append((a["y0"], a["y1"]))
    rows, due = [], []
    for k in keys:
        if k not in current:
            continue
        row = views[k]
        rows.append(row)
        page_spans = None if spans is None else spans.get(k, [])
        boxes = content_boxes(row, page_spans)
        if row.maths_lines is None:
            unread = _maths_pending(row) and run.settled.get(k) != _maths_state(row)
        else:
            unread = not row.maths_incomplete and not _covered(row, boxes, page_spans)
        if unread:
            due.append((row, boxes))
    return rows, due


def _maths_pass(s: Session, settings, d: Document, keys: list[tuple[int, int]], run: _MathsRun | None = None) -> str:
    """Read pages until none is due, choosing the next one from fresh rows each time. Persist each page attempt before
    inference and keep usable readings from a partial failure, marking the page maths_incomplete. A busy or missing
    model, or a load that times out, gives the attempt back; a page cut short stays pending until its last attempt.
    A page that fails is tried once in a run unless it is turned; one turned too often goes to the teacher."""
    from karma_ml.hwr.recognizers import _merge_lines, _union
    from karma_web.state import WRITE_LOCK, audited, begin_write, load

    run = run or _MathsRun()
    b = s.get(Booklet, d.booklet_pk)
    t0, done, picked = time.perf_counter(), 0, False
    key = name = settings.maths_model
    model = None

    while True:
        with WRITE_LOCK:
            begin_write(s)
            rows, due = _maths_due(s, settings, d, keys, run)
            if not due:
                s.commit()
                break
            row, boxes = due[0]
            page, picked = (row.page_no, row.revision), True
            run.seen.add(page)
            total = len(run.seen | {(r.page_no, r.revision) for r, _ in due})
            if not boxes:
                row.maths_lines, row.maths_attempts, row.maths_incomplete = [], 0, False
                s.commit()
                done += 1
                continue
            if row.maths_lines is not None:     # out of date: if it cannot be read again, the teacher reads it
                row.maths_lines, row.maths_incomplete = None, True
            capped = run.reads[page] >= MATHS_MAX_READS
            if capped or run.unavailable:
                row.maths_incomplete = row.maths_incomplete or capped
                run.settled[page] = _maths_state(row)
                s.commit()
                continue
            sha = row.view_sha
            run.reads[page] += 1
            row.maths_attempts += 1
            attempt = row.maths_attempts
            s.commit()
        try:
            if model is None:
                model, key = reading.run_inference(key, _maths_model, settings, timeout=JOB_WAIT_S,
                                                   wait_timeout=JOB_WAIT_S)
                name = getattr(model, "name", key)
            img = _decode(storage.read(s, sha)[0])
            h, w = img.shape[:2]
            px = [(int(x * w), int(y * h), int(round((x + bw) * w)), int(round((y + bh) * h)))
                  for x, y, bw, bh in boxes]
            merged = [_union(ln) for ln in _merge_lines(px)]
            out, failures, run.unavailable = _read_maths_crops(model, key, img, merged, name)
        except Exception as ex:
            out, failures = [], [{"error": _maths_error(ex)}]
            run.unavailable = ex if isinstance(ex, reading.ReadingUnavailable) else None
        with audited(s) as log:
            s.refresh(row)
            if ((row.view_sha, row.maths_attempts) != (sha, attempt)
                    or page not in {(p.page_no, p.revision) for p in load(s, b).capture.current()}):
                continue                        # turned or rescanned meanwhile: chosen again if still current
            if failures:
                run.err = failures[0]["error"]
                log.append("system", "maths_reading_failed", doc_id=d.doc_id, booklet_id=b.booklet_id, model=name,
                           page_no=page[0], revision=page[1], attempt=attempt, error=run.err, failures=failures)
            # only a read that timed out counts: with no model, nothing of this page was read
            refund = run.unavailable is not None and (
                model is None or not isinstance(run.unavailable, reading.ReadingTimedOut))
            if refund:
                row.maths_attempts -= 1
                row.maths_incomplete = row.maths_incomplete or len(failures) > 1    # a line failed before the model did
            last = not refund and attempt >= MATHS_MAX_ATTEMPTS
            if not failures or out and (run.unavailable is None or last):
                row.maths_lines, row.maths_attempts = out, 0
                row.maths_incomplete = (bool(failures) or len(out) < len(merged)   # blank or 0.0: the reader gave up
                                        or any(not x["latex"].strip() or x["confidence"] <= 0 for x in out))
                done += 1
            run.settled[page] = _maths_state(row)
            d.message = f"maths reading: page {len(run.seen)} of {total}"
    if picked:
        with audited(s) as log:
            log.append("system", "maths_reading_done", doc_id=d.doc_id, booklet_id=b.booklet_id, model=name,
                       pages=done, seconds=round(time.perf_counter() - t0, 2))
    return _maths_note(rows, run.err)


def _maths_note(rows, err: str) -> str:
    read = [r for r in rows if r.maths_lines]
    models = sorted({ln["model"] for r in read for ln in r.maths_lines})
    note = (f"{', '.join(models)} maths reading on {len(read)} page(s) — unconfirmed, teacher checks"
            if read else "")
    if err:
        note = "; ".join(x for x in (note, f"maths reading stopped ({err}); PP-OCR lines and manual marking "
                                           "remain available") if x)
    if any(r.maths_lines is None and r.maths_attempts >= MATHS_MAX_ATTEMPTS for r in rows):
        note = "; ".join(x for x in (note, "maths retry limit reached on unread pages") if x)
    return note


def _text(readings) -> str:
    from karma_ml.hwr.recognizers import page_text
    return page_text(readings) if readings else ""


def _model(settings):
    if not settings.hwr_model:
        return None, "machine reading is switched off"
    try:
        return reading.run_inference(settings.hwr_model, reading._model, settings.hwr_model, timeout=JOB_WAIT_S,
                                     wait_timeout=JOB_WAIT_S), ""
    except (reading.ReadingBusy, reading.ReadingTimedOut):
        raise                                                   # temporary: the caller must not store pages unread
    except reading.ReadingUnavailable as e:
        return None, str(e)


def _missing_pages(s: Session, d: Document, settings=None) -> bool:
    if d.kind != "answer_booklet":
        return False
    from karma_web.config import Settings
    from karma_web.state import load
    st = load(s, s.get(Booklet, d.booklet_pk))
    rows = {(p.page_no, p.revision): p
            for p in s.scalars(select(DocumentPage).where(DocumentPage.document_id == d.id))}
    current = [rows.get((p.page_no, p.revision)) for p in st.capture.current()]
    if any(p is None for p in current):
        return True
    return (bool((settings or Settings()).maths_model) and st.exam.reader_kind() == "maths"
            and any(_maths_pending(p) for p in current))
