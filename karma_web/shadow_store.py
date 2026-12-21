"""Hidden machine proposals: generate M12 step proposals from confirmed transcriptions and gate their display.

Only text the examiner confirmed is used (never a raw machine reading). Display goes through the core ShadowLog,
which raises Hidden unless the admin enabled AI suggestions for the examination with a written authorisation.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from karma.marking.scheme import Scheme
from karma.scoring import maths
from karma.scoring.shadow import ShadowLog
from karma_web.db import ProposalRow

MODEL_VERSION = "m12-maths-parser-1"


def propose_maths(session: Session, log_audit, booklet_id: str, scheme: Scheme, question_id: str, option_id: str,
                  text: str) -> int:
    """Check each written line against every automatically checkable step of the option. Returns proposals made."""
    opt = scheme.question(question_id).option(option_id)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    log = ShadowLog()
    for step in opt.steps:
        if not step.check_result:
            verdict, line_used = maths.StepVerdict(maths.Status.REFER, "no automatic check in the signed scheme"), ""
        else:
            best = None
            for ln in lines:
                v = maths.verify_step(ln, step.check_result, step.check_method)
                if best is None or (v.status is maths.Status.EVIDENCED) or (
                        v.status is maths.Status.NOT_EVIDENCED and best[0].status is maths.Status.REFER):
                    best = (v, ln)
                if v.status is maths.Status.EVIDENCED:
                    break
            verdict, line_used = best or (maths.StepVerdict(maths.Status.REFER, "no text"), "")
        ticks = step.ticks if verdict.status is maths.Status.EVIDENCED else 0
        p = log.add(booklet_id, question_id, step.id, verdict.status.value, ticks, MODEL_VERSION,
                    {"option_id": option_id, "line": line_used, "reason": verdict.reason})
        session.add(ProposalRow(booklet_id=p.booklet_id, question_id=p.question_id, item_id=p.item_id,
                                proposal=p.proposal, proposed_ticks=p.proposed_ticks, model_version=p.model_version,
                                detail=p.detail, timestamp=p.timestamp))
    log_audit.append("system", "shadow_proposals_made", booklet_id=booklet_id, question_id=question_id,
                     option_id=option_id, count=len(opt.steps), model_version=MODEL_VERSION)
    return len(opt.steps)


def for_examiner(session: Session, booklet_id: str, authorisation_ref: str | None) -> list[dict]:
    """Raises karma.scoring.shadow.Hidden unless the examination's AI suggestions are enabled (authorisation_ref)."""
    log = ShadowLog()
    if authorisation_ref:
        log.authorise_display(authorisation_ref)
    rows = session.scalars(select(ProposalRow).where(ProposalRow.booklet_id == booklet_id)
                           .order_by(ProposalRow.id)).all()
    log.restore(_proposal(r) for r in rows)
    latest: dict[tuple[str, str], dict] = {}
    for p in log.for_examiner(booklet_id):                    # the core decides visibility
        latest[(p.question_id, p.item_id)] = {"question_id": p.question_id, "item_id": p.item_id,
                                              "proposal": p.proposal, "proposed_ticks": p.proposed_ticks,
                                              "model_version": p.model_version, "detail": p.detail,
                                              "timestamp": p.timestamp}
    return list(latest.values())


def _proposal(r: ProposalRow):
    from karma.scoring.shadow import Proposal
    return Proposal(r.booklet_id, r.question_id, r.item_id, r.proposal, r.proposed_ticks, r.model_version,
                    r.detail, r.timestamp)
