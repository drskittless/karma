"""Results: totals, teacher sign-off, reports, publish/return, exam results export and statistics."""

import io
from fractions import Fraction

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from karma.domain import QuestionState
from karma.export import export, format_marks
from karma.marking.totals import BookletResult, QuestionResult
from karma_web import schemes_io
from karma_web.db import Booklet, ExportRow
from karma_web.deps import booklet_or_404, DB, exam_for, marking_state, Me, need, open_exam
from karma_web.schemas import ReasonIn, SignoffIn
from karma_web.state import audited, begin_write, load
from karma_web.views import _booklet_summary, _report, _report_csv, _result, _results_rows, _stats

router = APIRouter()


@router.get("/api/booklets/{bid}/result")
def result(bid: int, u: Me, s: DB):
    need(u, "review_answers")
    st = marking_state(s, bid, u)
    return _result(st)


@router.post("/api/booklets/{bid}/signoff")
def signoff(bid: int, body: SignoffIn, u: Me, s: DB):
    need(u, "sign_off")
    st = marking_state(s, bid, u)
    open_exam(s, st.exam.id)
    try:
        submitted = BookletResult(st.booklet.booklet_id, st.scheme.version, body.scheme_fingerprint,
                                  st.scheme.tick, {
                                      q: QuestionResult(q, QuestionState(v["state"]), int(v["ticks"]),
                                                        v.get("option_id"), tuple(v.get("excluded_options", ())),
                                                        tuple(v.get("notes", ())))
                                      for q, v in body.questions.items()})
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(422, f"malformed submitted result: {e}")
    over = schemes_io.groups_over_pick(st.scheme_row.doc if st.scheme_row else {},
                                       {q for q, v in body.questions.items() if v.get("state") == "marked"})
    if over:                                             # D36/D39: never count extra parts silently
        raise HTTPException(409, "; ".join(over) + ". Mark the extra part(s) 'Not counted' (the teacher "
                            "decides which), then finalise.")
    from karma_web.state import WRITE_LOCK
    with WRITE_LOCK:
        begin_write(s)                                   # the document worker appends to the audit chain too
        st = load(s, st.booklet)                         # fresh state under the lock
        try:
            payload = export(st.capture, st.scheme, st.ws, submitted, u.username, st.audit)
        finally:
            st.audit.flush()
            s.commit()
        s.add(ExportRow(booklet_id=st.booklet.id, payload=payload, receipt_token=payload["receipt_token"],
                        last_op_seq=st.last_seq, signed_by=u.username))
        s.commit()
    return payload


@router.get("/api/booklets/{bid}/report")
def report(bid: int, u: Me, s: DB):
    need(u, "review_answers")
    st = marking_state(s, bid, u)
    ex = s.scalars(select(ExportRow).where(ExportRow.booklet_id == st.booklet.id)
                   .order_by(ExportRow.id.desc())).first()
    if ex is None:
        raise HTTPException(409, "no final result yet: the teacher has not finalised this answer sheet")
    if ex.returned_by:
        raise HTTPException(409, f"returned to the teacher by {ex.returned_by}: {ex.returned_reason}")
    if ex.last_op_seq != st.last_seq:
        raise HTTPException(409, "the booklet changed after sign-off (e.g. a rescan); review and sign off again")
    return _report(s, st, ex)


@router.get("/api/booklets/{bid}/report/download")
def report_download(bid: int, u: Me, s: DB, format: str = "csv"):
    rep = report(bid, u, s)
    name = f"karma_result_{rep['booklet_id']}"
    if format == "json":
        import json
        return Response(json.dumps(rep, indent=1, ensure_ascii=False), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    if format != "csv":
        raise HTTPException(422, "format must be csv or json")
    return Response(_report_csv(rep), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


def latest_export(s: Session, b: Booklet) -> ExportRow | None:
    return s.scalars(select(ExportRow).where(ExportRow.booklet_id == b.id).order_by(ExportRow.id.desc())).first()


@router.post("/api/booklets/{bid}/publish")
def publish(bid: int, u: Me, s: DB):
    need(u, "publish_results")
    b = booklet_or_404(s, bid, u)
    st = load(s, b)
    ex = latest_export(s, b)
    if ex is None or ex.returned_by or ex.last_op_seq != st.last_seq:
        raise HTTPException(409, "only a current, finalised evaluation can be published")
    if ex.published_by:
        raise HTTPException(409, "already published")
    from datetime import datetime, timezone
    with audited(s) as log:
        ex.published_by, ex.published_at = u.username, datetime.now(timezone.utc)
        log.append(u.username, "result_published", booklet_id=b.booklet_id, receipt_token=ex.receipt_token,
                   total=ex.payload.get("total"))
    return _booklet_summary(s, b)


@router.post("/api/booklets/{bid}/return")
def return_to_teacher(bid: int, body: ReasonIn, u: Me, s: DB):
    need(u, "publish_results")
    b = booklet_or_404(s, bid, u)
    ex = latest_export(s, b)
    if ex is None or ex.returned_by:
        raise HTTPException(409, "no finalised evaluation to return")
    if ex.published_by:
        raise HTTPException(409, "already published; it cannot be returned")
    from datetime import datetime, timezone
    with audited(s) as log:
        ex.returned_by, ex.returned_reason, ex.returned_at = u.username, body.reason, datetime.now(timezone.utc)
        log.append(u.username, "result_returned_to_teacher", booklet_id=b.booklet_id, reason=body.reason)
    return _booklet_summary(s, b)


@router.get("/api/exams/{eid}/results")
def exam_results(eid: int, u: Me, s: DB, format: str = "json"):
    need(u, "view_stats")
    e = exam_for(s, u, eid)
    rows = _results_rows(s, e)
    for row in rows:
        for key in ("total", "max_marks"):
            if isinstance(row[key], Fraction):
                row[key] = format_marks(row[key])
    if format == "json":
        return rows
    need(u, "export_results")
    name = f"karma_results_{e.set_id}"
    header = ["booklet_id", "roll_number", "status", "total", "max_marks", "percentage", "pass_fail",
              "finalised_by", "published_by", "published_at"]
    table = [[r[k] if r[k] is not None else "" for k in header] for r in rows]
    if format == "csv":
        import csv
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow([f"exam {e.title}", e.set_id, e.class_name, e.subject, e.session_name, e.exam_date])
        w.writerow(header)
        w.writerows(table)
        return Response(out.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    if format == "xlsx":
        from karma_web.xlsx import workbook
        return Response(workbook([header] + table, sheet="Results"),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})
    raise HTTPException(422, "format must be json, csv or xlsx")


@router.get("/api/exams/{eid}/stats")
def exam_stats(eid: int, u: Me, s: DB):
    need(u, "view_stats")
    e = exam_for(s, u, eid)
    return _stats(s, e)
