"""Database schema (SQLAlchemy 2). Migrations: alembic/ (docs/DATABASE.md).

Accepted commands (`operations`) and the audit chain (`audit_entries`) are append-only. Booklet state is never
stored as mutable rows: it is rebuilt by replaying operations through the core classes (karma_web.state).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint,
                        create_engine, event, false)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))                 # karma.access.Role value: admin|teacher|scanner
    pw_salt: Mapped[str] = mapped_column(String(64))
    pw_hash: Mapped[str] = mapped_column(String(128))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # set by the role migration (D27) when an old role could not be mapped with certainty; admin clears it
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    review_note: Mapped[str] = mapped_column(String(256), default="")


class SessionToken(Base):
    __tablename__ = "session_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StoredFile(Base):
    __tablename__ = "files"
    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    path: Mapped[str] = mapped_column(String(512))
    mime: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    original_name: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Exam(Base):
    __tablename__ = "exams"
    id: Mapped[int] = mapped_column(primary_key=True)
    set_id: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(String(256))
    expected_pages: Mapped[int] = mapped_column(Integer)
    question_paper_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scheme_pdf_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scheme_text: Mapped[str] = mapped_column(Text, default="")    # text layer of the uploaded scheme PDF
    # demo exams hold synthetic material only; operational screens never list them (Demo Mode shows them)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    class_name: Mapped[str] = mapped_column(String(64), default="")
    subject: Mapped[str] = mapped_column(String(128), default="")
    session_name: Mapped[str] = mapped_column(String(64), default="")
    exam_date: Mapped[str] = mapped_column(String(10), default="")            # YYYY-MM-DD
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_marks: Mapped[str] = mapped_column(String(16), default="")            # checked against the scheme on activation
    pass_marks: Mapped[str] = mapped_column(String(16), default="")
    # AI suggestions for this examination: off by default; the admin enables them only with a written
    # authorisation reference after validation (replaces the removed global Gate 4, D27)
    ai_suggestions: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_mark: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    ai_authorisation_ref: Mapped[str] = mapped_column(String(256), default="")
    ai_enabled_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # machine draft steps below this confidence go to the teacher as snippets (strict default, admin adjustable)
    review_threshold: Mapped[float] = mapped_column(Float, default=0.9)
    # handwriting reader for answer areas (D41): "" = from the subject, or an admin override "text" | "maths"
    reader: Mapped[str] = mapped_column(String(16), default="", server_default="")
    # closed (archived) by an admin: kept for audit, refuses new uploads, scheme changes, marking and sign-off
    closed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    closed_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    def reader_kind(self) -> str:
        """The single routing rule: explicit override, else "maths" when the subject names maths, else "text"."""
        if self.reader in ("text", "maths"):
            return self.reader
        return "maths" if re.search(r"\bmath", self.subject or "", re.IGNORECASE) else "text"


class Document(Base):
    """One uploaded PDF (answer booklet, question paper or answer key). Evaluations cite `doc_id`.
    Processing (karma_web.processing) fills document_pages; status/progress are real counters, never estimates."""
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[str] = mapped_column(String(32), unique=True)              # uuid4 hex
    kind: Mapped[str] = mapped_column(String(16))                             # answer_booklet|question_paper|answer_key
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"))
    booklet_pk: Mapped[int | None] = mapped_column(ForeignKey("booklets.id"), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64))                           # original PDF, kept byte-for-byte
    filename: Mapped[str] = mapped_column(String(256), default="")
    size: Mapped[int] = mapped_column(Integer)
    pages: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="queued")         # queued|processing|processed|failed
    pages_done: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")                    # capability notes / failure reason
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)          # replaced by a newer upload
    uploaded_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DocumentJob(Base):
    """One durable work item per document. A rescan during processing requests one more pass."""
    __tablename__ = "document_jobs"
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    running: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    rerun: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class DocumentPage(Base):
    """Per page revision: the rendered image, the orientation-corrected working copy (derived; the original
    render is kept), and extracted text with boxes as page fractions in the oriented frame."""
    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("document_id", "page_no", "revision"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    page_no: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    image_sha: Mapped[str] = mapped_column(String(64))
    view_sha: Mapped[str] = mapped_column(String(64))                         # = image_sha when rotation is 0
    rotation: Mapped[int] = mapped_column(Integer, default=0)                 # degrees clockwise applied
    rotation_basis: Mapped[str] = mapped_column(String(32), default="")       # how the angle was chosen
    text_source: Mapped[str] = mapped_column(String(32))                      # pdf_text|model:<name>|none
    text: Mapped[str] = mapped_column(Text, default="")
    lines: Mapped[list] = mapped_column(JSON, default=list)                   # [{text, confidence, box}]
    markers: Mapped[list] = mapped_column(JSON, default=list)                 # question-number candidates
    seconds: Mapped[float] = mapped_column(Float, default=0.0)                # measured processing time
    quality: Mapped[dict] = mapped_column(JSON, default=dict)                 # {sharpness, edge_ink, flags}
    maths_lines: Mapped[list | None] = mapped_column(JSON, nullable=True)     # maths reader output; NULL = not yet read
    maths_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    maths_incomplete: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # maths_lines miss a line
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RegionSuggestion(Base):
    """A candidate answer region from a question number found in the page reading. Never used for marking
    until an examiner accepts it (which creates an ordinary Region)."""
    __tablename__ = "region_suggestions"
    id: Mapped[int] = mapped_column(primary_key=True)
    booklet_id: Mapped[int] = mapped_column(ForeignKey("booklets.id"))
    page_no: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer)
    question_id: Mapped[str] = mapped_column(String(32))
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)
    w: Mapped[float] = mapped_column(Float)
    h: Mapped[float] = mapped_column(Float)
    evidence: Mapped[str] = mapped_column(String(256))                        # the text that was read
    status: Mapped[str] = mapped_column(String(16), default="open")           # open|accepted|dismissed
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    region_id: Mapped[int | None] = mapped_column(ForeignKey("regions.id"), nullable=True)


class SchemeRow(Base):
    __tablename__ = "schemes"
    __table_args__ = (UniqueConstraint("exam_id", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"))
    version: Mapped[str] = mapped_column(String(32))
    doc: Mapped[dict] = mapped_column(JSON)                       # karma_web.schemes_io document
    status: Mapped[str] = mapped_column(String(16), default="draft")
    author: Mapped[str] = mapped_column(String(64))
    reviewer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    signer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Booklet(Base):
    __tablename__ = "booklets"
    id: Mapped[int] = mapped_column(primary_key=True)
    booklet_id: Mapped[str] = mapped_column(String(64), unique=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"))
    source_pdf_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    roll_number: Mapped[str] = mapped_column(String(32), default="")           # entered/verified by the teacher
    # pages in this sheet's own file: completeness is checked against it (answer sheets vary in length, D29)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Operation(Base):
    """An accepted command. Replayed in `seq` order to rebuild a booklet's state."""
    __tablename__ = "operations"
    __table_args__ = (UniqueConstraint("booklet_id", "seq"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    booklet_id: Mapped[int] = mapped_column(ForeignKey("booklets.id"))
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32))
    args: Mapped[dict] = mapped_column(JSON)
    actor: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditRow(Base):
    """karma.audit.AuditEntry, stored verbatim so the hash chain verifies after reload."""
    __tablename__ = "audit_entries"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    timestamp: Mapped[str] = mapped_column(String(40))
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict] = mapped_column(JSON)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class Region(Base):
    """An answer region the examiner drew on one page revision. Coordinates are fractions of the page (0..1)."""
    __tablename__ = "regions"
    id: Mapped[int] = mapped_column(primary_key=True)
    booklet_id: Mapped[int] = mapped_column(ForeignKey("booklets.id"))
    page_no: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer)
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)
    w: Mapped[float] = mapped_column(Float)
    h: Mapped[float] = mapped_column(Float)
    question_id: Mapped[str] = mapped_column(String(32))
    option_id: Mapped[str] = mapped_column(String(32))
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    removed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    removed_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)


class Transcription(Base):
    """Append-only. source = 'examiner' (confirmed text) or 'model:<name>' (raw machine reading, unconfirmed)."""
    __tablename__ = "transcriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    region_id: Mapped[int] = mapped_column(ForeignKey("regions.id"))
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(64))
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    author: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProposalRow(Base):
    """Hidden shadow proposals (karma.scoring.shadow.Proposal). Shown only when the exam's AI suggestions setting (exams.ai_suggestions) is on."""
    __tablename__ = "shadow_proposals"
    id: Mapped[int] = mapped_column(primary_key=True)
    booklet_id: Mapped[str] = mapped_column(String(64))
    question_id: Mapped[str] = mapped_column(String(32))
    item_id: Mapped[str] = mapped_column(String(32))
    proposal: Mapped[str] = mapped_column(String(32))
    proposed_ticks: Mapped[int] = mapped_column(Integer)
    model_version: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON)
    timestamp: Mapped[str] = mapped_column(String(40))


class ExamAssignment(Base):
    """Which teachers and scanners may work on an examination (admin assigns)."""
    __tablename__ = "exam_assignments"
    __table_args__ = (UniqueConstraint("exam_id", "user_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    assigned_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RescanRequest(Base):
    """Teacher/admin asks for a page to be rescanned; a scanner completes it with a rescan upload."""
    __tablename__ = "rescan_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    booklet_id: Mapped[int] = mapped_column(ForeignKey("booklets.id"))
    page_no: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(500))
    requested_by: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="open")           # open|done|cancelled
    completed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    new_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class QuestionRemark(Base):
    """Teacher's remark/feedback on one question of one booklet. Append-only; the latest is current."""
    __tablename__ = "question_remarks"
    id: Mapped[int] = mapped_column(primary_key=True)
    booklet_id: Mapped[int] = mapped_column(ForeignKey("booklets.id"))
    question_id: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MachineScore(Base):
    """Machine draft score for one scheme step of one booklet (karma_web/autoscore.py). Never a mark: the teacher's
    decision (an ordinary ws_step operation) is the mark. `needs_teacher` rows are the low-confidence snippets."""
    __tablename__ = "machine_scores"
    id: Mapped[int] = mapped_column(primary_key=True)
    booklet_id: Mapped[int] = mapped_column(ForeignKey("booklets.id"), index=True)
    scheme_id: Mapped[int] = mapped_column(ForeignKey("schemes.id"))
    question_id: Mapped[str] = mapped_column(String(32))
    option_id: Mapped[str] = mapped_column(String(16))
    step_id: Mapped[str] = mapped_column(String(32))
    suggestion: Mapped[str] = mapped_column(String(16))                # award | no_award | none
    ticks: Mapped[int] = mapped_column(Integer, default=0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    needs_teacher: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str] = mapped_column(String(500), default="")
    page_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    box: Mapped[list | None] = mapped_column(JSON, nullable=True)      # page fractions [x, y, w, h]
    line: Mapped[str] = mapped_column(Text, default="")
    model_version: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="open")    # open | accepted | changed
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ExportRow(Base):
    __tablename__ = "exports"
    id: Mapped[int] = mapped_column(primary_key=True)
    booklet_id: Mapped[int] = mapped_column(ForeignKey("booklets.id"))
    payload: Mapped[dict] = mapped_column(JSON)
    receipt_token: Mapped[str] = mapped_column(String(64))
    last_op_seq: Mapped[int] = mapped_column(Integer)           # later operations make this export stale
    signed_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    published_by: Mapped[str | None] = mapped_column(String(64), nullable=True)   # admin publishes the result
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    returned_by: Mapped[str | None] = mapped_column(String(64), nullable=True)    # admin returns it to the teacher
    returned_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


def make_engine(url: str):
    # 30 s: the API and the document worker are separate processes taking turns to write
    sqlite_args = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(url, connect_args=sqlite_args if url.startswith("sqlite") else {})
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _pragmas(conn, _):                                   # enforce foreign keys; safer journaling
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
    return engine


def make_sessionmaker(engine):
    return sessionmaker(engine, expire_on_commit=False)
