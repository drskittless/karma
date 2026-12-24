"""Diagnostics, settings and the audit log."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from karma.access import PermissionDenied, Role
from karma_web import processing, reading
from karma_web.db import Booklet
from karma_web.deps import assigned, Cfg, DB, Me, need

router = APIRouter()


@router.get("/api/admin/readers")
def admin_readers(u: Me, settings: Cfg):
    if u.role != Role.ADMIN.value:                        # reasons carry model paths and exception text
        raise HTTPException(403, "admin only")
    return reading.reader_status(settings)


@router.get("/api/health")
def health(s: DB, settings: Cfg):
    s.execute(select(1))
    return {"ok": True, "machine_reading": settings.hwr_model or "off", "readers": {k: {x: v[x] for x in ("model", "state")}
                                                     for k, v in reading.reader_status(settings).items()},
            "capabilities": {
                "pdf_text_layer": "available",
                "handwriting_reading": (f"{settings.hwr_model}: raw readings, unconfirmed, accuracy on real "
                                        "handwriting unmeasured") if settings.hwr_model else "off: manual transcription",
                "orientation": "auto 0/90/270 by reading confidence" if settings.hwr_model else "off",
                "layout_detection": processing.LAYOUT_NOTE,
                "question_mapping": "suggested from question numbers read on the page; examiner accepts",
                "ai_suggestions": "per examination, off by default; admin enables with a written authorisation",
                "jobs": settings.job_mode,
                "auto_marker": settings.auto_marker,
                **({"sheet_tester": "trial: suggestions, not marks"} if settings.sheet_tester else {})}}


@router.get("/api/settings")
def get_settings(u: Me, settings: Cfg):
    need(u, "manage_settings")
    return {"background_jobs": settings.job_mode, "auto_marker": settings.auto_marker, "render_dpi": settings.render_dpi,
            "max_upload_mb": settings.max_upload_mb, "session_hours": settings.session_hours,
            "handwriting_model": settings.hwr_model or "off", "database": settings.db_url.split(":", 1)[0],
            "ai_suggestions": "per examination (exam page), off by default"}


@router.get("/api/audit")
def audit_view(u: Me, s: DB, booklet_id: str | None = None, limit: int = 200):
    from karma_web.state import PersistentAudit
    if u.role != Role.ADMIN.value:
        need(u, "review_answers")                        # teachers: history of one assigned booklet only
        b = s.scalars(select(Booklet).where(Booklet.booklet_id == (booklet_id or ""))).first()
        if b is None or not assigned(s, u, b.exam_id):
            raise PermissionDenied("teachers can view the history of an assigned answer sheet only")
    log = PersistentAudit(s)
    entries = [e for e in log.entries if booklet_id is None or e.data.get("booklet_id") == booklet_id]
    return {"verified": log.verify(), "count": len(log.entries),
            "entries": [{"seq": e.seq, "timestamp": e.timestamp, "actor": e.actor, "action": e.action,
                         "data": dict(e.data), "hash": e.hash} for e in entries[-max(1, min(limit, 2000)):]]}
