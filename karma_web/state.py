"""Rebuild booklet state by replaying stored commands through the core classes; apply new commands.

Why replay: BookletCapture, Workspace, Scheme, compute() and export() already hold every rule (reconciliation,
rescan invalidation, revisions and op_id replay, OR referral, zero vs missing, export gate) and are covered by
the acceptance tests. Storing commands and replaying them keeps one implementation of those rules.

Audit: the core classes append to an AuditLog while they work. During replay the log is muted (those entries
already exist); for the live command, new entries continue the stored chain and are persisted verbatim, so
AuditLog.verify() holds across restarts.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from karma.audit import AuditEntry, AuditLog
from karma.capture.reconcile import BookletCapture
from karma.domain import Manifest, PageRevision
from karma.marking.scheme import Scheme
from karma.marking.workspace import AUTO_MARK_ACTOR, Decision, Workspace
from karma_web import schemes_io
from karma_web.db import AuditRow, Booklet, Exam, Operation, SchemeRow

class ExamClosed(Exception):
    pass


# Serialize local writers; SQLite also serializes the API and worker processes.
WRITE_LOCK = threading.RLock()


def begin_write(session: Session) -> None:
    if session.get_bind().dialect.name == "sqlite":
        # Acquire the writer before reading shared state, even if DML already started the transaction.
        session.execute(text("UPDATE audit_entries SET seq = seq WHERE 0"))


class PersistentAudit(AuditLog):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self._session = session
        self.muted = False
        rows = session.scalars(select(AuditRow).order_by(AuditRow.seq)).all()
        self._entries = [AuditEntry(r.seq, r.timestamp, r.actor, r.action, MappingProxyType(dict(r.data)),
                                    r.prev_hash, r.hash) for r in rows]
        self._persisted = len(self._entries)

    def append(self, actor: str, action: str, **data: Any):
        if self.muted:
            return None
        return super().append(actor, action, **data)

    def flush(self) -> None:
        import json
        for e in self._entries[self._persisted:]:
            # store exactly what was hashed (json round-trip turns tuples into lists; the digest is unchanged)
            self._session.add(AuditRow(seq=e.seq, timestamp=e.timestamp, actor=e.actor, action=e.action,
                                       data=json.loads(json.dumps(dict(e.data), default=str)),
                                       prev_hash=e.prev_hash, hash=e.hash))
        self._persisted = len(self._entries)


def _evidence(ev) -> tuple[tuple[str, int, int], ...]:
    return tuple((str(b), int(p), int(r)) for b, p, r in ev)


@dataclass
class BookletState:
    booklet: Booklet
    exam: Exam
    audit: PersistentAudit
    capture: BookletCapture
    scheme: Scheme | None = None
    scheme_row: SchemeRow | None = None
    ws: Workspace | None = None
    last_seq: int = 0
    _session: Session | None = field(default=None, repr=False)
    auto_mark_ops: dict[str, dict] = field(default_factory=dict)

    # ---- one entry point for every command, used for replay and for live commands ------------------
    def apply(self, kind: str, a: dict, actor: str, *, service_ms: float | None = None) -> Any:
        cap = self.capture
        if kind == "page_add":
            return cap.add(PageRevision(**a))
        if kind == "page_supersede":
            return cap.supersede(a["page_no"], a["checksum"], a["image_ref"], a["reason"])
        if kind == "page_withdraw":
            page = next(p for p in cap.history if p.page_no == a["page_no"] and p.revision == a["revision"])
            return cap.remove_stray(page, a["reason"])
        if kind == "blank_page":
            return cap.confirm_blank(a["page_no"], actor)
        if kind == "release":
            return cap.release(actor)
        if kind == "start_marking":
            row = self._session.get(SchemeRow, a["scheme_id"])
            self.scheme_row = row
            self.scheme = schemes_io.load(row.doc, row.author, row.status, row.reviewer, row.signer, row.fingerprint)
            self.ws = Workspace(self.scheme, self.booklet.booklet_id, self.exam.set_id, self.audit)
            cap.on_supersede(self.ws.invalidate_page)
            return None
        ws = self.ws
        if ws is None:
            raise ValueError("marking has not started for this booklet")
        if kind == "ws_attempt":
            return ws.record_attempt(a["op_id"], a["question_id"], a["option_id"], _evidence(a["evidence"]),
                                     actor, a["expected_revision"])
        if kind == "ws_auto_mark":
            op_id, qid, revision = a["op_id"], a["question_id"], a["expected_revision"]
            if ws.acknowledged(op_id):
                return ws.revision(qid)
            if a["route"] == "teacher":
                revision = ws.refer(op_id, qid, a["reason"], AUTO_MARK_ACTOR, revision)
            else:
                for index, (step_id, decision) in enumerate(a["decisions"]):
                    step_op = f"{op_id}:{index}" if index else op_id
                    revision = ws.record(step_op, qid, a["option_id"], step_id, Decision(decision),
                                         _evidence(a["evidence"]), AUTO_MARK_ACTOR, revision, a["reason"])
            self.auto_mark_ops[op_id] = a
            timing = {"service_ms": service_ms} if service_ms is not None else {}
            self.audit.append(AUTO_MARK_ACTOR, "auto_mark_recorded", booklet_id=self.booklet.booklet_id, **a, **timing)
            return revision
        if kind == "ws_auto_invalidate":
            return ws.invalidate_auto_marks(a["op_id"], a["question_id"], a["reason"], a["expected_revision"])
        if kind == "ws_step":
            return ws.record(a["op_id"], a["question_id"], a["option_id"], a["step_id"], Decision(a["decision"]),
                             _evidence(a["evidence"]), actor, a["expected_revision"], a.get("reason", ""))
        if kind == "ws_blank":
            return ws.confirm_blank(a["op_id"], a["question_id"], actor, a["expected_revision"])
        if kind == "ws_refer":
            return ws.refer(a["op_id"], a["question_id"], a["reason"], actor, a["expected_revision"])
        if kind == "ws_resolve":
            return ws.resolve_referral(a["op_id"], a["question_id"], actor, a["expected_revision"], a["note"])
        if kind == "ws_not_counted":
            return ws.set_not_counted(a["op_id"], a["question_id"], a.get("reason", ""), actor, a["expected_revision"],
                                      bool(a.get("counted", False)))
        if kind == "ws_adjudicate":
            return ws.adjudicate_option(a["op_id"], a["question_id"], a["option_id"], actor, a["expected_revision"],
                                        a["note"])
        raise ValueError(f"unknown command {kind}")


def load(session: Session, booklet: Booklet) -> BookletState:
    exam = session.get(Exam, booklet.exam_id)
    audit = PersistentAudit(session)
    audit.muted = True
    expected_pages = exam.expected_pages if booklet.page_count is None else booklet.page_count
    st = BookletState(booklet, exam, audit,
                      BookletCapture(Manifest(booklet.booklet_id, exam.set_id, expected_pages), audit,
                                     station=f"scan:{booklet.created_by}"),
                      _session=session)
    ops = session.scalars(select(Operation).where(Operation.booklet_id == booklet.id).order_by(Operation.seq)).all()
    for op in ops:
        st.apply(op.kind, op.args, op.actor)
        st.last_seq = op.seq
    audit.muted = False
    return st


def execute(session: Session, booklet: Booklet, kind: str, args: dict, actor: str,
            *, service_ms: float | None = None, commit: bool = True) -> tuple[BookletState, Any]:
    """Apply one command and commit. On success the command is stored; audit entries (including 'blocked'
    records written by a refused command) are persisted either way. A repeated op_id is acknowledged by the
    core without a second effect and is not stored again. With `commit=False` the caller owns the transaction: a
    successful command is only flushed, and a refused one raises without committing, so the caller must roll back."""
    with WRITE_LOCK:
        begin_write(session)
        st = load(session, booklet)
        if st.exam.closed_by:                                # archived exams accept no further commands
            raise ExamClosed(f"exam {st.exam.set_id} is closed: an administrator must reopen it first")
        repeat = kind.startswith("ws_") and st.ws is not None and st.ws.acknowledged(args.get("op_id", ""))
        try:
            result = st.apply(kind, args, actor, service_ms=service_ms)
        except Exception:
            if commit:          # else the caller rolls back, dropping its earlier flushed writes too
                st.audit.flush()
                session.commit()
            raise
        if not repeat:
            seq = (session.scalar(select(func.max(Operation.seq)).where(Operation.booklet_id == booklet.id)) or 0) + 1
            session.add(Operation(booklet_id=booklet.id, seq=seq, kind=kind, args=args, actor=actor))
            st.last_seq = seq
            if kind == "page_supersede" or (kind == "page_add" and
                                            sum(p.revision == 1 for p in st.capture.history) ==
                                            (booklet.page_count or st.exam.expected_pages)):
                from karma_web.jobs import enqueue
                from karma_web.processing import booklet_document
                if document := booklet_document(session, booklet.id):
                    enqueue(session, document)
        st.audit.flush()
        if commit:
            session.commit()
        else:
            session.flush()
        return st, result


class audited:
    """Context manager for writes outside booklet commands (scheme lifecycle, regions, transcriptions, gate 4):
    holds the write lock, yields the persistent audit log, then flushes it and commits with the other rows."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def __enter__(self) -> PersistentAudit:
        WRITE_LOCK.acquire()
        try:
            begin_write(self.session)
            self.audit = PersistentAudit(self.session)
        except Exception:
            WRITE_LOCK.release()
            raise
        return self.audit

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None:
                self.audit.flush()
                self.session.commit()
            else:
                self.session.rollback()
        finally:
            WRITE_LOCK.release()
