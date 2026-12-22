"""Examinations: create, edit, close, assign, AI setting, review threshold, reader, delete."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, or_, select

from karma.access import Role
from karma_web.db import Booklet, Document, DocumentJob, Exam, ExamAssignment, SchemeRow, User
from karma_web.deps import _404, assigned, Cfg, DB, exam_for, Me, need, open_exam
from karma_web.schemas import (AiConfigIn, AssignmentsIn, DeleteExamIn, ExamIn, ExamMetaIn, ReaderIn, ReasonIn,
                               ThresholdIn)
from karma_web.scheme_flow import _activation_problems, _auto_draft, _try_auto_activate
from karma_web.state import audited
from karma_web.views import _exam, _exam_view, _scheme_row

router = APIRouter()


@router.get("/api/exams")
def exams(u: Me, s: DB, demo: bool = False):
    out = []
    for e in s.scalars(select(Exam).where(Exam.is_demo.is_(demo)).order_by(Exam.id)).all():
        if not assigned(s, u, e.id):
            continue
        sc = s.scalars(select(SchemeRow).where(SchemeRow.exam_id == e.id).order_by(SchemeRow.id)).all()
        n = s.scalar(select(func.count(Booklet.id)).where(Booklet.exam_id == e.id))
        out.append(_exam_view(s, u, e, [_scheme_row(r) for r in sc], n))
    return out


@router.post("/api/exams")
def create_exam(body: ExamIn, u: Me, s: DB):
    need(u, "configure")
    if s.query(Exam).filter_by(set_id=body.set_id).first():
        raise HTTPException(409, "an exam with this set ID exists")
    with audited(s) as log:
        e = Exam(set_id=body.set_id, title=body.title, expected_pages=body.expected_pages, created_by=u.username,
                 is_demo=body.demo, class_name=body.class_name, subject=body.subject,
                 session_name=body.session_name, exam_date=body.exam_date,
                 duration_minutes=body.duration_minutes, max_marks=body.max_marks, pass_marks=body.pass_marks)
        s.add(e)
        s.flush()
        log.append(u.username, "exam_created", set_id=e.set_id, expected_pages=e.expected_pages, demo=body.demo)
        if body.assign_all:
            s.flush()
            staff = s.scalars(select(User).where(User.role.in_([Role.TEACHER.value, Role.SCANNER.value]),
                                                 User.active.is_(True))).all()
            for x in staff:
                s.add(ExamAssignment(exam_id=e.id, user_id=x.id, assigned_by=u.username))
            log.append(u.username, "exam_assignments_set", set_id=e.set_id,
                       users=sorted(x.username for x in staff), basis="all active teachers and scanners")
    return _exam(e)


@router.post("/api/exams/{eid}/close")
def close_exam(eid: int, body: ReasonIn, u: Me, s: DB):
    need(u, "configure")
    e = s.get(Exam, eid) or _404("exam")
    if e.closed_by:
        raise HTTPException(409, "exam is already closed")
    from datetime import datetime, timezone
    with audited(s) as log:
        e.closed_by, e.closed_reason, e.closed_at = u.username, body.reason, datetime.now(timezone.utc)
        log.append(u.username, "exam_closed", set_id=e.set_id, reason=body.reason)
    return _exam(e)


@router.post("/api/exams/{eid}/reopen")
def reopen_exam(eid: int, body: ReasonIn, u: Me, s: DB):
    need(u, "configure")
    e = s.get(Exam, eid) or _404("exam")
    if not e.closed_by:
        raise HTTPException(409, "exam is not closed")
    with audited(s) as log:
        log.append(u.username, "exam_reopened", set_id=e.set_id, reason=body.reason,
                   was_closed_by=e.closed_by, was_closed_reason=e.closed_reason)
        e.closed_by = e.closed_reason = e.closed_at = None
    return _exam(e)


@router.get("/api/exams/{eid}")
def exam_detail(eid: int, u: Me, s: DB):
    e = exam_for(s, u, eid)
    sc = s.scalars(select(SchemeRow).where(SchemeRow.exam_id == eid).order_by(SchemeRow.id)).all()
    notes: dict[int, str] = {}
    if Role(u.role) is Role.ADMIN and not e.closed_by:
        if not sc and e.scheme_text.strip():             # D38: key uploaded, no scheme yet
            r = _auto_draft(s, e, u.username)
            sc = [r] if r else []
        elif sc and sc[-1].status == "draft" and sc[-1].doc.get("auto") and not any(x.status == "signed" for x in sc):
            _try_auto_activate(s, e, sc[-1], u.username)     # e.g. the exam's maximum was corrected since
        s.commit()
        for r in sc:
            if r.status == "draft":
                notes[r.id] = getattr(r, "auto_note", "") or (
                    "left as a draft: " + "; ".join(_activation_problems(r, e)[:3]) if _activation_problems(r, e) else "")
    rows = [{**_scheme_row(r, full=True), "auto_activation": notes.get(r.id, "")} for r in sc]
    return _exam_view(s, u, e, rows, None)


@router.put("/api/exams/{eid}")
def edit_exam(eid: int, body: ExamMetaIn, u: Me, s: DB):
    need(u, "configure")
    e = open_exam(s, eid)
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    with audited(s) as log:
        for k, v in changes.items():
            setattr(e, k, v)
        log.append(u.username, "exam_edited", set_id=e.set_id, changes=changes)
    return _exam(e)


@router.post("/api/exams/{eid}/ai")
def exam_ai(eid: int, body: AiConfigIn, u: Me, s: DB):
    """AI suggestions for one examination. Enabling needs a written authorisation reference (validation done
    outside the system); suggestions never change marks. Off by default."""
    need(u, "configure")
    e = s.get(Exam, eid) or _404("exam")
    if body.enabled and (len(body.authorisation_ref.strip()) < 5 or not body.confirm):
        raise HTTPException(422, "enabling AI suggestions needs a written authorisation reference and confirmation")
    with audited(s) as log:
        e.ai_suggestions = body.enabled
        e.ai_authorisation_ref = body.authorisation_ref.strip() if body.enabled else ""
        e.ai_enabled_by = u.username if body.enabled else None
        log.append(u.username, "ai_suggestions_enabled" if body.enabled else "ai_suggestions_disabled",
                   set_id=e.set_id, authorisation_ref=body.authorisation_ref.strip())
    return _exam(e)


@router.get("/api/exams/{eid}/assignments")
def get_assignments(eid: int, u: Me, s: DB):
    need(u, "manage_users")
    s.get(Exam, eid) or _404("exam")
    return [a.user_id for a in s.scalars(select(ExamAssignment).where(ExamAssignment.exam_id == eid)).all()]


@router.put("/api/exams/{eid}/assignments")
def set_assignments(eid: int, body: AssignmentsIn, u: Me, s: DB):
    need(u, "manage_users")
    e = s.get(Exam, eid) or _404("exam")
    users = {x.id: x for x in s.scalars(select(User).where(User.id.in_(body.user_ids))).all()}
    if bad := [i for i in body.user_ids if i not in users or users[i].role == Role.ADMIN.value]:
        raise HTTPException(422, f"only teacher and scanner accounts can be assigned (bad IDs: {bad})")
    with audited(s) as log:
        cur = {a.user_id: a for a in s.scalars(select(ExamAssignment).where(ExamAssignment.exam_id == eid))}
        for uid in set(cur) - set(body.user_ids):
            s.delete(cur[uid])
        for uid in set(body.user_ids) - set(cur):
            s.add(ExamAssignment(exam_id=eid, user_id=uid, assigned_by=u.username))
        log.append(u.username, "exam_assignments_set", set_id=e.set_id,
                   users=sorted(users[i].username for i in body.user_ids))
    return sorted(body.user_ids)


@router.post("/api/exams/{eid}/delete")
def delete_exam(eid: int, body: DeleteExamIn, u: Me, s: DB, settings: Cfg):
    """Permanently delete a CLOSED exam and all its data (D31). The admin retypes the set ID to confirm."""
    need(u, "configure")
    e = s.get(Exam, eid) or _404("exam")
    if not e.closed_by:
        raise HTTPException(409, "close the exam first; only closed exams can be deleted")
    if body.confirm_set_id.strip() != e.set_id:
        raise HTTPException(422, f"type the exam's set ID ({e.set_id}) exactly to confirm")
    from karma_web import purge
    from karma_web.migrate import backup_sqlite
    set_id, title = e.set_id, e.title
    with audited(s) as log:
        busy = s.scalar(select(func.count()).select_from(Document).where(
            Document.exam_id == eid, or_(Document.status.in_(("queued", "processing")),
                                       Document.id.in_(select(DocumentJob.document_id)))))
        if busy:
            raise HTTPException(409, f"{busy} document(s) of this exam are still being processed; delete when done")
        backup = backup_sqlite(settings.db_url, f"before-delete-{e.id}") if body.keep_backup else None
        counts, paths = purge.delete_exam(s, e)
        log.append(u.username, "exam_deleted", set_id=set_id, title=title, backup=str(backup) if backup else None,
                   **counts)
    for p in paths:                                      # files go only after the rows are committed
        p.unlink(missing_ok=True)
    return {"deleted": set_id, **counts, "backup": str(backup) if backup else None}


@router.put("/api/exams/{eid}/review-threshold")
def set_threshold(eid: int, body: ThresholdIn, u: Me, s: DB):
    need(u, "configure")
    e = open_exam(s, eid)
    with audited(s) as log:
        log.append(u.username, "review_threshold_set", set_id=e.set_id, old=e.review_threshold, new=body.threshold)
        e.review_threshold = body.threshold
    return _exam(e)


@router.put("/api/exams/{eid}/reader")
def set_reader(eid: int, body: ReaderIn, u: Me, s: DB):
    """Handwriting reader for answer areas: automatic from the subject, or text / maths (admin only)."""
    need(u, "configure")
    e = open_exam(s, eid)
    with audited(s) as log:
        old, old_kind = e.reader, e.reader_kind()
        e.reader = body.reader
        log.append(u.username, "exam_reader_changed", set_id=e.set_id, old=old, new=e.reader,
                   old_kind=old_kind, new_kind=e.reader_kind())
    return _exam(e)
