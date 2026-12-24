"""Opt-in AI suggestions: proposals, machine draft scores and the teacher snippet review."""

import base64
import io
import logging
import threading
import uuid
from dataclasses import dataclass, fields
from fractions import Fraction
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from karma.contracts import MarkRequest, MarkingService, SchemeStep, validate_result
from karma_ml.factory import MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS
from karma_web import autoscore, processing, schemes_io, shadow_store
from karma_web.db import Booklet, DocumentPage, Exam, MachineScore, Region, Transcription, User
from karma_web.deps import _404, booklet_or_404, Cfg, current_user, DB, get_cfg, marking_state, Me, need, open_exam
from karma_web.marking_service import QuestionService
from karma_web.reading import ReadingUnavailable
from karma_web.schemas import ApproveIn, MachineDecideIn, LineReadOut, MarkQuestionIn, MarkQuestionOut, MarkQuestionStepOut
from karma_web.state import WRITE_LOCK, audited, begin_write, execute, load
from karma_web.workspace_ops import _evidence_for, create_region

router = APIRouter()
log = logging.getLogger(__name__)
_one_at_a_time = threading.Lock()                # reading takes many seconds of every CPU core
_UPRIGHT = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180, 4: Image.Transpose.FLIP_TOP_BOTTOM,
            5: Image.Transpose.TRANSPOSE, 6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
            8: Image.Transpose.ROTATE_90}         # EXIF orientation tag -> how to turn the photo


def _check_access(request: Request) -> None:
    with request.app.state.sessions() as s:
        need(current_user(s, request.headers.get("authorization")), "review_answers")
    if _one_at_a_time.locked():             # refuse before reading tens of megabytes; mark_question checks again
        raise HTTPException(503, "another answer is being marked; try again shortly")


class _MarkQuestionRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def bounded(request: Request):
            await run_in_threadpool(_check_access, request)         # before the large body is read
            image_limit = _image_limit(get_cfg(request))
            limit = 4 * ((image_limit + 2) // 3) + 4 * 1024 * 1024
            total = 0

            async def receive():
                nonlocal total
                message = await request.receive()
                total += len(message.get("body", b""))
                if total > limit:
                    raise HTTPException(413, "marking request is too large")
                return message

            try:
                return await handle(Request(request.scope, receive))
            except RequestValidationError as exc:
                # FastAPI's usual response includes the rejected input, which may contain the entire answer.
                details = [{"loc": error["loc"][:-1] if error["type"] == "extra_forbidden" else error["loc"],
                            "msg": error["msg"][:300], "type": error["type"]} for error in exc.errors()[:8]]
                raise HTTPException(422, details) from None

        return bounded


def _image_limit(cfg) -> int:
    return min(cfg.max_upload_mb * 1024 * 1024, MAX_IMAGE_BYTES)


def get_marking_service(cfg: Cfg) -> MarkingService:
    return QuestionService(cfg)


def _answer_png(encoded: str, limit: int) -> bytes:
    if len(encoded) > 4 * ((limit + 2) // 3):
        raise HTTPException(413, "answer image is too large")
    try:
        data = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise HTTPException(422, "answer_image must be a base64-encoded PNG or JPEG") from None
    return upright_png(data, limit)


def upright_png(data: bytes, limit: int) -> bytes:
    """The upload as an upright RGB PNG on white paper, or a 413 or 422 HTTPException."""
    if len(data) > limit:
        raise HTTPException(413, "answer image is too large")
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as img:
            if img.width * img.height > MAX_IMAGE_PIXELS:
                raise HTTPException(413, "answer image has too many pixels")
            if img.mode.startswith(("I", "F")):
                raise HTTPException(422, "16-bit images are not supported: save the image as an 8-bit PNG or JPEG")
            turn = _UPRIGHT.get(img.getexif().get(0x0112))                     # phone photos carry their rotation
            if img.has_transparency_data:                                      # clear paper is white, not black
                img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img.convert("RGBA"))
            img = img.convert("RGB")
            out = io.BytesIO()
            (img.transpose(turn) if turn is not None else img).save(out, "PNG", compress_level=1)
            return out.getvalue()
    except HTTPException:
        raise
    except Image.DecompressionBombError:
        raise HTTPException(413, "answer image has too many pixels") from None
    except Exception:                       # untrusted bytes: damaged files and metadata fail in many ways
        raise HTTPException(422, "answer_image must be a readable PNG or JPEG") from None


def _display_mark(mark: Fraction) -> str:
    if mark.denominator == 1:
        return str(mark.numerator)
    return format(mark, ".2f") if (mark * 100).denominator == 1 else str(mark)       # never a rounded mark


def mark_question(body: MarkQuestionIn, u: Me, cfg: Cfg,
                  service: Annotated[MarkingService, Depends(get_marking_service)]) -> MarkQuestionOut:
    """Mark one standalone answer. For example, send subject `maths`, question_id `Q1`,
    question_text `2 + 2?`, max_marks `1`, steps `[{"id":"s1","description":"Sum","kind":"exact","marks":1,
    "accepted":["4"]}]`, and answer_text `4`. Alternatively send answer_image as a base64 PNG or JPEG.
    Marks are provisional and nothing is saved. 503 means the reading model is missing or busy.
    Use integer, decimal-string, or fraction-string marks in the request.
    """
    need(u, "review_answers")
    if not _one_at_a_time.acquire(blocking=False):
        raise HTTPException(503, "another answer is being marked; try again shortly")
    try:                                    # decoding is inside too: one large photo needs hundreds of megabytes
        image = _answer_png(body.answer_image, _image_limit(cfg)) if body.answer_image is not None else None
        req = MarkRequest(
            question_id=body.question_id, subject=body.subject, question_text=body.question_text,
            max_marks=Fraction(body.max_marks), answer_text=body.answer_text, answer_image=image,
            option_id=body.option_id, or_group=body.or_group,
            steps=tuple(SchemeStep(
                id=step.id, description=step.description, marks=Fraction(step.marks), kind=step.kind,
                accepted=tuple(step.accepted), requires=tuple(step.requires),
                carry_forward=step.carry_forward, check_method=step.check_method,
            ) for step in body.steps),
        )
        result = service.mark(req)
        validate_result(req, result)
        suggested = result.route == "teacher" and bool(result.marks)        # a teacher-routed total is only advice
        return MarkQuestionOut(
            question_id=result.question_id,
            marks=_display_mark(result.marks) if result.marks is not None and result.route == "auto" else None,
            suggested_marks=_display_mark(result.marks) if suggested else None,
            max_marks=_display_mark(result.max_marks), confidence=result.confidence, route=result.route,
            steps=[MarkQuestionStepOut(step=award.step_id,
                                       awarded=_display_mark(award.awarded) if result.route == "auto" else "0",
                                       suggested=_display_mark(award.awarded) if suggested else None,
                                       evidence_text=award.evidence, confidence=award.confidence, box=award.box)
                   for award in result.steps],
            reason=result.reason, model=result.model, model_version=result.model_version, threshold=result.threshold,
            timings=dict(result.timings_ms),
            lines_read=[LineReadOut(text=line.text, confidence=line.confidence)
                        for line in getattr(service, "lines_read", ())],
        )
    except HTTPException:
        raise
    except ReadingUnavailable as e:
        log.warning("mark-question: reader unavailable (%s)", type(e).__name__)
        raise HTTPException(503, "the handwriting reader is not available right now") from None
    except Exception as e:
        log.error("mark-question: marking failed (%s)", type(e).__name__)      # never the answer or the message
        return MarkQuestionOut(question_id=body.question_id, marks=None, max_marks=_display_mark(Fraction(body.max_marks)),
                               confidence=0.0, route="teacher", steps=[], reason="Marking service failed",
                               model="", model_version="", threshold=1.0, timings={})
    finally:
        _one_at_a_time.release()


router.add_api_route("/api/mark-question", mark_question, methods=["POST"], route_class_override=_MarkQuestionRoute)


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
    scored = processing.auto_score(s, b.id, lambda: processing.being_read(s, b.id))   # asked under the write lock
    if scored is False:
        raise HTTPException(409, "this booklet is waiting to be read or being read: score again when it is done")
    if scored is None:
        raise HTTPException(409, "no active scheme, or scoring failed (see the audit log)")
    s.commit()
    return machine_review(bid, u, s)


@router.get("/api/booklets/{bid}/machine-review")
def machine_review(bid: int, u: Me, s: DB):
    need(u, "review_answers")
    b = booklet_or_404(s, bid, u)
    e = _ai_exam(s, b)
    st = load(s, b)
    reading = processing.being_read(s, b.id)      # before the rows: once False, they are the finished ones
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
            "released": st.capture.released, "marking_started": st.ws is not None, "stale": stale, "reading": reading,
            "model_version": autoscore.MODEL_VERSION, "machine_draft_total": str(draft),
            "max_total": str(schemes_io.max_ticks(scheme, row.doc) * scheme.tick) if scheme else None,
            "counts": {"needs_teacher": sum(1 for r in rows if r.needs_teacher and r.status == "open"),
                       "confident_open": sum(1 for r in rows if not r.needs_teacher and r.status == "open"),
                       "decided": sum(1 for r in rows if r.status != "open")},
            "items": items,
            "note": "Machine suggestions are drafts. One becomes a mark only when the teacher decides; "
                    "confidence is the reading model's own and is not yet calibrated against teacher marks."}


@dataclass(frozen=True)
class _Seen:
    """The machine row the teacher is deciding, copied before any write. The document worker may score again at any
    moment: an ORM row then reloads as deleted, or (SQLite reuses ids) as another step."""
    id: int
    scheme_id: int
    question_id: str
    option_id: str
    step_id: str
    suggestion: str
    page_no: int | None
    revision: int | None
    box: list | None
    confidence: float
    view_sha: str | None              # the page image the box belongs to (None: no page)


def _page_images(s: Session, b: Booklet) -> dict[tuple[int, int], str]:
    """(page, revision) -> the image each current page shows now. Columns only: a cached row may be out of date."""
    d = processing.booklet_document(s, b.id)
    if d is None:
        return {}
    current = {(p.page_no, p.revision) for p in load(s, b).capture.current()}
    q = select(DocumentPage.page_no, DocumentPage.revision, DocumentPage.view_sha).where(DocumentPage.document_id == d.id)
    return {(page, rev): sha for page, rev, sha in s.execute(q) if (page, rev) in current}


def _seen(s: Session, b: Booklet, *where) -> tuple[list[_Seen], dict[tuple[int, int], str]]:
    """The booklet's matching rows and its page images, read in one locked step so that a box and its image agree."""
    with WRITE_LOCK:
        begin_write(s)
        images = _page_images(s, b)
        rows = s.scalars(select(MachineScore).where(MachineScore.booklet_id == b.id, *where).order_by(MachineScore.id)
                         .execution_options(populate_existing=True)).all()
        seen = [_Seen(view_sha=images.get((r.page_no, r.revision)),
                      **{f.name: getattr(r, f.name) for f in fields(_Seen) if f.name != "view_sha"}) for r in rows]
        s.commit()                                   # nothing written: only releases the database
    return seen, images


def _still_open(s: Session, b: Booklet, seen: _Seen) -> bool:
    """Whether the row is still the same step with the same suggestion, undecided, on the same page image."""
    with WRITE_LOCK:
        begin_write(s)
        now = s.execute(select(MachineScore.question_id, MachineScore.option_id, MachineScore.step_id,
                               MachineScore.suggestion, MachineScore.status)
                        .where(MachineScore.id == seen.id, MachineScore.booklet_id == b.id)).first()
        image = _page_images(s, b).get((seen.page_no, seen.revision))
        s.commit()                                   # nothing written: only releases the database
    return (now is not None and image == seen.view_sha
            and tuple(now) == (seen.question_id, seen.option_id, seen.step_id, seen.suggestion, "open"))


def _teacher_decides(s: Session, u: User, b: Booklet, r: _Seen, decision: str, reason: str) -> bool:
    """Record the TEACHER's decision for one step through the normal command path (region + ws_step). False, with
    nothing written, if the row changed since it was read. The writes use only the copy `r`, so a rescore after this
    check cannot move the decision to another step."""
    if not _still_open(s, b, r):
        return False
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
                      st.ws.revision(r.question_id), "region_from_machine_location", view_sha=r.view_sha,
                      machine_score_id=r.id)
        st = load(s, b)
    st, _ = execute(s, b, "ws_step", {
        "op_id": uuid.uuid4().hex, "question_id": r.question_id, "option_id": r.option_id, "step_id": r.step_id,
        "decision": decision, "reason": reason, "evidence": _evidence_for(s, st, r.question_id, r.option_id),
        "expected_revision": st.ws.revision(r.question_id)}, u.username)
    with audited(s) as log:
        # the worker may have scored again: update the current row for this same step, if any
        row = s.scalars(select(MachineScore).where(
            MachineScore.booklet_id == b.id, MachineScore.scheme_id == r.scheme_id,
            MachineScore.question_id == r.question_id, MachineScore.option_id == r.option_id,
            MachineScore.step_id == r.step_id).execution_options(populate_existing=True)).first()
        if row is not None:
            row.status, row.decided_by = "accepted" if decision == r.suggestion else "changed", u.username
        log.append(u.username, "machine_score_decided", booklet_id=b.booklet_id, machine_score_id=r.id,
                   question_id=r.question_id, step_id=r.step_id, suggestion=r.suggestion, decision=decision)
    return True


@router.post("/api/machine-scores/{mid}/decide")
def machine_decide(mid: int, body: MachineDecideIn, u: Me, s: DB):
    need(u, "mark")
    row = s.get(MachineScore, mid) or _404("machine score")
    b = booklet_or_404(s, row.booklet_id, u)
    seen, _ = _seen(s, b, MachineScore.id == mid)
    r = seen[0] if seen else _404("machine score")
    _ai_exam(s, b)
    open_exam(s, b.exam_id)
    if body.decision == "hold" and len(body.reason.strip()) < 3:
        raise HTTPException(422, "say why the step is held")
    if body.view_sha is not None and body.view_sha != r.view_sha:
        raise HTTPException(409, "this page was turned since your screen loaded: reload and check this step again")
    if not _teacher_decides(s, u, b, r, body.decision, body.reason or "teacher decision in snippet review"):
        raise HTTPException(409, "the machine scores changed while you were deciding: reload the page and check "
                                 "this step again")
    return machine_review(b.id, u, s)


@router.post("/api/booklets/{bid}/approve-confident")
def approve_confident(bid: int, u: Me, s: DB, body: ApproveIn | None = None):
    """The teacher accepts every open confident machine suggestion as their own decision (one click)."""
    need(u, "mark")
    b = booklet_or_404(s, bid, u)
    _ai_exam(s, b)
    open_exam(s, b.exam_id)
    seen, images = _seen(s, b, MachineScore.status == "open", MachineScore.needs_teacher.is_(False),
                         MachineScore.suggestion == "award")          # all copied before the first write
    if body is not None and body.pages is not None:
        sent = {(p.page_no, p.revision) for p in body.pages}
        if (any(images.get((p.page_no, p.revision)) != p.view_sha for p in body.pages)
                or any(r.page_no and (r.page_no, r.revision) not in sent for r in seen)):
            raise HTTPException(409, "a page was turned or the drafts changed since your screen loaded: "
                                     "reload and check again")
    for r in seen:
        _teacher_decides(s, u, b, r, r.suggestion,          # a row that changed meanwhile is left for the teacher
                         f"teacher accepted machine suggestion (confidence {r.confidence:.0%})")
    return machine_review(bid, u, s)
