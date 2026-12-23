"""Marking workspace: answer regions, suggestions, transcriptions, step decisions, remarks."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from karma_web import processing, reading, shadow_store, storage
from karma_web.db import Exam, QuestionRemark, RegionSuggestion, Transcription
from karma_web.deps import _404, booklet_or_404, Cfg, DB, marking_state, Me, need, open_exam, region_for
from karma_web.schemas import (AdjudicateIn, NotCountedIn, ReasonIn, ReferIn, RegionIn, RemarkIn, ResolveIn, StepIn,
                               SuggestionAcceptIn, TranscriptionIn, WsBase)
from karma_web.state import WRITE_LOCK, audited, execute, load
from karma_web.views import _make_suggestions, _suggestion, _workspace
from karma_web.workspace_ops import _evidence_for, create_region, invalidate_auto_marks

router = APIRouter()


@router.get("/api/booklets/{bid}/workspace")
def workspace(bid: int, u: Me, s: DB):
    need(u, "review_answers")
    st = marking_state(s, bid, u)
    return _workspace(s, st)


@router.post("/api/booklets/{bid}/regions")
def add_region(bid: int, body: RegionIn, u: Me, s: DB):
    need(u, "mark")
    st = marking_state(s, bid, u)
    create_region(s, st, u, body.page_no, body.revision, (body.x, body.y, body.w, body.h), body.question_id,
                  body.option_id, body.op_id, body.expected_revision, "region_drawn", view_sha=body.view_sha)
    return _workspace(s, load(s, st.booklet))


@router.get("/api/booklets/{bid}/suggestions")
def suggestions(bid: int, u: Me, s: DB):
    need(u, "review_answers")
    st = marking_state(s, bid, u)
    _make_suggestions(s, st)
    rows = s.scalars(select(RegionSuggestion).where(RegionSuggestion.booklet_id == st.booklet.id)
                     .order_by(RegionSuggestion.page_no, RegionSuggestion.y)).all()
    current = {(p.page_no, p.revision) for p in st.capture.current()}
    return [_suggestion(r) for r in rows if (r.page_no, r.revision) in current]


@router.post("/api/suggestions/{sid}/accept")
def accept_suggestion(sid: int, body: SuggestionAcceptIn, u: Me, s: DB):
    need(u, "mark")
    g = s.get(RegionSuggestion, sid) or _404("suggestion")
    if g.status != "open":
        raise HTTPException(409, f"suggestion already {g.status}")
    st = marking_state(s, g.booklet_id, u)
    create_region(s, st, u, g.page_no, g.revision, (g.x, g.y, g.w, g.h), g.question_id, body.option_id,
                  body.op_id, body.expected_revision, "region_accepted_from_suggestion",
                  suggestion_id=g.id, evidence=g.evidence)
    return _workspace(s, load(s, st.booklet))


@router.post("/api/suggestions/{sid}/dismiss")
def dismiss_suggestion(sid: int, u: Me, s: DB):
    need(u, "mark")
    g = s.get(RegionSuggestion, sid) or _404("suggestion")
    booklet_or_404(s, g.booklet_id, u)
    with audited(s) as log:
        s.refresh(g)
        if g.status != "open":
            raise HTTPException(409, f"suggestion already {g.status}")
        g.status, g.decided_by = "dismissed", u.username
        log.append(u.username, "region_suggestion_dismissed", suggestion_id=g.id, question_id=g.question_id)
    return _suggestion(g)


@router.post("/api/regions/{rid}/remove")
def remove_region(rid: int, body: ReasonIn, u: Me, s: DB):
    need(u, "relink")
    r, b = region_for(s, u, rid)
    with WRITE_LOCK:
        s.expire_all()
        if r.removed_by:
            raise HTTPException(409, "region already removed")
        open_exam(s, b.exam_id)
        st = load(s, b)
        if (r.page_no, r.revision) in {(p.page_no, p.revision) for p in st.capture.current()}:
            invalidate_auto_marks(s, st, r.question_id)
        with audited(s) as log:
            r.removed_by, r.removed_reason = u.username, body.reason
            log.append(u.username, "region_removed", booklet_id=b.booklet_id, region_id=r.id, reason=body.reason)
    return _workspace(s, load(s, b))


@router.post("/api/regions/{rid}/transcription")
def transcribe(rid: int, body: TranscriptionIn, u: Me, s: DB):
    need(u, "mark")
    r, b = region_for(s, u, rid)
    if r.removed_by:
        raise HTTPException(409, "region was removed")
    open_exam(s, b.exam_id)
    st = load(s, b)
    with audited(s) as log:
        s.add(Transcription(region_id=r.id, text=body.text, source="examiner", author=u.username))
        log.append(u.username, "transcription_confirmed", booklet_id=b.booklet_id, region_id=r.id,
                   chars=len(body.text))
        if st.scheme is not None and body.text.strip():
            shadow_store.propose_maths(s, log, b.booklet_id, st.scheme, r.question_id, r.option_id, body.text)
    return _workspace(s, load(s, b))


@router.post("/api/regions/{rid}/machine-reading")
def machine_reading(rid: int, u: Me, s: DB, settings: Cfg):
    need(u, "mark")
    r, b = region_for(s, u, rid)
    open_exam(s, b.exam_id)
    st = load(s, b)
    page = next((p for p in st.capture.history if p.page_no == r.page_no and p.revision == r.revision), None)
    view = processing.page_views(s, b.id).get((r.page_no, r.revision))
    png, _ = storage.read(s, view.view_sha if view else page.image_ref.removeprefix("file:"))
    maths = s.get(Exam, b.exam_id).reader_kind() == "maths" and bool(settings.maths_model)
    out = reading.read_region(png, (r.x, r.y, r.w, r.h), settings.maths_model if maths else settings.hwr_model,
                              maths=maths)
    with audited(s) as log:
        s.add(Transcription(region_id=r.id, text=out["text"], source=f"model:{out['model']}",
                            confidence=out["confidence"], author=u.username))
        log.append(u.username, "machine_reading_made", booklet_id=b.booklet_id, region_id=r.id,
                   model=out["model"], lines=len(out["lines"]))
    return {**out, "status": "unconfirmed raw reading: check it against the ink and confirm or correct it"}


@router.post("/api/booklets/{bid}/steps")
def decide_step(bid: int, body: StepIn, u: Me, s: DB):
    need(u, "mark")
    st = marking_state(s, bid, u)
    evidence = _evidence_for(s, st, body.question_id, body.option_id)
    if not evidence:
        raise HTTPException(422, "draw the answer region for this question and option first")
    st, _ = execute(s, st.booklet, "ws_step", {
        "op_id": body.op_id, "question_id": body.question_id, "option_id": body.option_id,
        "step_id": body.step_id, "decision": body.decision, "reason": body.reason, "evidence": evidence,
        "expected_revision": body.expected_revision}, u.username)
    return _workspace(s, st)


@router.post("/api/booklets/{bid}/questions/{qid}/blank")
def question_blank(bid: int, qid: str, body: WsBase, u: Me, s: DB):
    need(u, "mark")
    st = marking_state(s, bid, u)
    st, _ = execute(s, st.booklet, "ws_blank", {"op_id": body.op_id, "question_id": qid,
                                                "expected_revision": body.expected_revision}, u.username)
    return _workspace(s, st)


@router.post("/api/booklets/{bid}/questions/{qid}/refer")
def question_refer(bid: int, qid: str, body: ReferIn, u: Me, s: DB):
    need(u, "refer")
    st = marking_state(s, bid, u)
    st, _ = execute(s, st.booklet, "ws_refer", {"op_id": body.op_id, "question_id": qid, "reason": body.reason,
                                                "expected_revision": body.expected_revision}, u.username)
    return _workspace(s, st)


@router.post("/api/booklets/{bid}/questions/{qid}/not-counted")
def question_not_counted(bid: int, qid: str, body: NotCountedIn, u: Me, s: DB):
    """D39: the teacher marks an extra part of an 'any k of n' question as not counted (or counts it again)."""
    need(u, "mark")
    st = marking_state(s, bid, u)
    meta = next((q for q in st.scheme_row.doc.get("questions", []) if q["id"] == qid), None)
    if not meta or not meta.get("group"):
        raise HTTPException(422, f"{qid} is not part of an 'answer any' question")
    try:
        st, _ = execute(s, st.booklet, "ws_not_counted", {"op_id": body.op_id, "question_id": qid,
                                                          "reason": body.reason, "counted": body.counted,
                                                          "expected_revision": body.expected_revision}, u.username)
    except ValueError as err:
        raise HTTPException(422, str(err))
    return _workspace(s, st)


@router.post("/api/booklets/{bid}/questions/{qid}/resolve")
def question_resolve(bid: int, qid: str, body: ResolveIn, u: Me, s: DB):
    need(u, "adjudicate")
    st = marking_state(s, bid, u)
    st, _ = execute(s, st.booklet, "ws_resolve", {"op_id": body.op_id, "question_id": qid, "note": body.note,
                                                  "expected_revision": body.expected_revision}, u.username)
    return _workspace(s, st)


@router.post("/api/booklets/{bid}/questions/{qid}/adjudicate-option")
def question_adjudicate(bid: int, qid: str, body: AdjudicateIn, u: Me, s: DB):
    need(u, "adjudicate")
    st = marking_state(s, bid, u)
    st, _ = execute(s, st.booklet, "ws_adjudicate", {"op_id": body.op_id, "question_id": qid,
                                                     "option_id": body.option_id, "note": body.note,
                                                     "expected_revision": body.expected_revision}, u.username)
    return _workspace(s, st)


@router.post("/api/booklets/{bid}/questions/{qid}/remark")
def remark(bid: int, qid: str, body: RemarkIn, u: Me, s: DB):
    need(u, "mark")
    st = marking_state(s, bid, u)
    open_exam(s, st.exam.id)
    st.scheme.question(qid)
    with audited(s) as log:
        s.add(QuestionRemark(booklet_id=st.booklet.id, question_id=qid, text=body.text, author=u.username))
        log.append(u.username, "remark_saved", booklet_id=st.booklet.booklet_id, question_id=qid,
                   chars=len(body.text))
    return _workspace(s, load(s, st.booklet))
