import pytest

from karma.audit import AuditLog
from karma.capture.reconcile import BookletCapture
from karma.fixtures import q21a, synthetic
from karma.marking.workspace import Workspace


@pytest.fixture
def audit():
    return AuditLog()


@pytest.fixture
def released(audit):
    """A reconciled, released synthetic booklet with a workspace wired to rescans."""
    m = synthetic.manifest()
    cap = BookletCapture(m, audit, "station-1")
    for p in synthetic.pages(m):
        cap.add(p)
    cap.release("operator-1")
    ws = Workspace(q21a.scheme(), m.booklet_id, m.set_id, audit)
    cap.on_supersede(ws.invalidate_page)
    return cap, ws


def ev(cap, page_no):
    """Evidence key of the current revision of a page."""
    return tuple(p.key for p in cap.current() if p.page_no == page_no)
