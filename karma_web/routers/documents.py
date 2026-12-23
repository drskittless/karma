"""Uploaded documents and stored files."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from sqlalchemy import select

from karma.access import Role
from karma_web import storage
from karma_web.db import Document, DocumentJob, DocumentPage
from karma_web.jobs import enqueue
from karma_web.deps import assigned, DB, doc_or_404, exam_for, JobsDep, Me, need
from karma_web.state import audited
from karma_web.views import _doc, _doc_page, _file_owner

router = APIRouter()


@router.get("/api/exams/{eid}/documents")
def exam_documents(eid: int, u: Me, s: DB):
    exam_for(s, u, eid)
    ok = Role(u.role) in (Role.ADMIN, Role.TEACHER)
    return [_doc(d) for d in s.scalars(select(Document).where(Document.exam_id == eid)
                                       .order_by(Document.id)).all() if ok or d.kind == "answer_booklet"]


@router.get("/api/documents/{doc_id}")
def document_detail(doc_id: str, u: Me, s: DB):
    d = doc_or_404(s, doc_id, u)
    pages = s.scalars(select(DocumentPage).where(DocumentPage.document_id == d.id)
                      .order_by(DocumentPage.page_no, DocumentPage.revision)).all()
    return {**_doc(d), "page_details": [_doc_page(p) for p in pages]}


@router.post("/api/documents/{doc_id}/process")
def document_process(doc_id: str, u: Me, s: DB, jobs: JobsDep):
    d = doc_or_404(s, doc_id, u)
    need(u, "capture" if d.kind == "answer_booklet" else "upload_reference")
    with audited(s) as log:
        s.refresh(d)
        job = s.get(DocumentJob, d.id)
        if job is not None and job.running:
            raise HTTPException(409, "already processing")
        enqueue(s, d)
        log.append(u.username, "document_processing_requested", doc_id=d.doc_id, kind=d.kind)
    jobs.after_commit(s, d)
    return _doc(d)


@router.get("/api/files/{sha}")
def get_file(sha: str, u: Me, s: DB):
    if u.role != Role.ADMIN.value:
        owner = _file_owner(s, sha)                      # (exam_id, kind) or None
        if owner is None or not assigned(s, u, owner[0]):
            raise HTTPException(404, "file not found")
        if owner[1] != "answer_booklet":
            need(u, "view_answer_key")
    try:
        data, mime = storage.read(s, sha)
    except KeyError:
        raise HTTPException(404, "file not found")
    return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=3600",
                                                    "X-Content-Type-Options": "nosniff"})
