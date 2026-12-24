"""Capture: booklet upload, page checks, rescans, rotation, release to marking."""

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from sqlalchemy import select

from karma.access import Role
from karma_web import pdfs, processing, storage
from karma_web.db import Booklet, Exam, MachineScore, Region, RegionSuggestion, RescanRequest, SchemeRow
from karma_web.deps import assigned, booklet_or_404, Cfg, DB, exam_for, JobsDep, Me, need, open_exam
from karma_web.jobs import enqueue
from karma_web.schemas import BookletPatchIn, RescanRequestIn, RotateIn, WithdrawIn
from karma_web.state import audited, execute, load
from karma_web.uploads import read_upload
from karma_web.views import _booklet_state, _booklet_summary, _looks_blank, _rescan

router = APIRouter()


@router.get("/api/booklets")
def booklets(u: Me, s: DB, exam_id: int | None = None, demo: bool = False):
    q = select(Booklet).join(Exam, Exam.id == Booklet.exam_id).where(Exam.is_demo.is_(demo)).order_by(Booklet.id)
    if exam_id:
        q = q.where(Booklet.exam_id == exam_id)
    hide = u.role == Role.SCANNER.value                  # scanners see capture status, never marks
    return [_booklet_summary(s, b, hide_marks=hide) for b in s.scalars(q).all() if assigned(s, u, b.exam_id)]


@router.post("/api/exams/{eid}/booklets")
async def upload_booklet(eid: int, u: Me, s: DB, settings: Cfg, jobs: JobsDep, booklet_id: str = Form("", max_length=64,
                                                                       pattern=r"^[A-Za-z0-9._-]*$"),
                         file: UploadFile = File(...),
                         roll_number: str = Form("", max_length=32, pattern=r"^[A-Za-z0-9/._-]*$")):
    need(u, "capture")
    e = open_exam(s, eid)
    exam_for(s, u, eid)
    if not booklet_id:                                   # no barcode yet: random ID (pilot request)
        import secrets
        while True:
            booklet_id = f"BK-{secrets.token_hex(4).upper()}"
            if s.scalars(select(Booklet).where(Booklet.booklet_id == booklet_id)).first() is None:
                break
    if s.query(Booklet).filter_by(booklet_id=booklet_id).first():
        with audited(s) as log:
            log.append(u.username, "booklet_quarantined", booklet_id=booklet_id, reason="booklet ID already used")
        raise HTTPException(409, f"{booklet_id}: booklet ID already used (quarantined)")
    data = await read_upload(file, ("pdf", "image"), settings)
    if data[:5] != b"%PDF-":                             # a single scanned image becomes a one-page PDF
        data = pdfs.images_to_pdf([pdfs.image_to_png(data)])
    import hashlib
    dup = s.scalars(select(Booklet).where(Booklet.source_pdf_sha == hashlib.sha256(data).hexdigest())).first()
    if dup is not None:                                  # same file again: no second booklet, no second marks
        raise HTTPException(409, f"this file was already uploaded as booklet {dup.booklet_id}")
    pngs = pdfs.render_pages(data, settings.render_dpi)
    with audited(s) as log:
        src = storage.put(s, settings.storage_dir, data, "application/pdf", file.filename or "")
        b = Booklet(booklet_id=booklet_id, exam_id=e.id, source_pdf_sha=src, created_by=u.username,
                    roll_number=roll_number, page_count=len(pngs))
        s.add(b)
        s.flush()
        d = processing.register(s, settings.storage_dir, kind="answer_booklet", exam_id=e.id, data=data,
                                filename=file.filename or "", pages=len(pngs), actor=u.username, log=log,
                                booklet_pk=b.id)
        log.append(u.username, "booklet_uploaded", booklet_id=booklet_id, source_sha256=src, pages=len(pngs),
                   doc_id=d.doc_id)
        shas = [storage.put(s, settings.storage_dir, p, "image/png", f"{booklet_id}_p{i + 1}.png")
                for i, p in enumerate(pngs)]
    for i, (sha, png) in enumerate(zip(shas, pngs), 1):
        execute(s, b, "page_add", {"booklet_id": booklet_id, "page_no": i, "revision": 1, "checksum": sha,
                                   "image_ref": f"file:{sha}", "blank_suspected": _looks_blank(png)},
                u.username)
    jobs.after_commit(s, d)                                   # orientation + reading run in the background
    return booklet_detail(b.id, u, s)


@router.get("/api/booklets/{bid}")
def booklet_detail(bid: int, u: Me, s: DB):
    b = booklet_or_404(s, bid, u)
    st = load(s, b)
    return _booklet_state(s, st)


@router.post("/api/booklets/{bid}/pages/{page_no}/blank")
def confirm_blank_page(bid: int, page_no: int, u: Me, s: DB):
    need(u, "confirm_blank")
    b = booklet_or_404(s, bid, u)
    st, _ = execute(s, b, "blank_page", {"page_no": page_no}, u.username)
    return _booklet_state(s, st)


@router.post("/api/booklets/{bid}/pages/{page_no}/rescan")
async def rescan(bid: int, page_no: int, u: Me, s: DB, settings: Cfg, jobs: JobsDep, reason: str = Form(..., min_length=3, max_length=500),
                 file: UploadFile = File(...)):
    need(u, "rescan")
    b = booklet_or_404(s, bid, u)
    data = await read_upload(file, ("pdf", "image"), settings)
    png = pdfs.render_pages(data, settings.render_dpi)[0] if data[:5] == b"%PDF-" else pdfs.image_to_png(data)
    with audited(s):
        sha = storage.put(s, settings.storage_dir, png, "image/png", f"{b.booklet_id}_p{page_no}_rescan.png")
    st, _ = execute(s, b, "page_supersede", {"page_no": page_no, "checksum": sha, "image_ref": f"file:{sha}",
                                             "reason": reason}, u.username)
    from datetime import datetime, timezone
    new_rev = max(p.revision for p in st.capture.history if p.page_no == page_no)
    with audited(s) as log:
        for rq in s.scalars(select(RescanRequest).where(RescanRequest.booklet_id == b.id,
                                                        RescanRequest.page_no == page_no,
                                                        RescanRequest.status == "open")).all():
            rq.status, rq.completed_by, rq.new_revision = "done", u.username, new_rev
            rq.completed_at = datetime.now(timezone.utc)
            log.append(u.username, "rescan_request_completed", booklet_id=b.booklet_id, request_id=rq.id,
                       page_no=page_no, revision=new_rev)
    d = processing.booklet_document(s, b.id)
    if d is not None:
        jobs.after_commit(s, d)                               # processes only the new page revision
    return _booklet_state(s, st)


@router.post("/api/booklets/{bid}/pages/{page_no}/withdraw")
def withdraw(bid: int, page_no: int, body: WithdrawIn, u: Me, s: DB):
    need(u, "capture")
    b = booklet_or_404(s, bid, u)
    st, _ = execute(s, b, "page_withdraw", {"page_no": page_no, "revision": body.revision,
                                            "reason": body.reason}, u.username)
    return _booklet_state(s, st)


@router.post("/api/booklets/{bid}/release")
def release(bid: int, u: Me, s: DB):
    need(u, "release")
    b = booklet_or_404(s, bid, u)
    st, _ = execute(s, b, "release", {}, u.username)
    return _booklet_state(s, st)


@router.post("/api/booklets/{bid}/start-marking")
def start_marking(bid: int, u: Me, s: DB):
    need(u, "mark")
    b = booklet_or_404(s, bid, u)
    st = load(s, b)
    if st.ws is not None:
        return _booklet_state(s, st)
    if not st.capture.released:
        raise HTTPException(409, "capture not released: reconcile the booklet first")
    row = s.scalars(select(SchemeRow).where(SchemeRow.exam_id == b.exam_id, SchemeRow.status == "signed")
                    .order_by(SchemeRow.id.desc())).first()
    if row is None:
        raise HTTPException(409, "no signed marking scheme for this exam")
    st, _ = execute(s, b, "start_marking", {"scheme_id": row.id}, u.username)
    return _booklet_state(s, st)


@router.patch("/api/booklets/{bid}")
def patch_booklet(bid: int, body: BookletPatchIn, u: Me, s: DB):
    need(u, "capture")
    b = booklet_or_404(s, bid, u)
    open_exam(s, b.exam_id)
    with audited(s) as log:
        log.append(u.username, "roll_number_set", booklet_id=b.booklet_id, old=b.roll_number,
                   new=body.roll_number)
        b.roll_number = body.roll_number
    return booklet_detail(bid, u, s)


@router.post("/api/booklets/{bid}/rescan-requests")
def request_rescan(bid: int, body: RescanRequestIn, u: Me, s: DB):
    need(u, "request_rescan")
    b = booklet_or_404(s, bid, u)
    open_exam(s, b.exam_id)
    st = load(s, b)
    if body.page_no not in {p.page_no for p in st.capture.current()}:
        raise HTTPException(422, "no such page in this booklet")
    with audited(s) as log:
        rq = RescanRequest(booklet_id=b.id, page_no=body.page_no, reason=body.reason, requested_by=u.username)
        s.add(rq)
        s.flush()
        log.append(u.username, "rescan_requested", booklet_id=b.booklet_id, request_id=rq.id,
                   page_no=body.page_no, reason=body.reason)
    return _rescan(rq, b)


@router.get("/api/rescan-requests")
def rescan_requests(u: Me, s: DB, status: str = "open"):
    rows = s.scalars(select(RescanRequest).where(RescanRequest.status == status)
                     .order_by(RescanRequest.id)).all()
    out = []
    for rq in rows:
        b = s.get(Booklet, rq.booklet_id)
        if assigned(s, u, b.exam_id):
            out.append(_rescan(rq, b))
    return out


@router.post("/api/booklets/{bid}/pages/{page_no}/rotate")
def rotate_page(bid: int, page_no: int, body: RotateIn, u: Me, s: DB, settings: Cfg, jobs: JobsDep):
    """Rotate the working copy (the original scan is untouched). Refused once answer regions exist on that
    page revision, because their coordinates are relative to the current orientation. Open machine drafts of the
    whole booklet go too (their boxes may no longer fit) and the booklet is queued to be scored again."""
    need(u, "capture")
    b = booklet_or_404(s, bid, u)
    open_exam(s, b.exam_id)
    if body.degrees not in (90, 180, 270, -90):
        raise HTTPException(422, "degrees must be 90, 180 or 270")
    with audited(s) as log:
        if s.scalars(select(Region).where(Region.booklet_id == b.id, Region.page_no == page_no,
                                          Region.revision == body.revision, Region.removed_by.is_(None))).first():
            raise HTTPException(409, "answer regions are drawn on this page: remove them before rotating")
        v = processing.page_views(s, b.id).get((page_no, body.revision))
        if v is None:
            raise HTTPException(409, "page not processed yet: wait for processing to finish")
        processing.rotate_view(s, settings, v, body.degrees % 360, u.username)
        s.query(RegionSuggestion).filter(RegionSuggestion.booklet_id == b.id, RegionSuggestion.page_no == page_no,
                                         RegionSuggestion.revision == body.revision,
                                         RegionSuggestion.status == "open").delete()
        removed = s.query(MachineScore).filter(MachineScore.booklet_id == b.id,        # every page: answers continue
                                               MachineScore.status == "open").delete()
        d = processing.booklet_document(s, b.id)
        enqueue(s, d)
        log.append(u.username, "page_rotated", booklet_id=b.booklet_id, page_no=page_no,
                   revision=body.revision, degrees=body.degrees % 360, rotation=v.rotation, removed_drafts=removed)
    jobs.after_commit(s, d)
    return booklet_detail(bid, u, s)
