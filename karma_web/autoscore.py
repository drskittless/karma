"""Machine draft scoring for teacher snippet review (user decision 2026-12-19: the teacher approves every sheet).

For each step of the active scheme the machine proposes award / no award / none with a confidence:
  1. answer location: the question number read on the page (same rule as region suggestions); the answer runs to the
     next question number on that page or the page bottom;
  2. reading: for maths-routed exams the maths reader's lines (DocumentPage.maths_lines: LaTeX turned into linear
     text by karma.scoring.latex; unsupported notation gives empty text and goes to the teacher), otherwise, or when
     the maths reader did not read the area, the raw PP-OCRv5 lines inside that area (their own confidence). MCQ
     option letters are always read from the PP-OCR lines;
  3. check: karma.scoring.maths.verify_step against the step's "Auto-check value" from the scheme.

Safeguards (CLAUDE.md): only "award" can ever be confident. A machine "no award" always goes to the teacher, because an
OCR misreading must never take marks away silently. OR questions, steps without an auto-check value, answers not
found, questions found twice and steps whose prerequisites are not confident all go to the teacher. So does every step
of an answer whose maths reading is incomplete: a page it touches lost a line (a failed, blank or zero-confidence
reading), a maths read of it was tried and did not finish, or only some of its pages were read. The PP-OCR fallback
stays for answers no maths read was tried on.
Draft rows only become marks when a teacher decides (ordinary ws_step operations with the teacher's name). Auto-marking
(mark_confirmed_region) is separate and off by default for each exam.
The confidence is the OCR model's own line confidence; it has not yet been calibrated against teacher marks. A maths
reader award is confident only when its mean token probability reaches max(exam threshold, KARMA_MATHS_MIN_CONF) and
its lowest token probability reaches KARMA_MATHS_MIN_TOKEN (provisional values until T037 calibrates them).
"""
from __future__ import annotations

import io
import json
import re
import time
from dataclasses import asdict, fields
from time import perf_counter_ns
from uuid import uuid4

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from karma.contracts.fake import FakeMarkingService
from karma.contracts.marking import validate_result
from karma.contracts.scheme_adapter import from_scheme
from karma.marking.scheme import Scheme, SchemeError
from karma.marking.workspace import AUTO_MARK_ACTOR
from karma.scoring import maths
from karma_web import processing, reading, storage
from karma_web.config import Settings
from karma_web.db import Booklet, Exam, MachineScore, Region, SchemeRow
from karma_web.marking_service import QuestionService
from karma_web.state import WRITE_LOCK, begin_write, execute, load

MODEL_VERSION = "autoscore-1 (pp-ocrv5 lines + m12 maths check)"

marking_service = FakeMarkingService()             # used when KARMA_AUTO_MARKER is "fake"
READ_ATTEMPTS = 3                                  # for a busy reader
BUSY_WAIT_S = 2.0
MAX_PASSES = 3                                     # evaluations when the answer's context changes meanwhile
BUSY_REASON = "The answer reader was busy, so this answer was not marked automatically"
UNAVAILABLE_REASON = "The answer reader is not available, so this answer was not marked automatically"


def _auto_context(s, st, region, settings, drawn_view_sha=None):
    qid = region.question_id
    ws = st.ws
    if (not st.exam.auto_mark or st.exam.closed_by or region.removed_by or ws is None
            or not st.capture.released or st.capture.check()
            or qid in ws.referred or qid in ws.blank_confirmed or qid in ws.not_counted
            or qid in ws.adjudicated or any(key[0] == qid for key in ws.marks)):
        return None
    pages = st.capture.current()
    current = {(p.page_no, p.revision): p for p in pages}
    page = current.get((region.page_no, region.revision))
    if page is None:
        return None
    regs = s.scalars(select(Region).where(Region.booklet_id == st.booklet.id, Region.question_id == qid,
                                         Region.removed_by.is_(None)).order_by(Region.id)).all()
    region_ids = [r.id for r in regs if (r.page_no, r.revision) in current]
    views = processing.page_views(s, st.booklet.id)
    view = views.get((page.page_no, page.revision))
    areas = processing.answer_areas(pages, views, {qid})
    multiple = len(region_ids) != 1 or len(areas) > 1 or any(
        a["continued"] or (a["page_no"], a["revision"]) != (page.page_no, page.revision) for a in areas)
    subject_name = st.exam.subject.strip().lower()
    subject = "maths" if st.exam.reader_kind() == "maths" else "english" if subject_name == "english" else "theory"
    question = next(q for q in st.scheme_row.doc["questions"] if q["id"] == qid)
    unread = any(key not in views for key in current)
    if settings.auto_marker == "real":             # a page stored without any text reading is unread too
        blank = st.capture.confirmed_blanks           # a rescan with writing on it is no longer blank
        unread = unread or any(views[key].text_source == "none" and not (p.blank_suspected and key[0] in blank)
                               for key, p in current.items() if key in views)
    return dict(question_id=qid, option_id=region.option_id, region_id=region.id, region_ids=region_ids,
                evidence=[list(page.key)], box=[region.x, region.y, region.w, region.h],
                view_sha=view.view_sha if view and view.image_sha == page.checksum else None,
                scheme_id=st.scheme_row.id, scheme_fingerprint=st.scheme.fingerprint,
                signed_fingerprint=st.scheme_row.fingerprint, expected_revision=ws.revision(qid),
                subject=subject, question_text=question.get("title", ""), set_id=st.exam.set_id, multiple=multiple,
                unread=unread, drawn_view_sha=drawn_view_sha,
                turned=drawn_view_sha not in (None, processing.shown_sha(page, view)))


def _review_result(s, scheme, ctx, timing, settings):
    """Return the result for replay and either all step decisions or a teacher referral."""
    result_data = None
    if ctx["multiple"]:
        return None, [], "Answer spans multiple or ambiguous regions"
    if ctx["unread"]:
        return None, [], "A page has not been read yet, so the answer may continue there"
    if ctx["turned"]:                              # the box no longer fits: never crop or mark it
        return None, [], "The page was turned after the answer region was drawn: remove the region and draw it again"
    if len(scheme.question(ctx["question_id"]).options) != 1:
        return None, [], "OR question requires teacher review"
    if ctx["signed_fingerprint"] != ctx["scheme_fingerprint"]:
        return None, [], "Signed scheme fingerprint has changed"
    if not ctx["view_sha"]:
        return None, [], "Oriented scan view is unavailable"
    try:
        png, _ = storage.read(s, ctx["view_sha"])
        x, y, w, h = ctx["box"]
        with Image.open(io.BytesIO(png)) as img:
            width, height = img.size
            bounds = (int(x * width), int(y * height), min(width, int((x + w) * width)),
                      min(height, int((y + h) * height)))
            if bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
                return None, [], "Answer crop is empty"
            buf = io.BytesIO()
            img.crop(bounds).save(buf, "PNG")
        req = from_scheme(scheme, ctx["question_id"], set_id=ctx["set_id"], subject=ctx["subject"],
                          question_text=ctx["question_text"], option_id=ctx["option_id"], answer_image=buf.getvalue())
    except (SchemeError, ValueError) as exc:
        return None, [], f"Could not build mark request: {exc}"
    except (OSError, KeyError) as exc:
        return None, [], f"Could not prepare answer ({type(exc).__name__})"
    finally:
        s.rollback()                               # no read transaction is held during inference
    for attempt in range(1, READ_ATTEMPTS + 1):
        started = perf_counter_ns()
        try:                                       # a real service keeps reader errors: a new one every time
            service = QuestionService(settings) if settings.auto_marker == "real" else marking_service
            result = service.mark(req)
            break
        except reading.ReadingBusy:
            if attempt == READ_ATTEMPTS:
                return None, [], BUSY_REASON
        except reading.ReadingUnavailable:
            return None, [], UNAVAILABLE_REASON
        except Exception as exc:
            return None, [], f"Marking service failed ({type(exc).__name__})"
        finally:
            timing["service_ms"] = (perf_counter_ns() - started) / 1_000_000
        time.sleep(BUSY_WAIT_S)
    try:
        validate_result(req, result)
        if result.route not in ("auto", "teacher"):
            raise ValueError("unknown route")
        texts = [result.model, result.model_version, result.reason, *(a.evidence for a in result.steps)]
        if not all(isinstance(value, str) for value in texts):
            raise ValueError("model metadata and evidence must be text")
        result_data = {f.name: getattr(result, f.name) for f in fields(result) if f.name != "timings_ms"}
        result_data.update(marks=str(result.marks) if result.marks is not None else None,
                           max_marks=str(result.max_marks),
                           steps=[{**asdict(a), "awarded": str(a.awarded)} for a in result.steps])
        result_data = json.loads(json.dumps(result_data, allow_nan=False))
    except (ValueError, TypeError, AttributeError):
        return None, [], "Marking service returned an invalid result"
    if result.route == "teacher":
        return result_data, [], result.reason or "Marking service requested teacher review"
    if not all(value.strip() for value in texts) or not result.threshold or result.confidence <= result.threshold:
        return result_data, [], "Automatic result lacks evidence, model metadata or confidence above its threshold"
    awards = {a.step_id: a.awarded for a in result.steps}
    if set(awards) != {step.id for step in req.steps} or not awards or result.marks is None:
        return result_data, [], "Automatic result does not decide every step"
    for step in req.steps:
        award = awards[step.id]
        if (award not in (0, step.marks)
                or (award and not step.carry_forward and any(not awards.get(p) for p in step.requires))):
            return result_data, [], "Automatic result cannot be represented under the signed scheme"
    return result_data, [[a.step_id, "award" if a.awarded else "no_award"] for a in result.steps], result.reason


def mark_confirmed_region(s, booklet, region_id, revision, settings, view_sha=None):
    """Evaluate outside the write lock; apply the snapshot only if it is still current. If it changed but the answer
    can still be auto-marked, evaluate the new one. Any workspace operation on the question since the region was
    confirmed (`revision`) drops the item, as does its removal. `view_sha` is the page image the box was drawn on:
    if the page shows another one, the question is referred."""
    if booklet is None:
        return
    pk = booklet.id
    with WRITE_LOCK:
        s.expire_all()
        region = s.get(Region, region_id)
        if region is None or region.booklet_id != pk or (booklet := s.get(Booklet, pk)) is None:
            return
        st = load(s, booklet)
        if (ctx := _auto_context(s, st, region, settings, view_sha)) is None or ctx["expected_revision"] != revision:
            return
    for _ in range(MAX_PASSES):
        timing = {}
        result, decisions, reason = _review_result(s, st.scheme, ctx, timing, settings)
        with WRITE_LOCK:
            s.rollback()
            begin_write(s)      # the document worker is another process: hold the database, not only this lock
            try:
                s.expire_all()
                region = s.get(Region, region_id)
                if region is None or region.booklet_id != pk or (booklet := s.get(Booklet, pk)) is None:
                    return
                st = load(s, booklet)
                latest = _auto_context(s, st, region, settings, view_sha)
                if latest is None or latest["expected_revision"] != revision:
                    return
                if latest == ctx:
                    execute(s, booklet, "ws_auto_mark", {
                        **ctx, "op_id": uuid4().hex, "route": "auto" if decisions else "teacher", "reason": reason,
                        "result": result, "decisions": decisions,
                    }, AUTO_MARK_ACTOR, **timing)
                    return
                ctx = latest
            finally:
                s.rollback()    # releases the database unless execute committed; never held during inference


def maths_version(model: str) -> str:
    """MachineScore.model_version for a step scored from maths reader lines (String(64))."""
    return f"autoscore-2 ({model} + m12)"[:64]


def active_scheme(s: Session, exam_id: int) -> SchemeRow | None:
    return s.scalars(select(SchemeRow).where(SchemeRow.exam_id == exam_id, SchemeRow.status == "signed")
                     .order_by(SchemeRow.id.desc())).first()


def _locate(s: Session, booklet: Booklet, pages, qids: set[str]) -> dict[str, list[dict]]:
    """Question id -> answer areas (start areas first). Continuation pages add their lines to the answer they continue;
    the snippet shows where the answer starts."""
    found: dict[str, list[dict]] = {}
    for a in processing.answer_areas(pages, processing.page_views(s, booklet.id), qids):
        starts = found.setdefault(a["question_id"], [])
        if a["continued"] and starts:
            starts[-1]["lines"] = starts[-1]["lines"] + a["lines"]
            starts[-1]["maths_incomplete"] = (starts[-1]["maths_incomplete"] or a["maths_incomplete"]   # or one part
                                              or (starts[-1]["maths_lines"] is None) != (a["maths_lines"] is None))
            if a.get("maths_lines") is not None:
                starts[-1]["maths_lines"] = (starts[-1].get("maths_lines") or []) + a["maths_lines"]
            starts[-1].setdefault("continued_on", []).append(a["page_no"])
        elif not a["continued"]:
            starts.append(dict(a))
    return found


def score_booklet(s: Session, log, booklet: Booklet, capture_pages, row: SchemeRow, scheme: Scheme,
                  marked: set[tuple[str, str, str]] = frozenset()) -> dict:
    """Replace this booklet's machine rows, keeping those the teacher decided whose mark still stands (`marked` =
    current workspace mark keys; a rescan removes marks, so those steps are scored again). Returns counts."""
    exam = s.get(Exam, booklet.exam_id)
    threshold = exam.review_threshold
    cfg = Settings()
    maths_conf = max(threshold, cfg.maths_min_conf)
    versions: set[str] = set()
    decided = set()
    for m in s.scalars(select(MachineScore).where(MachineScore.booklet_id == booklet.id)).all():
        key = (m.question_id, m.option_id, m.step_id)
        if m.status != "open" and key in marked and m.scheme_id == row.id:
            decided.add(key)
        else:
            s.delete(m)
    s.flush()
    areas = _locate(s, booklet, capture_pages, {q.id for q in scheme.questions})
    out = {"steps": 0, "needs_teacher": 0, "confident": 0}
    for q in scheme.questions:
        cand = areas.get(q.id, [])
        area = cand[0] if cand else None
        for opt in q.options:
            confident: set[str] = set()
            for step in opt.steps:
                if (q.id, opt.id, step.id) in decided:
                    continue
                sug, conf, line, low, version = "none", 0.0, "", None, MODEL_VERSION
                if len(q.options) > 1:
                    reason = "OR question: the teacher decides which option is marked"
                elif area is None:
                    reason = "answer not found: no question number read on the pages (check, or mark not attempted)"
                elif len(cand) > 1:
                    reason = f"question number found {len(cand)} times (rough work?): the teacher chooses the answer"
                elif not step.check_result:
                    reason = "no automatic check value for this step in the scheme"
                elif step.check_method != "choice" and area.get("maths_lines"):    # maths reader lines
                    sug, conf, line, low, reason = _maths(area["maths_lines"], step.check_result, step.check_method)
                    version = maths_version(area["maths_lines"][0].get("model", "maths reader"))
                elif not area["lines"]:
                    reason = "nothing could be read in the answer area"
                elif step.check_method == "choice":           # MCQ: compare the option letter written
                    sug, conf, line, reason = _choice(area["lines"], step.check_result)
                else:
                    best = None
                    for ln in area["lines"]:
                        v = maths.verify_step(ln["text"], step.check_result, step.check_method)
                        if v.status is maths.Status.EVIDENCED and (
                                best is None or ln["confidence"] > best[1]["confidence"]):
                            best = (v, ln)
                    if best:
                        v, ln = best
                        clash = _contradiction(area["lines"], ln, step.check_result)
                        sug, conf, line = "none" if clash else "award", float(ln["confidence"]), ln["text"]
                        reason = clash or v.reason
                    else:
                        confs = [ln["confidence"] for ln in area["lines"]]
                        sug, conf = "no_award", float(sum(confs) / len(confs))
                        reason = f"value {step.check_result} not found in the reading (could be a misreading)"
                if area and area["maths_incomplete"]:     # the lost line may disagree with every line that was read
                    sug, reason = "none", "a line on this page could not be read: the teacher reads the answer"
                prereq_ok = all(pid in confident for pid in step.prerequisites)
                needs = sug != "award" or conf < threshold or not prereq_ok
                via_maths = version != MODEL_VERSION
                if via_maths and sug == "award" and (conf < maths_conf or low is None or low < cfg.maths_min_token):
                    needs = True
                    reason += (f"; reader confidence below the maths cut-off ({maths_conf:.2f} mean, "
                               f"{cfg.maths_min_token:.2f} lowest token)")
                if sug == "award" and not prereq_ok:
                    reason += "; a prerequisite step is not confident"
                if not needs:
                    confident.add(step.id)
                s.add(MachineScore(booklet_id=booklet.id, scheme_id=row.id, question_id=q.id, option_id=opt.id,
                                   step_id=step.id, suggestion=sug, ticks=step.ticks if sug == "award" else 0,
                                   confidence=round(conf, 4), needs_teacher=needs, reason=reason[:500],
                                   page_no=area["page_no"] if area else None,
                                   revision=area["revision"] if area else None, box=area["box"] if area else None,
                                   line=line, model_version=version))
                versions.add(version)
                out["steps"] += 1
                out["needs_teacher" if needs else "confident"] += 1
    log.append("system", "machine_scored", booklet_id=booklet.booklet_id, scheme_id=row.id, threshold=threshold,
               model_version=", ".join(sorted(versions)) or MODEL_VERSION, **out)
    return out


def _maths(lines: list[dict], check: str, method: str) -> tuple[str, float, str, float | None, str]:
    """Maths reader lines in an answer area -> (suggestion, confidence, line, lowest token prob, reason).
    Award from the most confident line that verify_step evidences. Empty linear text (notation the checker does not
    support) or REFER never becomes a no-award: if no line can be checked, the teacher reads the answer."""
    best, refused, verdicts = None, 0, []
    for ln in lines:
        if not ln.get("text"):
            refused += 1
            continue
        v = maths.verify_step(ln["text"], check, method)
        if v.status is maths.Status.EVIDENCED:
            if best is None or ln["confidence"] > best[1]["confidence"]:
                best = (v, ln)
        elif v.status is maths.Status.REFER:
            refused += 1
        else:
            verdicts.append((v.reason, ln))
    if best:
        v, ln = best
        clash = _contradiction(lines, ln, check)
        if clash:
            return "none", float(ln["confidence"]), ln["text"], ln.get("min_conf"), clash
        return "award", float(ln["confidence"]), ln["text"], ln.get("min_conf"), v.reason
    extra = f"; {refused} line(s) in notation the checker does not read" if refused else ""
    if not verdicts:
        return "none", 0.0, "", None, ("maths reading could not be checked (unsupported notation): the teacher "
                                       "reads the answer")
    confs = [float(ln["confidence"]) for _, ln in verdicts]
    return ("no_award", sum(confs) / len(confs), verdicts[0][1]["text"], None,
            f"{verdicts[0][0]} (could be a misreading){extra}")


_LETTER = re.compile(r"(?:^|[\s:(\[])\(?([a-dA-D])\s*[).\]](?!\w)|(?:option|opt|ans(?:wer)?)\s*[:.\-]?\s*\(?([a-dA-D])\b|^\s*\(?([a-dA-D])\)?\s*$",
                     re.I)


def _contradiction(lines: list[dict], used: dict, check: str) -> str:
    """Another line in the area that disagrees with the evidencing one: it shares a variable with it and does not
    evidence the checked value (a different final value, or an invalid chain). '' when consistent."""
    def symbols(text):
        try:
            return {x for p in maths.parse_chain(text) for x in p.value.free_symbols}
        except Exception:
            return set()
    mine = symbols(used["text"])
    if not mine:
        return ""
    for ln in lines:
        if ln is used or not ln.get("text") or not (mine & symbols(ln["text"])):
            continue
        v = maths.verify_step(ln["text"], check, "")
        if v.status is maths.Status.NOT_EVIDENCED:
            return f"another line in the answer area disagrees ({ln['text']}: {v.reason}): the teacher decides"
    return ""


def _choice(lines: list[dict], correct: str) -> tuple[str, float, str, str]:
    """Option letters written in an MCQ answer area. Award only when every letter read is the correct one;
    a different letter, several letters or none go to the teacher (never guessed from the key)."""
    found = []
    for ln in lines:
        for m in _LETTER.finditer(ln["text"]):
            found.append(((m.group(1) or m.group(2) or m.group(3)).upper(), float(ln["confidence"]), ln["text"]))
    letters = {f[0] for f in found}
    want = correct.strip().strip("()").upper()
    if not found:
        return "none", 0.0, "", "no option letter could be read in the answer area"
    if letters == {want}:
        best = max(found, key=lambda f: f[1])
        return "award", best[1], best[2], f"option ({want}) written, matching the key"
    best = max(found, key=lambda f: f[1])
    if len(letters) > 1:
        return "no_award", best[1], best[2], f"several options read ({', '.join(sorted(letters))}): the teacher checks"
    return "no_award", best[1], best[2], f"option ({best[0]}) read, the key says ({want}) (could be a misreading)"
