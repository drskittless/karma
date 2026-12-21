"""Region creation and evidence lookup shared by the marking and machine routes."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from karma_web.db import Region
from karma_web.state import BookletState, audited, execute


def create_region(s, st, u, page_no, revision, box, qid, oid, op_id, expected_revision, action, **extra):
    x, y, w, h = box
    if (page_no, revision) not in {(p.page_no, p.revision) for p in st.capture.current()}:
        raise HTTPException(422, "that page revision is not current (it may have been rescanned)")
    if x + w > 1.0001 or y + h > 1.0001:
        raise HTTPException(422, "region extends beyond the page")
    st.scheme.question(qid).option(oid)                  # 404-style validation via KeyError
    st, _ = execute(s, st.booklet, "ws_attempt", {
        "op_id": op_id, "question_id": qid, "option_id": oid,
        "evidence": [[st.booklet.booklet_id, page_no, revision]],
        "expected_revision": expected_revision}, u.username)
    with audited(s) as log:
        r = Region(booklet_id=st.booklet.id, page_no=page_no, revision=revision, x=x, y=y, w=w, h=h,
                   question_id=qid, option_id=oid, created_by=u.username)
        s.add(r)
        s.flush()
        log.append(u.username, action, booklet_id=st.booklet.booklet_id, region_id=r.id, page_no=r.page_no,
                   revision=r.revision, question_id=r.question_id, option_id=r.option_id,
                   box=[r.x, r.y, r.w, r.h], **extra)
    return r


def _evidence_for(s: Session, st: BookletState, qid: str, oid: str) -> list[list]:
    current = {(p.page_no, p.revision) for p in st.capture.current()}
    regs = s.scalars(select(Region).where(Region.booklet_id == st.booklet.id, Region.question_id == qid,
                                          Region.option_id == oid, Region.removed_by.is_(None))).all()
    keys = sorted({(r.page_no, r.revision) for r in regs if (r.page_no, r.revision) in current})
    return [[st.booklet.booklet_id, p, rv] for p, rv in keys]
