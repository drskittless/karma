"""Question paper, answer key and marking scheme versions."""

from fastapi import APIRouter, File, HTTPException, UploadFile

from karma.marking.scheme import Status
from karma_web import pdfs, processing, schemes_io
from karma_web.db import Exam, SchemeRow
from karma_web.deps import _404, Cfg, DB, exam_for, JobsDep, Me, need, open_exam
from karma_web.schemas import SchemeDocIn, SchemeNewIn
from karma_web.scheme_flow import _activate, _activation_problems, _auto_draft, _paper_text
from karma_web.state import audited
from karma_web.uploads import read_upload
from karma_web.views import _doc, _exam, _scheme_row

router = APIRouter()


@router.post("/api/exams/{eid}/question-paper")
async def upload_qp(eid: int, u: Me, s: DB, settings: Cfg, jobs: JobsDep, file: UploadFile = File(...)):
    need(u, "upload_reference")
    e = open_exam(s, eid)
    data = await read_upload(file, ("pdf",), settings)
    n = len(pdfs.render_pages(data, 30))                 # validates the PDF opens and is within limits
    with audited(s) as log:
        d = processing.register(s, settings.storage_dir, kind="question_paper", exam_id=e.id, data=data,
                                filename=file.filename or "", pages=n, actor=u.username, log=log)
        e.question_paper_sha = d.sha256
        log.append(u.username, "question_paper_uploaded", set_id=e.set_id, sha256=e.question_paper_sha,
                   doc_id=d.doc_id)
    jobs.after_commit(s, d)
    return {**_exam(e), "document": _doc(d)}


@router.post("/api/exams/{eid}/scheme-pdf")
async def upload_scheme_pdf(eid: int, u: Me, s: DB, settings: Cfg, jobs: JobsDep, file: UploadFile = File(...)):
    need(u, "upload_reference")
    e = open_exam(s, eid)
    data = await read_upload(file, ("pdf",), settings)
    n = len(pdfs.render_pages(data, 30))
    with audited(s) as log:
        d = processing.register(s, settings.storage_dir, kind="answer_key", exam_id=e.id, data=data,
                                filename=file.filename or "", pages=n, actor=u.username, log=log)
        e.scheme_pdf_sha = d.sha256
        e.scheme_text = pdfs.text_layer(data)
        log.append(u.username, "scheme_pdf_uploaded", set_id=e.set_id, sha256=e.scheme_pdf_sha,
                   text_chars=len(e.scheme_text), doc_id=d.doc_id)
    jobs.after_commit(s, d)
    draft = _auto_draft(s, e, u.username)               # D35: the first draft is made for the admin
    return {**_exam(e), "document": _doc(d), "text_chars": len(e.scheme_text),
            "draft_scheme": _scheme_row(draft) if draft else None,
            "auto_activation": getattr(draft, "auto_note", "") if draft else "",
            "note": "" if e.scheme_text.strip() else "no text layer (scanned PDF): enter the scheme manually"}


@router.get("/api/exams/{eid}/scheme-text")
def scheme_text(eid: int, u: Me, s: DB):
    need(u, "view_answer_key")
    e = exam_for(s, u, eid)
    return {"text": e.scheme_text}


@router.post("/api/exams/{eid}/schemes")
def new_scheme(eid: int, body: SchemeNewIn, u: Me, s: DB):
    need(u, "configure")
    e = open_exam(s, eid)
    if not body.version:                                 # automatic version name, e.g. v2-7f3a (D32)
        import secrets
        n = s.query(SchemeRow).filter_by(exam_id=eid).count() + 1
        body.version = f"v{n}-{secrets.token_hex(2)}"
    if s.query(SchemeRow).filter_by(exam_id=eid, version=body.version).first():
        raise HTTPException(409, "this scheme version exists; versions are immutable once created")
    if body.doc is not None:
        doc = schemes_io.split_marks({**body.doc, "set_id": e.set_id, "version": body.version})
        schemes_io.to_core(doc, u.username)              # core validation
    elif body.prefill_from_pdf:
        if not e.scheme_text.strip():
            raise HTTPException(422, "the uploaded scheme PDF has no text layer; enter steps manually")
        doc = schemes_io.draft_from_text(e.scheme_text, e.set_id, body.version, paper_text=_paper_text(s, e))
    else:
        doc = {"set_id": e.set_id, "version": body.version, "tick": "1/2", "source": "", "questions": []}
    with audited(s) as log:
        r = SchemeRow(exam_id=eid, version=body.version, doc=doc, author=u.username)
        s.add(r)
        s.flush()
        log.append(u.username, "scheme_draft_created", set_id=e.set_id, version=body.version,
                   prefilled=body.prefill_from_pdf)
    return _scheme_row(r, full=True)


@router.get("/api/schemes/{sid}")
def get_scheme(sid: int, u: Me, s: DB):
    need(u, "view_answer_key")
    r = s.get(SchemeRow, sid) or _404("scheme")
    exam_for(s, u, r.exam_id)
    return _scheme_row(r, full=True)


@router.put("/api/schemes/{sid}")
def edit_scheme(sid: int, body: SchemeDocIn, u: Me, s: DB):
    need(u, "configure")
    r = s.get(SchemeRow, sid) or _404("scheme")
    if r.status != Status.DRAFT.value:
        raise HTTPException(409, "only a draft can be edited; create a new version")
    e = s.get(Exam, r.exam_id)
    doc = schemes_io.split_marks({**body.doc, "set_id": e.set_id, "version": r.version}, force=body.split_equally)
    doc.pop("auto", None)                                # edited by the admin: no longer activated automatically
    if doc.get("questions"):
        schemes_io.to_core(doc, r.author)
    with audited(s) as log:
        r.doc = doc
        log.append(u.username, "scheme_draft_edited", set_id=e.set_id, version=r.version,
                   split_equally=body.split_equally)
    return _scheme_row(r, full=True)


@router.post("/api/schemes/{sid}/activate")
def activate_scheme(sid: int, u: Me, s: DB):
    """Single authorised Admin activation (D27) after the validation checks pass: every step has marks and a
    description, the core rules hold (choice rules, equal option maxima, known prerequisites) and, if the exam
    records maximum marks, the scheme total matches it."""
    need(u, "activate_scheme")
    r = s.get(SchemeRow, sid) or _404("scheme")
    e = open_exam(s, r.exam_id)
    if r.status != "draft":
        raise HTTPException(409, f"scheme is already {'active' if r.status == 'signed' else r.status}")
    problems = _activation_problems(r, e)
    if problems:
        raise HTTPException(422, {"message": "scheme fails validation", "problems": problems})
    _activate(s, r, u.username)
    return _scheme_row(r, full=True)
