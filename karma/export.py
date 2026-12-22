"""M22 Export: only a released, signed, independently reconciled, fully resolved result leaves the system."""
from __future__ import annotations

import hashlib
import json
from fractions import Fraction

from karma.audit import AuditLog
from karma.capture.reconcile import BookletCapture
from karma.marking.scheme import Scheme, SchemeError
from karma.marking.totals import BookletResult, compute
from karma.marking.workspace import Workspace


class ExportBlocked(Exception):
    def __init__(self, reasons: list[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def format_marks(marks: Fraction) -> str:
    """Render fractional marks to two decimal places using exact half-even rounding."""
    return str(marks.numerator) if marks.denominator == 1 else format(marks, ".2f")


def export(capture: BookletCapture, scheme: Scheme, ws: Workspace, submitted: BookletResult,
           signed_by: str | None, audit: AuditLog) -> dict:
    reasons: list[str] = []
    if not capture.released:
        reasons.append("capture not released (reconciliation incomplete)")
    reasons.extend(f"capture: {d.kind.value}@{d.page_no}: {d.detail}" for d in capture.check())
    try:
        scheme.ensure_active_for(capture.manifest.set_id)
    except SchemeError as e:
        reasons.append(f"scheme: {e}")
    if submitted.scheme_fingerprint != scheme.fingerprint:
        reasons.append("submitted result was computed with a different scheme version")
    server = compute(scheme, ws)                       # independent server-side recomputation
    if server.total_ticks != submitted.total_ticks or server.questions != submitted.questions:
        reasons.append(f"total mismatch: submitted {submitted.total}, server {server.total}")
    if server.unresolved:
        reasons.append(f"unresolved questions: {server.unresolved}")
    if not signed_by:
        reasons.append("examiner sign-off missing")
    if reasons:
        audit.append(signed_by or "system", "export_blocked", booklet_id=capture.manifest.booklet_id, reasons=reasons)
        raise ExportBlocked(reasons)

    payload = {
        "booklet_id": capture.manifest.booklet_id,
        "set_id": capture.manifest.set_id,
        "scheme_version": scheme.version,
        "scheme_fingerprint": scheme.fingerprint,
        "total": format_marks(server.total),
        "questions": {q: {"state": r.state.value, "marks": format_marks(r.ticks * scheme.tick), "option": r.option_id}
                      for q, r in server.questions.items()},
        "signed_by": signed_by,
        "pages": [list(p.key) for p in capture.current()],
    }
    payload["receipt_token"] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    audit.append(signed_by, "exported", booklet_id=capture.manifest.booklet_id, receipt_token=payload["receipt_token"])
    return payload
