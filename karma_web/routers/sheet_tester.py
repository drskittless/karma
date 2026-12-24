"""Answer Sheet Tester (trial). Included only when KARMA_SHEET_TESTER is on; teachers and admins only."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Path, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

from karma_web.deps import Cfg, Me, need
from karma_web.sheet_tester import SheetTester, TesterBusy
from karma_web.uploads import read_upload

router = APIRouter(prefix="/api/sheet-tester")


class TurnIn(BaseModel):
    degrees: Literal[90, 180, 270]


class QuestionIn(BaseModel):
    marks: str = Field(max_length=10)
    expected: str = Field(max_length=500)


class NumberIn(BaseModel):
    question: str | None = Field(default=None, max_length=20)


class SuggestIn(BaseModel):
    subject: Literal["maths", "english"]
    answer: str | None = Field(default=None, max_length=20)


class RunIn(BaseModel):
    subject: Literal["maths", "english"] = "maths"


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


@router.post("/{kind}/file")
async def tester_paper(kind: Literal["paper", "scheme"], uid: UserId, t: Tester, settings: Cfg, file: UploadFile = File(...)):
    data = await read_upload(file, ("pdf", "image"), settings)
    await run_in_threadpool(_do, t.upload_paper, uid, kind, data)
    return t.view(uid)


@router.put("/questions/{qid}")
def tester_question(qid: Annotated[str, Path(pattern=r"^Q\d{1,2}[A-Za-z0-9().]{0,8}$")], body: QuestionIn, uid: UserId, t: Tester):
    _do(t.edit_question, uid, qid, body.marks, body.expected)
    return t.view(uid)


@router.put("/answers/{answer_id}")
def tester_number(answer_id: str, body: NumberIn, uid: UserId, t: Tester):
    _do(t.number, uid, answer_id, body.question)
    return t.view(uid)


@router.post("/suggest")
def tester_suggest(body: SuggestIn, uid: UserId, t: Tester):
    _do(t.suggest, uid, body.subject, body.answer)
    return t.view(uid)


@router.get("/pages/{page_no}/image")
def tester_image(page_no: int, uid: UserId, t: Tester):
    return Response(_do(t.image, uid, page_no), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/pages/{page_no}/turn")
def tester_turn(page_no: int, body: TurnIn, uid: UserId, t: Tester):
    _do(t.turn, uid, page_no, body.degrees)
    return t.view(uid)


@router.post("/run")
def tester_run(uid: UserId, t: Tester, body: RunIn | None = None):
    _do(t.run, uid, body.subject if body else "maths")
    return t.view(uid)


@router.post("/cancel")
def tester_cancel(uid: UserId, t: Tester):
    t.cancel(uid)
    return t.view(uid)


@router.delete("")
def tester_clear(uid: UserId, t: Tester):
    t.clear(uid)
    return t.view(uid)
