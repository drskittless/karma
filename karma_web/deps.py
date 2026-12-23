"""Shared request dependencies and permission guards. Per-app state (settings, sessions, jobs) lives on app.state."""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from karma.access import PermissionDenied, Role, require
from karma_web import auth
from karma_web.config import Settings
from karma_web.db import Booklet, Document, Exam, ExamAssignment, Region, User
from karma_web.processing import Jobs
from karma_web.state import BookletState, ExamClosed, load


def get_db(request: Request):
    s = request.app.state.sessions()
    s.info["marking"] = request.app.state.marking          # for create_region and the workspace payload
    try:
        yield s
    finally:
        s.close()


DB = Annotated[Session, Depends(get_db)]


def get_cfg(request: Request) -> Settings:
    return request.app.state.settings


def get_jobs(request: Request) -> Jobs:
    return request.app.state.jobs


Cfg = Annotated[Settings, Depends(get_cfg)]
JobsDep = Annotated[Jobs, Depends(get_jobs)]


def current_user(s: DB, authorization: Annotated[str | None, Header()] = None) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "sign in required")
    u = auth.user_for_token(s, authorization[7:])
    if u is None:
        s.commit()
        raise HTTPException(401, "session expired or invalid")
    return u

Me = Annotated[User, Depends(current_user)]

def need(u: User, action: str) -> None:
    require(Role(u.role), action)

def open_exam(s: Session, eid: int) -> Exam:
    e = s.get(Exam, eid) or _404("exam")
    if e.closed_by:
        raise ExamClosed(f"exam {e.set_id} is closed: an administrator must reopen it first")
    return e

def assigned(s: Session, u: User, exam_id: int) -> bool:
    """Admins see every examination; teachers and scanners only those assigned to them."""
    if u.role == Role.ADMIN.value:
        return True
    return s.scalars(select(ExamAssignment).where(ExamAssignment.exam_id == exam_id,
                                                  ExamAssignment.user_id == u.id)).first() is not None

def exam_for(s: Session, u: User, eid: int) -> Exam:
    e = s.get(Exam, eid) or _404("exam")
    if not assigned(s, u, eid):
        raise PermissionDenied("you are not assigned to this examination")
    return e

def booklet_or_404(s: Session, bid: int, u: User) -> Booklet:
    b = s.get(Booklet, bid)
    if b is None:
        raise HTTPException(404, "booklet not found")
    if not assigned(s, u, b.exam_id):
        raise PermissionDenied("you are not assigned to this examination")
    return b

def region_for(s: Session, u: User, rid: int) -> tuple[Region, Booklet]:
    r = s.get(Region, rid) or _404("region")
    return r, booklet_or_404(s, r.booklet_id, u)


def doc_or_404(s: Session, doc_id: str, u: User) -> Document:
    d = s.scalars(select(Document).where(Document.doc_id == doc_id)).first()
    if d is None:
        raise HTTPException(404, "document not found")
    exam_for(s, u, d.exam_id)
    if d.kind != "answer_booklet":
        need(u, "view_answer_key")                       # scanners never see official documents
    return d


def marking_state(s: Session, bid: int, u: User) -> BookletState:
    b = booklet_or_404(s, bid, u)
    st = load(s, b)
    if st.ws is None:
        raise HTTPException(409, "marking has not started for this booklet")
    return st


def _404(what: str):
    raise HTTPException(404, f"{what} not found")
