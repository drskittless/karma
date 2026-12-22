"""Acceptance tests from docs/product/reference/PROJECT_SPEC.md section 11 (synthetic data only).
Covered here: AT-01, 02, 03, 05, 06, 09, 10 (and 10b), 11, 12, 13, 14, 15, 16, 17, 18, 22.
AT-04, AT-07, AT-08 and AT-19 were removed in Phase 1 together with the unused spec stubs they covered. AT-04 is only
partly covered elsewhere: tests/test_web_api.py quarantines an already-used booklet ID (an unknown ID is not tested)."""
import hashlib
import json
from fractions import Fraction

import pytest

from karma.access import PermissionDenied, Role, require
from karma.audit import AuditLog
from karma.capture.reconcile import BookletCapture, Kind, ReleaseBlocked, reconcile
from karma.domain import QuestionState
from karma.export import ExportBlocked, export
from karma.fixtures import q21a, synthetic
from karma.marking.scheme import SchemeError
from karma.marking.totals import compute
from karma.marking.workspace import Conflict, Decision, Workspace

from conftest import ev

A, N, H = Decision.AWARD, Decision.NO_AWARD, Decision.HOLD


def kinds(ds):
    return {(d.kind, d.page_no) for d in ds}


def mark_q21a(ws, cap, decisions=(A, A, A), start=0):
    for i, (step, d) in enumerate(zip(("A1", "A2", "A3"), decisions)):
        ws.record(f"op-a{i}", "Q21", "A", step, d, ev(cap, 7), "ex1", ws.revision("Q21"),
                  reason="last digit obscured" if d is H else "")


def mark_q22(ws, cap, decisions=(A, A)):
    for i, (step, d) in enumerate(zip(("S1", "S2"), decisions)):
        ws.record(f"op-q22-{i}", "Q22", "A", step, d, ev(cap, 8), "ex1", ws.revision("Q22"))


# ---- Capture -------------------------------------------------------------------------------
def test_at01_missing_page_blocks_release(audit):
    m = synthetic.manifest()
    cap = BookletCapture(m, audit, "st")
    for p in synthetic.pages(m, "missing", at=6):
        cap.add(p)
    with pytest.raises(ReleaseBlocked) as e:
        cap.release("op")
    assert kinds(e.value.discrepancies) == {(Kind.MISSING, 6)}
    assert not cap.released


def test_at02_duplicates_flagged():
    m = synthetic.manifest()
    assert (Kind.DUPLICATE_PAGE, 3) in kinds(reconcile(m, synthetic.pages(m, "duplicate", at=3)))
    assert (Kind.DUPLICATE_IMAGE, 4) in kinds(reconcile(m, synthetic.pages(m, "duplicate_image", at=3)))


def test_page_added_after_release_invalidates_release(released):
    cap, _ = released
    cap.add(synthetic.page(cap.manifest.booklet_id, 1, rev=2))
    assert (Kind.DUPLICATE_PAGE, 1) in kinds(cap.check())
    assert not cap.released


def test_zero_expected_pages_blocks_release(audit):
    cap = BookletCapture(synthetic.manifest(pages=0), audit, "station")
    with pytest.raises(ReleaseBlocked):
        cap.release("operator")
    assert not cap.released


def test_at03_mislinked_page_flagged_and_missing():
    m = synthetic.manifest()
    ks = kinds(reconcile(m, synthetic.pages(m, "mislinked", at=5)))
    assert (Kind.MISLINKED, 5) in ks and (Kind.MISSING, 5) in ks


def test_at05_blank_retained_and_needs_confirmation(audit):
    m = synthetic.manifest()
    cap = BookletCapture(m, audit, "st")
    for p in synthetic.pages(m, "blank", at=8):
        cap.add(p)
    assert (Kind.BLANK_UNCONFIRMED, 8) in kinds(cap.check())
    cap.confirm_blank(8, "op")
    cap.release("op")
    assert any(p.page_no == 8 and p.blank_suspected for p in cap.current())   # image kept


def test_at06_rescan_after_marking_invalidates(released, audit):
    cap, ws = released
    mark_q21a(ws, cap)
    old = ev(cap, 7)
    cap.supersede(7, "new-sum", "masters/p07r2.png", reason="glare over line 4")
    assert not ws.marks and len(ws.invalidated) == 3
    assert any(p.key == old[0] for p in cap.history)                          # prior image preserved
    assert compute(ws.scheme, ws).questions["Q21"].state is QuestionState.PENDING
    assert audit.find("page_rescanned", page_no=7)[0].data["reason"] == "glare over line 4"
    with pytest.raises(ValueError):
        cap.supersede(7, "x", "y", reason="")


# ---- Marking -------------------------------------------------------------------------------
def test_at09_supplement_linked_and_unknown_flagged(audit):
    m = synthetic.manifest(supplements=("SUP1",))
    ps = synthetic.pages(m) + [synthetic.page(m.booklet_id, 1, supplement="SUP1"),
                               synthetic.page(m.booklet_id, 1, supplement="SUP2")]
    ks = kinds(reconcile(m, ps))
    assert ks == {(Kind.UNKNOWN_SUPPLEMENT, 1)}
    # one answer may cite the main page and the linked supplement together
    cap = BookletCapture(m, audit, "st")
    for p in ps[:-1]:
        cap.add(p)
    cap.release("op")
    ws = Workspace(q21a.scheme(), m.booklet_id, m.set_id, audit)
    evidence = ev(cap, 7) + (ps[-2].key,)
    ws.record("o1", "Q21", "A", "A1", A, evidence, "ex1", 0)
    assert ws.marks[("Q21", "A", "A1")].evidence == evidence


def test_at10_both_or_options_referred_never_maximised(released):
    cap, ws = released
    mark_q21a(ws, cap, (N, N, N))                                   # option A scores 0
    ws.record("ob1", "Q21", "B", "B1", A, ev(cap, 7), "ex1", ws.revision("Q21"))
    ws.record("ob2", "Q21", "B", "B2", A, ev(cap, 7), "ex1", ws.revision("Q21"))  # option B would score 2
    r = compute(ws.scheme, ws).questions["Q21"]
    assert r.state is QuestionState.REFERRED and r.ticks == 0


def test_at10b_lead_rules_or_option_with_note_never_by_score(released):
    cap, ws = released
    mark_q21a(ws, cap, (A, A, A))                                   # option A would score 4 ticks
    ws.record("ob1", "Q21", "B", "B1", N, ev(cap, 7), "ex1", ws.revision("Q21"))
    with pytest.raises(ValueError):
        ws.adjudicate_option("l0", "Q21", "B", "lead", ws.revision("Q21"), note="")
    ws.adjudicate_option("l1", "Q21", "B", "lead", ws.revision("Q21"), note="authority: mark option B")
    r = compute(ws.scheme, ws).questions["Q21"]
    assert (r.option_id, r.excluded_options) == ("B", ("A",))      # the ruling, not the higher score
    assert r.state is QuestionState.PENDING                          # B2 still needs a decision


def test_at11_zero_distinct_from_missing(released):
    cap, ws = released
    mark_q21a(ws, cap, (N, N, N))
    res = compute(ws.scheme, ws)
    assert (res.questions["Q21"].state, res.questions["Q21"].ticks) == (QuestionState.MARKED, 0)
    assert res.questions["Q22"].state is QuestionState.PENDING


def test_at12_q21a_full_marks(released):
    cap, ws = released
    mark_q21a(ws, cap)
    r = compute(ws.scheme, ws).questions["Q21"]
    assert (r.state, r.ticks, r.ticks * ws.scheme.tick) == (QuestionState.MARKED, 4, Fraction(2))
    assert r.ticks <= ws.scheme.question("Q21").max_ticks


def test_at13_obscured_digit_holds_step_and_dependent(released):
    cap, ws = released
    mark_q21a(ws, cap, (A, H, A))
    r = compute(ws.scheme, ws).questions["Q21"]
    assert r.state is QuestionState.PENDING
    assert any("A2: held" in n for n in r.notes) and any("A3: held because prerequisite A2" in n for n in r.notes)


def test_at14_concurrent_edit_conflict(released):
    cap, ws = released
    seen = ws.revision("Q21")
    ws.record("e1", "Q21", "A", "A1", A, ev(cap, 7), "ex1", seen)
    with pytest.raises(Conflict):
        ws.record("e2", "Q21", "A", "A1", N, ev(cap, 7), "ex2", seen)
    assert ws.marks[("Q21", "A", "A1")].decision is A


def test_at15_resume_replays_without_duplicate(released):
    cap, ws = released
    ws.record("r1", "Q21", "A", "A1", A, ev(cap, 7), "ex1", 0)
    # connection drops; client replays every unconfirmed op with the revision it originally saw
    assert ws.record("r1", "Q21", "A", "A1", A, ev(cap, 7), "ex1", 0) == 1
    ws.record("r2", "Q21", "A", "A2", A, ev(cap, 7), "ex1", ws.revision("Q21"))
    assert ws.revision("Q21") == 2 and len(ws.marks) == 2


def test_at16_export_blocked_until_resolved(released, audit):
    cap, ws = released
    mark_q21a(ws, cap, (A, H, A))
    with pytest.raises(ExportBlocked) as e:
        export(cap, ws.scheme, ws, compute(ws.scheme, ws), "ex1", audit)
    assert any("unresolved" in r for r in e.value.reasons)

    ws.record("fix", "Q21", "A", "A2", A, ev(cap, 7), "ex1", ws.revision("Q21"))
    mark_q22(ws, cap)
    good = compute(ws.scheme, ws)
    tampered = compute(ws.scheme, ws)
    object.__setattr__(tampered, "questions", {**tampered.questions,
                       "Q22": tampered.questions["Q22"].__class__("Q22", QuestionState.MARKED, 3, "A")})
    with pytest.raises(ExportBlocked, match="total mismatch"):
        export(cap, ws.scheme, ws, tampered, "ex1", audit)
    with pytest.raises(ExportBlocked, match="sign-off"):
        export(cap, ws.scheme, ws, good, None, audit)

    other = q21a.scheme(version="v2-amended")
    with pytest.raises(ExportBlocked, match="different scheme"):
        export(cap, other, ws, good, "ex1", audit)

    out = export(cap, ws.scheme, ws, good, "ex1", audit)
    assert out["total"] == "4"


def test_export_rechecks_capture_with_stale_release_flag(released, audit):
    cap, ws = released
    mark_q21a(ws, cap)
    mark_q22(ws, cap)
    cap.add(synthetic.page(cap.manifest.booklet_id, 1, rev=2))
    cap.released = True  # Simulate a stale release state.
    with pytest.raises(ExportBlocked):
        export(cap, ws.scheme, ws, compute(ws.scheme, ws), "ex1", audit)
    assert not audit.find("exported")


@pytest.mark.parametrize(("tick", "q21_marks", "q22_marks", "total"), [
    ("1/4", "0.50", "0.50", "1"),
    ("1/3", "0.67", "0.67", "1.33"),
    ("1/16", "0.12", "0.12", "0.25"),
    ("3/16", "0.38", "0.38", "0.75"),
])
def test_export_rounds_exact_marks_in_receipt(released, audit, tick, q21_marks, q22_marks, total):
    cap, _ = released
    scheme = q21a.scheme(signed=False)
    scheme.tick = Fraction(tick)
    scheme.activate("admin")
    ws = Workspace(scheme, cap.manifest.booklet_id, cap.manifest.set_id, audit)
    mark_q21a(ws, cap, (A, A, N))
    mark_q22(ws, cap, (A, N))

    payload = export(cap, scheme, ws, compute(scheme, ws), "ex1", audit)
    token = payload.pop("receipt_token")
    assert payload["total"] == total
    assert payload["questions"]["Q21"]["marks"] == q21_marks
    assert payload["questions"]["Q22"]["marks"] == q22_marks
    assert token == hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    assert audit.find("exported")[0].data["receipt_token"] == token


def test_at17_unsigned_scheme_cannot_activate(audit):
    draft = q21a.scheme(signed=False)
    with pytest.raises(SchemeError):
        Workspace(draft, "BK0001", synthetic.SET_ID, audit)
    with pytest.raises(SchemeError):
        draft.review("lead_maths")                       # author cannot self-review
    with pytest.raises(SchemeError):
        Workspace(q21a.scheme(), "BK0001", "OTHER-SET", audit)


def test_at18_audit_traces_every_mark(released, audit):
    cap, ws = released
    mark_q21a(ws, cap)
    e = audit.find("step_decided", step_id="A3")[0]
    assert e.data["evidence"] == list(ev(cap, 7)) == [("BK0001", 7, 1)]
    assert e.data["scheme_version"] == "v1" and e.data["decision"] == "award" and e.timestamp
    assert audit.verify()
    object.__setattr__(audit.entries[1], "actor", "intruder")   # tamper with history
    assert not audit.verify()


def test_at22_scanner_cannot_mark():
    with pytest.raises(PermissionDenied):
        require(Role.SCANNER, "mark")
    require(Role.TEACHER, "mark")
    with pytest.raises(PermissionDenied):
        require(Role.TEACHER, "activate_scheme")            # teachers never change the official scheme
    with pytest.raises(PermissionDenied):
        require(Role.SCANNER, "view_answer_key")
    assert {r.value for r in Role} == {"admin", "teacher", "scanner"}


def test_single_admin_activation_needs_clean_validation():
    from karma.fixtures import q21a
    from karma.marking.scheme import SchemeError, Status
    s = q21a.scheme(signed=False)
    with pytest.raises(SchemeError):
        s.activate("admin", ["Q21/A/A1: marks not set"])
    assert s.status is Status.DRAFT
    s.activate("admin")
    assert s.status is Status.SIGNED and s.signer == "admin"
    s.ensure_active_for(s.set_id)
    with pytest.raises(SchemeError):
        s.activate("admin")                                  # already active
