"""First-milestone demo on synthetic data: blocked booklet -> rescan -> release -> mark -> rescan invalidates -> export."""
from karma.audit import AuditLog
from karma.capture.reconcile import BookletCapture, ReleaseBlocked
from karma.export import export
from karma.fixtures import q21a, synthetic
from karma.marking.totals import compute
from karma.marking.workspace import Decision, Workspace

audit = AuditLog()
m = synthetic.manifest()
cap = BookletCapture(m, audit, "station-1")
for p in synthetic.pages(m, "missing", at=7):
    cap.add(p)

print("1. Release attempt")
try:
    cap.release("operator-1")
except ReleaseBlocked as e:
    print("   BLOCKED:", e)

print("2. Operator rescans the missing page 7")
cap.supersede(7, synthetic.checksum("BK0001", 7, "rescan"), "masters/BK0001/main/p07r1.png",
              reason="page 7 skipped during capture")
cap.release("operator-1")
print("   released:", cap.released)

ws = Workspace(q21a.scheme(), m.booklet_id, m.set_id, audit)
cap.on_supersede(ws.invalidate_page)
ev7 = tuple(p.key for p in cap.current() if p.page_no == 7)
ev8 = tuple(p.key for p in cap.current() if p.page_no == 8)
for i, s in enumerate(("A1", "A2", "A3")):
    ws.record(f"a{i}", "Q21", "A", s, Decision.AWARD, ev7, "teacher-1", ws.revision("Q21"))
for i, s in enumerate(("S1", "S2")):
    ws.record(f"b{i}", "Q22", "A", s, Decision.AWARD, ev8, "teacher-1", ws.revision("Q22"))
print("3. Marked. Total =", compute(ws.scheme, ws).total)

print("4. A clearer scan of page 7 arrives after marking")
cap.supersede(7, synthetic.checksum("BK0001", 7, "glare-fix"), "masters/BK0001/main/p07r2.png", reason="glare on line 4")
res = compute(ws.scheme, ws)
print("   Q21 now:", res.questions["Q21"].state.value, "| invalidated decisions:", len(ws.invalidated))
print("   earlier images kept:", [(p.page_no, p.revision) for p in cap.history if p.page_no == 7])

cap.release("operator-1")
ev7 = tuple(p.key for p in cap.current() if p.page_no == 7)
for i, s in enumerate(("A1", "A2", "A3")):
    ws.record(f"c{i}", "Q21", "A", s, Decision.AWARD, ev7, "teacher-1", ws.revision("Q21"))
out = export(cap, ws.scheme, ws, compute(ws.scheme, ws), "teacher-1", audit)
print("5. Exported total", out["total"], "| receipt", out["receipt_token"][:12], "| audit chain ok:", audit.verify())
