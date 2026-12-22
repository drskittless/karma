"""Scheme drafting and activation shared by the exam and scheme routes."""

from fractions import Fraction

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from karma.marking.scheme import SchemeError
from karma_web import pdfs, schemes_io, storage, processing
from karma_web.db import Booklet, Document, DocumentPage, Exam, Operation, SchemeRow
from karma_web.state import audited
from karma_web.views import _scheme_row


def _paper_text(s: Session, e: Exam) -> str:
    """Question-paper text: the processed pages, or the stored PDF's text layer while they are still queued."""
    text = "\n".join(t or "" for t in s.scalars(
        select(DocumentPage.text).join(Document, Document.id == DocumentPage.document_id)
        .where(Document.exam_id == e.id, Document.kind == "question_paper").order_by(DocumentPage.page_no)))
    d = processing.current_document(s, e.id, "question_paper")
    if not text.strip() and d is not None:
        try:
            text = pdfs.text_layer(storage.read(s, d.sha256)[0])
        except Exception:                                # unreadable paper: marks then come from the key only
            text = ""
    return text

def _auto_draft(s: Session, e: Exam, actor: str) -> SchemeRow | None:
    """D35/D37: every answer key upload with a text layer drafts the scheme (marks from the paper and key, unread
    step marks split equally) as a new version. It stays a draft: the admin activates it."""
    if not e.scheme_text.strip():
        return None
    import secrets
    version = f"v{s.query(SchemeRow).filter_by(exam_id=e.id).count() + 1}-{secrets.token_hex(2)}"
    doc = schemes_io.draft_from_text(e.scheme_text, e.set_id, version, paper_text=_paper_text(s, e))
    if not doc["questions"]:
        return None
    doc["auto"] = True                                   # made by the program, not edited by the admin
    with audited(s) as log:
        r = SchemeRow(exam_id=e.id, version=version, doc=doc, author=actor)
        s.add(r)
        s.flush()
        log.append(actor, "scheme_draft_created", set_id=e.set_id, version=version, prefilled=True, automatic=True)
    _try_auto_activate(s, e, r, actor)
    return r

def _try_auto_activate(s: Session, e: Exam, r: SchemeRow, actor: str) -> list[str]:
    """D38: activate an automatic draft when the checks pass and no sheet of this exam has started marking
    (sheets keep the version they started with). The paper's printed 'Maximum Marks' corrects the exam's
    maximum when the scheme total equals it (audited). Returns the reasons it stays a draft."""
    total = Fraction(_scheme_row(r, full=True)["max_marks"])
    printed = schemes_io.paper_max(_paper_text(s, e))
    if printed and total == printed and (not e.max_marks or Fraction(e.max_marks) != printed):
        with audited(s) as log:
            log.append(actor, "exam_max_marks_from_paper", set_id=e.set_id, old=e.max_marks or "",
                       new=schemes_io._fmt(printed))
            e.max_marks = schemes_io._fmt(printed)
    started = s.scalar(select(func.count(Operation.id)).join(Booklet, Booklet.id == Operation.booklet_id)
                       .where(Booklet.exam_id == e.id, Operation.kind == "start_marking"))
    problems = _activation_problems(r, e)
    if started:
        problems = [f"marking has started on {started} answer sheet(s): the admin activates a new version"] + problems
    if problems:
        r.auto_note = "left as a draft: " + "; ".join(problems[:3]) + (f" (+{len(problems) - 3} more)" if len(problems) > 3 else "")
    else:
        _activate(s, r, actor, automatic=True)
        r.auto_note = "activated automatically: all checks passed"
    return problems


def _activation_problems(r: SchemeRow, e: Exam) -> list[str]:
    problems = schemes_io.incomplete(r.doc) or ([] if r.doc.get("questions") else ["no questions"])
    if not problems and e.max_marks:
        total = _scheme_row(r, full=True)["max_marks"]
        if Fraction(total) != Fraction(e.max_marks):
            problems = [f"scheme total {total} does not match the exam's maximum marks {e.max_marks}"]
    if not problems:
        try:
            schemes_io.to_core(r.doc, r.author)
        except SchemeError as err:
            problems = [str(err)]
    return problems

def _activate(s: Session, r: SchemeRow, actor: str, **extra) -> None:
    core = schemes_io.load(r.doc, r.author, r.status, r.reviewer, r.signer, r.fingerprint)
    core.activate(actor)
    with audited(s) as log:
        r.status, r.reviewer, r.signer, r.fingerprint = core.status.value, actor, actor, core.fingerprint
        log.append(actor, "scheme_activated", scheme_id=r.id, version=r.version, fingerprint=r.fingerprint, **extra)
