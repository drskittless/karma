"""Answer Sheet Tester (trial). Included only when KARMA_SHEET_TESTER is on; teachers and admins only."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel

from karma_web.deps import Cfg, Me, need
from karma_web.sheet_tester import SheetTester, TesterBusy
from karma_web.uploads import read_upload

router = APIRouter(prefix="/api/sheet-tester")


class TurnIn(BaseModel):
    degrees: Literal[90, 180, 270]


def tester_user(u: Me) -> int:
    need(u, "review_answers")
    return u.id


def get_tester(request: Request) -> SheetTester:
    return request.app.state.sheet_tester


UserId = Annotated[int, Depends(tester_user)]
Tester = Annotated[SheetTester, Depends(get_tester)]


def _do(fn, *args):
    try:
        return fn(*args)
    except TesterBusy as e:
        raise HTTPException(409, str(e)) from None
    except LookupError as e:
        raise HTTPException(404, str(e)) from None


@router.get("")
def tester_state(uid: UserId, t: Tester):
    return t.view(uid)


@router.post("/sheet")
async def tester_upload(uid: UserId, t: Tester, settings: Cfg, file: UploadFile = File(...)):
    data = await read_upload(file, ("pdf", "image"), settings)
    await run_in_threadpool(_do, t.upload, uid, data)
    return t.view(uid)


@router.get("/pages/{page_no}/image")
def tester_image(page_no: int, uid: UserId, t: Tester):
    return Response(_do(t.image, uid, page_no), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/pages/{page_no}/turn")
def tester_turn(page_no: int, body: TurnIn, uid: UserId, t: Tester):
    _do(t.turn, uid, page_no, body.degrees)
    return t.view(uid)


@router.post("/run")
def tester_run(uid: UserId, t: Tester):
    _do(t.run, uid)
    return t.view(uid)


@router.post("/cancel")
def tester_cancel(uid: UserId, t: Tester):
    t.cancel(uid)
    return t.view(uid)


@router.delete("")
def tester_clear(uid: UserId, t: Tester):
    t.clear(uid)
    return t.view(uid)
