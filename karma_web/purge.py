"""Permanent deletion of a closed examination's data (admin request, D31).

Deletes every row that belongs to the exam (documents, pages, answer sheets, command log, regions, transcriptions,
suggestions, machine scores, proposals, rescan requests, remarks, results, schemes, assignments, the exam itself)
and the stored files no other exam uses. The audit log is kept: it records only metadata (who did what, booklet IDs,
counts — never the students' writing) and deleting from it would break its hash chain; an `exam_deleted` entry is
added. A SQLite backup is written first unless the admin opts out.
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session

from karma_web.db import (Booklet, Document, DocumentPage, Exam, ExamAssignment, ExportRow, MachineScore, Operation,
                          ProposalRow, QuestionRemark, Region, RegionSuggestion, RescanRequest, SchemeRow, StoredFile,
                          Transcription)


def _exam_shas(s: Session, e: Exam, booklet_ids: list[int], doc_ids: list[int]) -> set[str]:
    shas = {x for x in (e.question_paper_sha, e.scheme_pdf_sha) if x}
    shas |= {d.sha256 for d in s.scalars(select(Document).where(Document.id.in_(doc_ids)))}
    for p in s.scalars(select(DocumentPage).where(DocumentPage.document_id.in_(doc_ids))):
        shas |= {p.image_sha, p.view_sha}
    for b in s.scalars(select(Booklet).where(Booklet.id.in_(booklet_ids))):
        if b.source_pdf_sha:
            shas.add(b.source_pdf_sha)
    for op in s.scalars(select(Operation).where(Operation.booklet_id.in_(booklet_ids))):
        for k in ("checksum", "image_ref"):
            v = (op.args or {}).get(k)
            if isinstance(v, str):
                shas.add(v.removeprefix("file:"))
    return {x for x in shas if x and len(x) == 64}


def _still_used(s: Session, sha: str) -> bool:
    return any((
        s.scalars(select(Document.id).where(Document.sha256 == sha)).first(),
        s.scalars(select(DocumentPage.id).where((DocumentPage.image_sha == sha) | (DocumentPage.view_sha == sha))).first(),
        s.scalars(select(Booklet.id).where(Booklet.source_pdf_sha == sha)).first(),
        s.scalars(select(Exam.id).where((Exam.question_paper_sha == sha) | (Exam.scheme_pdf_sha == sha))).first(),
        s.scalars(select(Operation.id).where(cast(Operation.args, String).like(f"%{sha}%"))).first(),
    ))


def delete_exam(s: Session, e: Exam) -> tuple[dict, list[Path]]:
    """Delete the exam's rows in dependency order, then its unshared files. Caller commits and audits."""
    booklets = list(s.scalars(select(Booklet).where(Booklet.exam_id == e.id)))
    bids = [b.id for b in booklets]
    docs = [d.id for d in s.scalars(select(Document).where(Document.exam_id == e.id))]
    shas = _exam_shas(s, e, bids, docs)
    region_ids = [r for r in s.scalars(select(Region.id).where(Region.booklet_id.in_(bids)))]
    counts = {"answer_sheets": len(bids), "documents": len(docs)}
    s.query(RegionSuggestion).filter(RegionSuggestion.booklet_id.in_(bids)).delete(synchronize_session=False)
    s.query(Transcription).filter(Transcription.region_id.in_(region_ids)).delete(synchronize_session=False)
    for model in (Region, MachineScore, RescanRequest, QuestionRemark, ExportRow, Operation):
        s.query(model).filter(model.booklet_id.in_(bids)).delete(synchronize_session=False)
    s.query(ProposalRow).filter(ProposalRow.booklet_id.in_([b.booklet_id for b in booklets])).delete(
        synchronize_session=False)
    s.query(DocumentPage).filter(DocumentPage.document_id.in_(docs)).delete(synchronize_session=False)
    s.query(Document).filter(Document.id.in_(docs)).delete(synchronize_session=False)
    s.query(Booklet).filter(Booklet.id.in_(bids)).delete(synchronize_session=False)
    s.query(MachineScore).filter(MachineScore.scheme_id.in_(
        select(SchemeRow.id).where(SchemeRow.exam_id == e.id))).delete(synchronize_session=False)
    s.query(SchemeRow).filter(SchemeRow.exam_id == e.id).delete(synchronize_session=False)
    s.query(ExamAssignment).filter(ExamAssignment.exam_id == e.id).delete(synchronize_session=False)
    s.delete(e)
    s.flush()
    paths = []
    for sha in shas:
        if _still_used(s, sha):
            continue
        row = s.get(StoredFile, sha)
        if row is not None:
            paths.append(Path(row.path))
            s.delete(row)
    counts["files_removed"] = len(paths)
    return counts, paths                                     # caller unlinks the paths only after the commit
