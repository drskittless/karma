"""Region creation and evidence lookup shared by the marking and machine routes."""

from contextlib import contextmanager
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from karma.marking.workspace import AUTO_MARK_ACTOR
from karma_web import processing
from karma_web.db import Region, RegionSuggestion
from karma_web.state import BookletState, WRITE_LOCK, audited, begin_write, execute, load


@contextmanager
def _one_transaction(s):
    """Hold the database from the first check to the commit: the document worker is another process, so WRITE_LOCK
    alone does not stop it turning a page. A refusal rolls back; after the commit the rollback does nothing."""
    try:
        begin_write(s)
        yield
    finally:
        s.rollback()


def create_region(s, st, u, page_no, revision, box, qid, oid, op_id, expected_revision, action, view_sha=None,
                  **extra):
    x, y, w, h = box
    if x + w > 1.0001 or y + h > 1.0001:
        raise HTTPException(422, "region extends beyond the page")
    with WRITE_LOCK, _one_transaction(s):
        s.expire_all()
        st = load(s, st.booklet)
        if (page_no, revision) not in {(p.page_no, p.revision) for p in st.capture.current()}:
            raise HTTPException(422, "that page revision is not current (it may have been rescanned)")
        st.scheme.question(qid).option(oid)
        suggestion = s.get(RegionSuggestion, extra["suggestion_id"]) if "suggestion_id" in extra else None
        if "suggestion_id" in extra and (suggestion is None or suggestion.status != "open"):
            raise HTTPException(409, "suggestion is no longer open")
        if st.ws.acknowledged(op_id):
            r = s.scalar(select(Region).filter_by(booklet_id=st.booklet.id, page_no=page_no, revision=revision,
                x=x, y=y, w=w, h=h, question_id=qid, option_id=oid, created_by=u.username, removed_by=None))
            if r is None:
                raise HTTPException(409, "op_id was already used")
            return r
        page = next(p for p in st.capture.current() if (p.page_no, p.revision) == (page_no, revision))
        shown = processing.shown_sha(page, processing.page_views(s, st.booklet.id).get((page_no, revision)))
        if view_sha is not None and view_sha != shown:
            raise HTTPException(409, "this page was turned since your screen loaded: check it and draw the region again")
        st, _ = execute(s, st.booklet, "ws_attempt", {
            "op_id": op_id, "question_id": qid, "option_id": oid,
            "evidence": [[st.booklet.booklet_id, page_no, revision]],
            "expected_revision": expected_revision}, u.username, commit=False)
        invalidate_auto_marks(s, st, qid, commit=False)
        queued_revision = load(s, st.booklet).ws.revision(qid)    # a later teacher action drops the queued answer
        with audited(s) as log:
            r = Region(booklet_id=st.booklet.id, page_no=page_no, revision=revision, x=x, y=y, w=w, h=h,
                       question_id=qid, option_id=oid, created_by=u.username)
            s.add(r)
            s.flush()
            if suggestion is not None:
                suggestion.status, suggestion.decided_by, suggestion.region_id = "accepted", u.username, r.id
            log.append(u.username, action, booklet_id=st.booklet.booklet_id, region_id=r.id, page_no=r.page_no,
                       revision=r.revision, question_id=r.question_id, option_id=r.option_id,
                       box=[r.x, r.y, r.w, r.h], **extra)
    if st.exam.auto_mark and action in ("region_drawn", "region_accepted_from_suggestion"):
        s.info["marking"].submit(st.booklet.id, qid, r.id, queued_revision, shown)  # returns at once in thread mode
    return r


def invalidate_auto_marks(s, st, qid, commit=True):
    if st.ws and any(m.question_id == qid and m.examiner == AUTO_MARK_ACTOR for m in st.ws.marks.values()):
        execute(s, st.booklet, "ws_auto_invalidate", {
            "op_id": uuid4().hex, "question_id": qid, "expected_revision": st.ws.revision(qid),
            "reason": "Answer regions changed after automatic marking",
        }, AUTO_MARK_ACTOR, commit=commit)


def _evidence_for(s: Session, st: BookletState, qid: str, oid: str) -> list[list]:
    current = {(p.page_no, p.revision) for p in st.capture.current()}
    regs = s.scalars(select(Region).where(Region.booklet_id == st.booklet.id, Region.question_id == qid,
                                          Region.option_id == oid, Region.removed_by.is_(None))).all()
    keys = sorted({(r.page_no, r.revision) for r in regs if (r.page_no, r.revision) in current})
    return [[st.booklet.booklet_id, p, rv] for p, rv in keys]
