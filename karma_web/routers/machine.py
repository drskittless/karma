"""Opt-in AI suggestions: proposals, machine draft scores and the teacher snippet review."""

import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from karma_web import autoscore, processing, schemes_io, shadow_store
from karma_web.db import Booklet, Exam, MachineScore, Region, Transcription, User
from karma_web.deps import _404, booklet_or_404, DB, marking_state, Me, need, open_exam
from karma_web.schemas import MachineDecideIn
from karma_web.state import audited, execute, load
from karma_web.workspace_ops import _evidence_for, create_region

router = APIRouter()


@router.get("/api/booklets/{bid}/proposals")
def proposals(bid: int, u: Me, s: DB):
    need(u, "review_answers")
    b = booklet_or_404(s, bid, u)
    e = s.get(Exam, b.exam_id)
    # raises Hidden -> 403 unless the admin enabled AI suggestions for this examination with an authorisation
    return shadow_store.for_examiner(s, b.booklet_id, e.ai_authorisation_ref if e.ai_suggestions else None)


@router.post("/api/booklets/{bid}/ai-evaluate")
def ai_evaluate(bid: int, u: Me, s: DB):
    """Teacher-initiated: recompute machine step suggestions from every examiner-confirmed transcription.
    Only for examinations with AI suggestions enabled. Never changes marks."""
    need(u, "initiate_ai")
    st = marking_state(s, bid, u)
    if not st.exam.ai_suggestions:
        raise HTTPException(409, "AI suggestions are not enabled for this examination (admin setting)")
    open_exam(s, st.exam.id)
    regs = s.scalars(select(Region).where(Region.booklet_id == st.booklet.id, Region.removed_by.is_(None))).all()
    n = 0
    with audited(s) as log:
        for g in regs:
            t = s.scalars(select(Transcription).where(Transcription.region_id == g.id,
                                                      Transcription.source == "examiner")
                          .order_by(Transcription.id.desc())).first()
            if t and t.text.strip():
                n += shadow_store.propose_maths(s, log, st.booklet.booklet_id, st.scheme, g.question_id,
                                                g.option_id, t.text)
        log.append(u.username, "ai_evaluation_requested", booklet_id=st.booklet.booklet_id, proposals=n)
    return shadow_store.for_examiner(s, st.booklet.booklet_id, st.exam.ai_authorisation_ref)


def _ai_exam(s: Session, b: Booklet) -> Exam:
    e = s.get(Exam, b.exam_id)
    if not e.ai_suggestions:
        raise HTTPException(409, "AI suggestions are not enabled for this examination (admin setting): "
                                 "evaluate in the full evaluation screen")
    return e


@router.post("/api/booklets/{bid}/auto-score")
def auto_score(bid: int, u: Me, s: DB):
    need(u, "initiate_ai")
    b = booklet_or_404(s, bid, u)
    _ai_exam(s, b)
    open_exam(s, b.exam_id)
    if processing.auto_score(s, b.id) is None:
        raise HTTPException(409, "no active scheme, or scoring failed (see the audit log)")
    s.commit()
    return machine_review(bid, u, s)


@router.get("/api/booklets/{bid}/machine-review")
def machine_review(bid: int, u: Me, s: DB):
    need(u, "review_answers")
    b = booklet_or_404(s, bid, u)
    e = _ai_exam(s, b)
    st = load(s, b)
    views = processing.page_views(s, b.id)
    rows = s.scalars(select(MachineScore).where(MachineScore.booklet_id == b.id).order_by(MachineScore.id)).all()
    row = autoscore.active_scheme(s, b.exam_id)
    scheme = schemes_io.load(row.doc, row.author, row.status, row.reviewer, row.signer, row.fingerprint) if row else None
    stale = bool(rows) and row is not None and any(r.scheme_id != row.id for r in rows)
    items = []
    for r in rows:
        stp = scheme.question(r.question_id).option(r.option_id).step(r.step_id) if scheme and not stale else None
        v = views.get((r.page_no, r.revision)) if r.page_no else None
        items.append({"id": r.id, "question_id": r.question_id, "option_id": r.option_id, "step_id": r.step_id,
                      "description": stp.description if stp else "", "max_marks": str(stp.ticks * scheme.tick) if stp else "",
                      "suggestion": r.suggestion, "marks": str(r.ticks * scheme.tick) if scheme else "",
                      "confidence": r.confidence, "needs_teacher": r.needs_teacher, "reason": r.reason,
                      "page_no": r.page_no, "revision": r.revision, "box": r.box, "line": r.line,
                      "view_sha": v.view_sha if v else None, "status": r.status, "decided_by": r.decided_by})
    draft = sum(r.ticks for r in rows if r.suggestion == "award") * (scheme.tick if scheme else 0)
    return {"booklet_id": b.booklet_id, "roll_number": b.roll_number, "threshold": e.review_threshold,
            "released": st.capture.released, "marking_started": st.ws is not None, "stale": stale,
            "model_version": autoscore.MODEL_VERSION, "machine_draft_total": str(draft),
            "max_total": str(schemes_io.max_ticks(scheme, row.doc) * scheme.tick) if scheme else None,
            "counts": {"needs_teacher": sum(1 for r in rows if r.needs_teacher and r.status == "open"),
                       "confident_open": sum(1 for r in rows if not r.needs_teacher and r.status == "open"),
                       "decided": sum(1 for r in rows if r.status != "open")},
            "items": items,
            "note": "Machine suggestions are drafts. Only the teacher's decisions become marks; "
                    "confidence is the reading model's own and is not yet calibrated against teacher marks."}


def _teacher_decides(s: Session, u: User, b: Booklet, r: MachineScore, decision: str, reason: str) -> None:
    """Record the TEACHER's decision for one step through the normal command path (region + ws_step)."""
    st = load(s, b)
    if st.ws is None:
        if not st.capture.released:
            raise HTTPException(409, "the scanner has not sent this answer sheet yet (page checks not complete)")
        row = autoscore.active_scheme(s, b.exam_id)
        if row is None or row.id != r.scheme_id:
            raise HTTPException(409, "the scheme changed since scoring: run AI evaluation again")
        st, _ = execute(s, b, "start_marking", {"scheme_id": row.id}, u.username)
    if st.scheme_row.id != r.scheme_id:
        raise HTTPException(409, "the scheme changed since scoring: run AI evaluation again")
    if not _evidence_for(s, st, r.question_id, r.option_id):
        if not r.box:
            raise HTTPException(422, "the machine did not find this answer: draw it in the full evaluation screen")
        create_region(s, st, u, r.page_no, r.revision, tuple(r.box), r.question_id, r.option_id, uuid.uuid4().hex,
                      st.ws.revision(r.question_id), "region_from_machine_location", machine_score_id=r.id)
        st = load(s, b)
    st, _ = execute(s, b, "ws_step", {
        "op_id": uuid.uuid4().hex, "question_id": r.question_id, "option_id": r.option_id, "step_id": r.step_id,
        "decision": decision, "reason": reason, "evidence": _evidence_for(s, st, r.question_id, r.option_id),
        "expected_revision": st.ws.revision(r.question_id)}, u.username)
    with audited(s) as log:
        r.status = "accepted" if decision == r.suggestion else "changed"
        r.decided_by = u.username
        log.append(u.username, "machine_score_decided", booklet_id=b.booklet_id, machine_score_id=r.id,
                   question_id=r.question_id, step_id=r.step_id, suggestion=r.suggestion, decision=decision)


@router.post("/api/machine-scores/{mid}/decide")
def machine_decide(mid: int, body: MachineDecideIn, u: Me, s: DB):
    need(u, "mark")
    r = s.get(MachineScore, mid) or _404("machine score")
    b = booklet_or_404(s, r.booklet_id, u)
    _ai_exam(s, b)
    open_exam(s, b.exam_id)
    if body.decision == "hold" and len(body.reason.strip()) < 3:
        raise HTTPException(422, "say why the step is held")
    _teacher_decides(s, u, b, r, body.decision, body.reason or "teacher decision in snippet review")
    return machine_review(b.id, u, s)


@router.post("/api/booklets/{bid}/approve-confident")
def approve_confident(bid: int, u: Me, s: DB):
    """The teacher accepts every open confident machine suggestion as their own decision (one click)."""
    need(u, "mark")
    b = booklet_or_404(s, bid, u)
    _ai_exam(s, b)
    open_exam(s, b.exam_id)
    rows = s.scalars(select(MachineScore).where(MachineScore.booklet_id == b.id, MachineScore.status == "open",
                                                MachineScore.needs_teacher.is_(False),
                                                MachineScore.suggestion == "award")
                     .order_by(MachineScore.id)).all()
    for r in rows:
        _teacher_decides(s, u, b, r, r.suggestion,
                         f"teacher accepted machine suggestion (confidence {r.confidence:.0%})")
    return machine_review(bid, u, s)
