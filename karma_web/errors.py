"""Core exceptions mapped onto HTTP status codes."""

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from karma.access import PermissionDenied
from karma.capture.reconcile import ReleaseBlocked
from karma.export import ExportBlocked
from karma.marking.scheme import SchemeError
from karma.marking.workspace import Conflict
from karma.scoring.shadow import Hidden
from karma_web import pdfs, reading
from karma_web.state import ExamClosed


def _err(status: int, detail):
    return JSONResponse(status_code=status, content={"detail": detail})


def _disc(d) -> dict:
    return {"kind": d.kind.value, "page_no": d.page_no, "detail": d.detail}


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(PermissionDenied, lambda r, e: _err(403, str(e)))
    app.add_exception_handler(Hidden, lambda r, e: _err(403, str(e)))
    app.add_exception_handler(Conflict, lambda r, e: _err(409, str(e)))
    app.add_exception_handler(SchemeError, lambda r, e: _err(422, str(e)))
    app.add_exception_handler(pdfs.PdfError, lambda r, e: _err(422, str(e)))
    app.add_exception_handler(ReleaseBlocked, lambda r, e: _err(409, {
        "message": "release blocked", "discrepancies": [_disc(d) for d in e.discrepancies]}))
    app.add_exception_handler(ExportBlocked, lambda r, e: _err(409, {"message": "export blocked",
                                                                     "reasons": list(e.reasons)}))
    app.add_exception_handler(reading.ReadingUnavailable, lambda r, e: _err(503, str(e)))
    app.add_exception_handler(ExamClosed, lambda r, e: _err(409, str(e)))
    # unknown question/option/step IDs and rule violations raised by the core (e.g. "a hold needs a reason")
    app.add_exception_handler(KeyError, lambda r, e: _err(422, f"unknown ID: {e.args[0] if e.args else e}"))
    app.add_exception_handler(ValueError, lambda r, e: _err(422, str(e)))
