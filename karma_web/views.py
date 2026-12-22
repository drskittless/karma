"""Serialisers: database rows and state objects to the JSON shapes the frontend reads."""

import io
from fractions import Fraction

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from karma.access import Role
from karma.export import format_marks
from karma.marking.totals import compute
from karma.marking.workspace import AUTO_MARK_ACTOR
from karma_web import processing, schemes_io
from karma_web.db import (Booklet, Document, DocumentPage, Exam, ExamAssignment, ExportRow, Operation, QuestionRemark,
                          Region, RegionSuggestion, RescanRequest, SchemeRow, Transcription, User)
from karma_web.errors import _disc
from karma_web.state import BookletState, audited, load


def _user(u: User) -> dict:
    return {"username": u.username, "display_name": u.display_name, "role": u.role}


def _user_admin(s: Session, u: User) -> dict:
    exams = [a.exam_id for a in s.scalars(select(ExamAssignment).where(ExamAssignment.user_id == u.id)).all()]
    return {"id": u.id, **_user(u), "active": u.active, "needs_review": u.needs_review,
            "review_note": u.review_note, "exam_ids": exams}


def _exam_view(s: Session, u: User, e: Exam, schemes: list, booklets: int | None) -> dict:
    out = {**_exam(e), "schemes": schemes, "documents": _ref_docs(s, e.id)}
    if booklets is not None:
        out["booklets"] = booklets
    if u.role == Role.ADMIN.value:                           # so the admin sees exams nobody can work on
        rows = s.execute(select(User.role).join(ExamAssignment, ExamAssignment.user_id == User.id)
                         .where(ExamAssignment.exam_id == e.id, User.active.is_(True))).scalars().all()
        out["assigned"] = {"teacher": rows.count(Role.TEACHER.value), "scanner": rows.count(Role.SCANNER.value)}
    if u.role == Role.SCANNER.value:                         # scanners: no answer key, scheme or marks
        out.update(schemes=[], documents={}, scheme_pdf_sha=None, scheme_text_chars=0)
    return out


def _file_owner(s: Session, sha: str) -> tuple[int, str] | None:
    """Which examination (and kind of document) a stored file belongs to, for access checks."""
    d = s.scalars(select(Document).where(Document.sha256 == sha)).first()
    if d is None:
        p = s.scalars(select(DocumentPage).where((DocumentPage.image_sha == sha) | (DocumentPage.view_sha == sha))
                      ).first()
        d = s.get(Document, p.document_id) if p else None
    if d is not None:
        return d.exam_id, d.kind
    e = s.scalars(select(Exam).where((Exam.question_paper_sha == sha) | (Exam.scheme_pdf_sha == sha))).first()
    if e is not None:
        return e.id, "question_paper" if e.question_paper_sha == sha else "answer_key"
    b = s.scalars(select(Booklet).where(Booklet.source_pdf_sha == sha)).first()
    if b is None:                                            # page images and rescans live in the command log
        from sqlalchemy import String, cast
        op = s.scalars(select(Operation).where(cast(Operation.args, String).like(f"%{sha}%"))).first()
        b = s.get(Booklet, op.booklet_id) if op else None
    return (b.exam_id, "answer_booklet") if b else None


def _rescan(rq: RescanRequest, b: Booklet) -> dict:
    return {"id": rq.id, "booklet_pk": b.id, "booklet_id": b.booklet_id, "exam_id": b.exam_id,
            "page_no": rq.page_no, "reason": rq.reason, "requested_by": rq.requested_by, "status": rq.status,
            "completed_by": rq.completed_by, "new_revision": rq.new_revision,
            "created_at": rq.created_at.isoformat() if rq.created_at else None,
            "completed_at": rq.completed_at.isoformat() if rq.completed_at else None}


def _remarks(s: Session, booklet_pk: int) -> dict:
    """Latest remark per question (remarks are append-only; history stays in the table and the audit log)."""
    out = {}
    for r in s.scalars(select(QuestionRemark).where(QuestionRemark.booklet_id == booklet_pk)
                       .order_by(QuestionRemark.id)).all():
        out[r.question_id] = {"text": r.text, "author": r.author,
                              "at": r.created_at.isoformat() if r.created_at else None}
    return out


def _results_rows(s: Session, e: Exam) -> list[dict]:
    rows = []
    for b in s.scalars(select(Booklet).where(Booklet.exam_id == e.id).order_by(Booklet.id)).all():
        st = load(s, b)
        ex = s.scalars(select(ExportRow).where(ExportRow.booklet_id == b.id).order_by(ExportRow.id.desc())).first()
        current = bool(ex and ex.last_op_seq == st.last_seq and not ex.returned_by)
        total = compute(st.scheme, st.ws).total if current else None
        if st.scheme:
            mx = schemes_io.max_ticks(st.scheme, st.scheme_row.doc) * st.scheme.tick
        else:
            parsed_max = schemes_io.parse_marks(e.max_marks)
            mx = parsed_max if parsed_max is not None else (e.max_marks or None)
        pct = passed = None
        if total is not None and mx:
            pct = float(round(total / mx * 100, 2))
            if e.pass_marks:
                passed = "pass" if total >= Fraction(e.pass_marks) else "fail"
        status = ("published" if current and ex.published_by else "finalised" if current
                  else "returned" if ex and ex.returned_by else "in evaluation" if st.ws else "capture")
        rows.append({"booklet_pk": b.id, "booklet_id": b.booklet_id, "roll_number": b.roll_number, "status": status,
                     "total": total, "max_marks": mx, "percentage": pct, "pass_fail": passed,
                     "finalised_by": ex.payload.get("signed_by") if current else None,
                     "published_by": ex.published_by if current else None,
                     "published_at": ex.published_at.isoformat() if current and ex.published_at else None})
    return rows


def _stats(s: Session, e: Exam) -> dict:
    rows = _results_rows(s, e)
    totals = [r["total"] for r in rows if r["total"] is not None]
    by = {}
    for r in rows:
        by[r["status"]] = by.get(r["status"], 0) + 1
    rescans = s.scalar(select(func.count(RescanRequest.id)).join(Booklet, Booklet.id == RescanRequest.booklet_id)
                       .where(Booklet.exam_id == e.id, RescanRequest.status == "open"))
    out = {"booklets": len(rows), "by_status": by, "open_rescans": rescans, "finalised": len(totals)}
    if totals:
        srt = sorted(totals)
        out.update(mean=float(round(sum(totals) / len(totals), 2)), median=float(round(srt[len(srt) // 2], 2)),
                   min=float(round(srt[0], 2)), max=float(round(srt[-1], 2)),
                   passed=sum(1 for r in rows if r["pass_fail"] == "pass"),
                   failed=sum(1 for r in rows if r["pass_fail"] == "fail"))
    return out


def _exam(e: Exam) -> dict:
    return {"id": e.id, "set_id": e.set_id, "title": e.title, "expected_pages": e.expected_pages,
            "class_name": e.class_name, "subject": e.subject, "session_name": e.session_name,
            "exam_date": e.exam_date, "duration_minutes": e.duration_minutes, "max_marks": e.max_marks,
            "pass_marks": e.pass_marks, "ai_suggestions": e.ai_suggestions,
            "auto_mark": e.auto_mark,
            "review_threshold": e.review_threshold, "reader": e.reader or "", "reader_kind": e.reader_kind(),
            "ai_authorisation_ref": e.ai_authorisation_ref, "ai_enabled_by": e.ai_enabled_by,
            "question_paper_sha": e.question_paper_sha, "scheme_pdf_sha": e.scheme_pdf_sha,
            "scheme_text_chars": len(e.scheme_text or ""), "demo": e.is_demo,
            "closed": bool(e.closed_by), "closed_by": e.closed_by, "closed_reason": e.closed_reason,
            "closed_at": e.closed_at.isoformat() if e.closed_at else None}


def _scheme_row(r: SchemeRow, full: bool = False) -> dict:
    d = {"id": r.id, "version": r.version, "status": r.status, "author": r.author, "reviewer": r.reviewer,
         "signer": r.signer, "fingerprint": r.fingerprint}
    if full:
        d["doc"] = r.doc
        d["incomplete"] = schemes_io.incomplete(r.doc) if r.status == "draft" else []
        tick = Fraction(str(r.doc.get("tick", "1/2")))
        d["max_marks"] = str(schemes_io.doc_max_ticks(r.doc) * tick)
    return d


def _looks_blank(png: bytes) -> bool:
    """Flag for operator confirmation only (never skips a page). Ignores the top 8% (printed header/barcode band)
    and counts pixels darker than 150/255. Measured on the synthetic booklet: blank page 0.0, a page with a
    single written word 0.001, answer pages 0.005-0.007; threshold 0.0003."""
    import numpy as np
    from PIL import Image
    g = np.asarray(Image.open(io.BytesIO(png)).convert("L"))
    body = g[int(g.shape[0] * 0.08):]
    return float((body < 150).mean()) < 0.0003


def _booklet_summary(s: Session, b: Booklet, hide_marks: bool = False) -> dict:
    st = load(s, b)
    ex = s.scalars(select(ExportRow).where(ExportRow.booklet_id == b.id).order_by(ExportRow.id.desc())).first()
    res = compute(st.scheme, st.ws) if st.ws else None
    current = bool(ex and ex.last_op_seq == st.last_seq and not ex.returned_by)
    extra = {"roll_number": b.roll_number, "submitted_by": b.created_by,
             "open_rescans": s.scalar(select(func.count(RescanRequest.id)).where(
                 RescanRequest.booklet_id == b.id, RescanRequest.status == "open")),
             "returned": bool(ex and ex.returned_by), "returned_reason": ex.returned_reason if ex else None,
             "published": bool(current and ex.published_by)}
    if not hide_marks:
        extra.update({"total": ex.payload.get("total") if current else None,
                      "referred": len(st.ws.referred) if st.ws else 0})
    return {"id": b.id, "booklet_id": b.booklet_id, "exam_id": b.exam_id,
            "pages": len(st.capture.current()), "discrepancies": len(st.capture.check()),
            "released": st.capture.released, "marking_started": st.ws is not None,
            "unresolved": len(res.unresolved) if res else None,
            "exported": current, "stale_export": bool(ex and ex.last_op_seq != st.last_seq), **extra,
            "document": _doc(d) if (d := processing.booklet_document(s, b.id)) else None}


def _booklet_state(s: Session, st: BookletState) -> dict:
    cap = st.capture
    current = {p.key for p in cap.current()}
    views = processing.page_views(s, st.booklet.id)
    d = processing.booklet_document(s, st.booklet.id)

    def view(p):
        v = views.get((p.page_no, p.revision))
        return {"view_sha": v.view_sha if v else p.image_ref.removeprefix("file:"),
                "rotation": v.rotation if v else 0, "rotation_basis": v.rotation_basis if v else "",
                "text_source": v.text_source if v else None, "processed": v is not None,
                "quality_flags": (v.quality or {}).get("flags", []) if v else []}
    return {"id": st.booklet.id, "booklet_id": st.booklet.booklet_id, "exam_id": st.exam.id,
            "set_id": st.exam.set_id, "expected_pages": cap.manifest.expected_pages, "demo": st.exam.is_demo,
            "source_pdf_sha": st.booklet.source_pdf_sha, "document": _doc(d) if d else None,
            "roll_number": st.booklet.roll_number, "submitted_by": st.booklet.created_by,
            "rescan_requests": [_rescan(rq, st.booklet) for rq in s.scalars(select(RescanRequest).where(
                RescanRequest.booklet_id == st.booklet.id).order_by(RescanRequest.id)).all()],
            "pages": [{"page_no": p.page_no, "revision": p.revision, "sha256": p.image_ref.removeprefix("file:"),
                       "blank_suspected": p.blank_suspected, "reason": p.reason, "current": p.key in current,
                       "booklet_id": p.booklet_id, **view(p)} for p in cap.history],
            "confirmed_blanks": sorted(cap.confirmed_blanks), "discrepancies": [_disc(d) for d in cap.check()],
            "released": cap.released, "marking_started": st.ws is not None,
            "scheme": _scheme_row(st.scheme_row) if st.scheme_row else None}


def _result(st: BookletState) -> dict:
    r = compute(st.scheme, st.ws)
    meta = {q["id"]: q for q in st.scheme_row.doc["questions"]}
    return {"booklet_id": r.booklet_id, "scheme_version": r.scheme_version, "scheme_fingerprint": r.scheme_fingerprint,
            "tick": str(r.tick), "total_ticks": r.total_ticks, "total": str(r.total),
            "max_total": str(schemes_io.max_ticks(st.scheme, st.scheme_row.doc) * st.scheme.tick),
            "unresolved": r.unresolved,
            "questions": {q: {"question_id": q, "state": v.state.value, "ticks": v.ticks,
                              "marks": str(v.ticks * r.tick), "option_id": v.option_id,
                              "excluded_options": list(v.excluded_options), "notes": list(v.notes),
                              "max_marks": str(st.scheme.question(q).max_ticks * r.tick),
                              "section": meta.get(q, {}).get("section", ""), "title": meta.get(q, {}).get("title", "")}
                          for q, v in r.questions.items()}}


def _automation(st: BookletState, result: dict) -> dict:
    questions = {}
    for op in reversed(st.auto_mark_ops.values()):
        qid, option_id = op["question_id"], op["option_id"]
        shown = result["questions"][qid]["option_id"]          # None while referred or not counted
        if op["route"] != "auto" or qid in questions or (shown is not None and shown != option_id):
            continue
        active_steps = []
        for award in op["result"]["steps"]:
            mark = st.ws.marks.get((qid, option_id, award["step_id"]))
            if mark and mark.examiner == AUTO_MARK_ACTOR:
                active_steps.append({k: award[k] for k in ("step_id", "evidence", "awarded")})
        if active_steps:
            questions[qid] = {"reason": op["reason"], "steps": active_steps}

    op_ids = st.auto_mark_ops.keys()
    times = [e.data["service_ms"] for e in st.audit.entries
             if e.action == "auto_mark_recorded" and e.data.get("op_id") in op_ids and "service_ms" in e.data]
    return {"questions": questions, "service_ms": sum(times) if times else None, "timed_runs": len(times)}


def _workspace(s: Session, st: BookletState) -> dict:
    marking = s.info["marking"].waiting(st.booklet.id)
    # Read the queue first: an answer it no longer lists is committed, so reload a state loaded before that commit.
    if (s.scalar(select(func.max(Operation.seq)).where(Operation.booklet_id == st.booklet.id)) or 0) != st.last_seq:
        st = load(s, st.booklet)
    ws = st.ws
    regs = s.scalars(select(Region).where(Region.booklet_id == st.booklet.id).order_by(Region.id)).all()
    current = {(p.page_no, p.revision) for p in st.capture.current()}
    region_out = []
    for r in regs:
        tr = s.scalars(select(Transcription).where(Transcription.region_id == r.id).order_by(Transcription.id)).all()
        confirmed = next((t for t in reversed(tr) if t.source == "examiner"), None)
        machine = next((t for t in reversed(tr) if t.source.startswith("model:")), None)
        region_out.append({
            "id": r.id, "page_no": r.page_no, "revision": r.revision, "box": [r.x, r.y, r.w, r.h],
            "question_id": r.question_id, "option_id": r.option_id, "removed": bool(r.removed_by),
            "stale": (r.page_no, r.revision) not in current,
            "transcription": confirmed.text if confirmed else None,
            "machine_reading": {"text": machine.text, "confidence": machine.confidence,
                                "model": machine.source[6:]} if machine else None})
    result = _result(st)
    return {"booklet": _booklet_state(s, st), "scheme": st.scheme_row.doc, "scheme_id": st.scheme_row.id,
            "reference_documents": _ref_docs(s, st.exam.id),
            "scheme_fingerprint": st.scheme.fingerprint,
            "revisions": {q.id: ws.revision(q.id) for q in st.scheme.questions},
            "marks": [{"question_id": m.question_id, "option_id": m.option_id, "step_id": m.step_id,
                       "decision": m.decision.value, "examiner": m.examiner, "reason": m.reason,
                       "evidence": [list(e) for e in m.evidence]} for m in ws.marks.values()],
            "invalidated": [{"question_id": m.question_id, "option_id": m.option_id, "step_id": m.step_id,
                             "decision": m.decision.value} for m in ws.invalidated],
            "attempted": ws.attempted, "referred": ws.referred, "adjudicated": ws.adjudicated, "not_counted": ws.not_counted, "blank_confirmed": sorted(ws.blank_confirmed),
            "regions": region_out, "result": result,
            "automation": {**_automation(st, result), "marking": marking},
            "auto_mark": st.exam.auto_mark,
            "machine_marks": ("visible as suggestions only; they never change marks" if st.exam.ai_suggestions
                              else "AI suggestions are not enabled for this examination"),
            "remarks": _remarks(s, st.booklet.id),
            "rescan_requests": [_rescan(rq, st.booklet) for rq in s.scalars(select(RescanRequest).where(
                RescanRequest.booklet_id == st.booklet.id).order_by(RescanRequest.id)).all()]}


def _report(s: Session, st: BookletState, ex: ExportRow) -> dict:
    res = _result(st)
    marks = {(m.question_id, m.option_id, m.step_id): m for m in st.ws.marks.values()}
    regs = s.scalars(select(Region).where(Region.booklet_id == st.booklet.id, Region.removed_by.is_(None))).all()
    sections: dict[str, dict] = {}
    questions = []
    for q in st.scheme_row.doc["questions"]:
        r = res["questions"][q["id"]]
        opt = next((o for o in q["options"] if o["id"] == r["option_id"]), None)
        qregs = [g for g in regs if g.question_id == q["id"] and (opt is None or g.option_id == opt["id"])]
        answer_text = []
        for g in qregs:
            t = s.scalars(select(Transcription).where(Transcription.region_id == g.id, Transcription.source == "examiner")
                          .order_by(Transcription.id.desc())).first()
            if t and t.text.strip():
                answer_text.append(t.text)
        steps = []
        for stp in (opt["steps"] if opt else []):
            m = marks.get((q["id"], opt["id"], stp["id"]))
            step_marks = format_marks(int(stp["ticks"]) * st.scheme.tick)
            steps.append({"step_id": stp["id"], "description": stp["description"],
                          "marks": step_marks,
                          "awarded": step_marks if m and m.decision.value == "award" else "0",
                          "decision": m.decision.value if m else None,
                          "examiner": m.examiner if m else None,
                          "evidence_pages": sorted({e[1] for e in m.evidence}) if m else [],
                          "justification": _justify(m, stp) if m else "no decision"})
        rem = _remarks(s, st.booklet.id).get(q["id"])
        earned, maximum = Fraction(r["marks"]), Fraction(r["max_marks"])
        questions.append({**r, "marks": format_marks(earned), "max_marks": format_marks(maximum),
                          "steps": steps, "remark": rem["text"] if rem else "", "answer_regions": [
            {"region_id": g.id, "page_no": g.page_no, "revision": g.revision, "box": [g.x, g.y, g.w, g.h]}
            for g in qregs], "transcription": "\n".join(answer_text)})
        sec = sections.setdefault(q.get("section") or "All questions", {"marks": Fraction(0), "max": Fraction(0)})
        sec["marks"] += earned
        sec["max"] += maximum
    total, max_total = Fraction(res["total"]), Fraction(res["max_total"])
    pass_marks = Fraction(st.exam.pass_marks) if st.exam.pass_marks else None
    return {"booklet_id": st.booklet.booklet_id, "set_id": st.exam.set_id, "exam_title": st.exam.title,
            "scheme_version": res["scheme_version"], "scheme_fingerprint": res["scheme_fingerprint"],
            "signed_by": ex.signed_by, "signed_at": ex.created_at.isoformat(), "receipt_token": ex.receipt_token,
            "total": format_marks(total), "max_total": format_marks(max_total),
            "percentage": float(round(total / max_total * 100, 2)) if max_total else None,
            "sections": [{"section": k, "marks": format_marks(v["marks"]), "max_marks": format_marks(v["max"]),
                          "percentage": float(round(v["marks"] / v["max"] * 100, 2)) if v["max"] else None}
                         for k, v in sections.items()],
            "questions": questions,
            "documents": {"answer_booklet": _doc_ref(processing.booklet_document(s, st.booklet.id)),
                          "question_paper": _doc_ref(processing.current_document(s, st.exam.id, "question_paper")),
                          "answer_key": _doc_ref(processing.current_document(s, st.exam.id, "answer_key"))},
            "demo": st.exam.is_demo, "roll_number": st.booklet.roll_number,
            "published_by": ex.published_by, "published_at": ex.published_at.isoformat() if ex.published_at else None,
            "pass_marks": format_marks(pass_marks) if pass_marks is not None else None,
            "passed": (total >= pass_marks) if pass_marks is not None else None,
            "note": "The server recomputes marks under the signed scheme. A teacher signs off on the result."}


def _justify(m, stp: dict) -> str:
    where = ", ".join(f"page {e[1]} rev {e[2]}" for e in m.evidence)
    verdict = {"award": "Awarded", "no_award": "Not awarded", "hold": "Held"}[m.decision.value]
    why = m.reason or (f"meets scheme step: {stp['description']}" if m.decision.value == "award"
                       else f"scheme step not shown: {stp['description']}")
    return f"{verdict} by {m.examiner} — {why} (evidence: {where})"


def _doc_ref(d) -> dict | None:
    return {"doc_id": d.doc_id, "sha256": d.sha256, "filename": d.filename, "pages": d.pages} if d else None


def _doc(d: Document) -> dict:
    return {"doc_id": d.doc_id, "kind": d.kind, "exam_id": d.exam_id, "booklet_pk": d.booklet_pk,
            "sha256": d.sha256, "filename": d.filename, "size": d.size, "pages": d.pages, "status": d.status,
            "pages_done": d.pages_done, "message": d.message, "superseded": d.superseded,
            "uploaded_by": d.uploaded_by, "created_at": d.created_at.isoformat() if d.created_at else None,
            "processed_at": d.processed_at.isoformat() if d.processed_at else None}


def _doc_page(p: DocumentPage) -> dict:
    return {"page_no": p.page_no, "revision": p.revision, "image_sha": p.image_sha, "view_sha": p.view_sha,
            "rotation": p.rotation, "rotation_basis": p.rotation_basis, "text_source": p.text_source,
            "text": p.text, "lines": p.lines, "markers": p.markers, "seconds": p.seconds,
            "quality": p.quality or {}}


def _ref_docs(s: Session, exam_id: int) -> dict:
    return {k: (_doc(d) if (d := processing.current_document(s, exam_id, k)) else None)
            for k in ("question_paper", "answer_key")}


def _suggestion(g: RegionSuggestion) -> dict:
    return {"id": g.id, "page_no": g.page_no, "revision": g.revision, "question_id": g.question_id,
            "box": [g.x, g.y, g.w, g.h], "evidence": g.evidence, "status": g.status, "decided_by": g.decided_by,
            "region_id": g.region_id}


def _make_suggestions(s: Session, st: BookletState) -> None:
    """Create suggestions (once per page revision) from question numbers read in the question-number column: a region
    runs from the number to the next number or the page bottom; a page starting without a number continues the
    previous question. Only scheme question IDs count."""
    qids = {q.id for q in st.scheme.questions}
    have = {(g.page_no, g.revision) for g in s.scalars(select(RegionSuggestion).where(
        RegionSuggestion.booklet_id == st.booklet.id)).all()}
    views = processing.page_views(s, st.booklet.id)
    new = [RegionSuggestion(booklet_id=st.booklet.id, page_no=a["page_no"], revision=a["revision"],
                            question_id=a["question_id"], x=a["box"][0], y=a["box"][1], w=a["box"][2], h=a["box"][3],
                            evidence=a["evidence"][:256])
           for a in processing.answer_areas(st.capture.current(), views, qids)
           if (a["page_no"], a["revision"]) not in have]
    if new:
        with audited(s) as log:
            s.add_all(new)
            log.append("system", "region_suggestions_made", booklet_id=st.booklet.booklet_id, count=len(new),
                       basis="question numbers in raw page reading")


def _report_csv(rep: dict) -> str:
    import csv
    out = io.StringIO()
    w = csv.writer(out)
    docs = rep["documents"]
    w.writerow(["booklet_id", rep["booklet_id"], "exam", rep["exam_title"], "set_id", rep["set_id"]])
    for k, d in docs.items():
        w.writerow([f"{k}_doc_id", d["doc_id"] if d else "", "sha256", d["sha256"] if d else ""])
    w.writerow(["scheme_version", rep["scheme_version"], "scheme_fingerprint", rep["scheme_fingerprint"],
                "signed_by", rep["signed_by"], "signed_at", rep["signed_at"], "receipt", rep["receipt_token"]])
    w.writerow([])
    w.writerow(["question", "state", "option", "marks", "max_marks", "step", "step_description", "step_marks",
                "awarded", "decision", "examiner", "evidence_pages", "justification"])
    for q in rep["questions"]:
        if not q["steps"]:
            w.writerow([q["question_id"], q["state"], q["option_id"] or "", q["marks"], q["max_marks"], "", "", "",
                        "", "", "", "", "; ".join(q["notes"])])
        for stp in q["steps"]:
            w.writerow([q["question_id"], q["state"], q["option_id"] or "", q["marks"], q["max_marks"],
                        stp["step_id"], stp["description"], stp["marks"], stp["awarded"], stp["decision"] or "",
                        stp["examiner"] or "", " ".join(map(str, stp["evidence_pages"])), stp["justification"]])
    w.writerow([])
    w.writerow(["TOTAL", rep["total"], "of", rep["max_total"], "percentage", rep["percentage"]])
    return out.getvalue()
