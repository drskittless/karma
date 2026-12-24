"""Request and response bodies for the HTTP API."""

from fractions import Fraction
from graphlib import CycleError, TopologicalSorter
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from karma.contracts.marking import Route, StepKind, Subject
from karma_web import pdfs


class LoginIn(BaseModel):
    username: str
    password: str


class ExamIn(BaseModel):
    set_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    title: str = Field(min_length=1, max_length=256)
    expected_pages: int = Field(ge=1, le=pdfs.MAX_PAGES)
    demo: bool = False                                   # synthetic demo exam (Demo Mode only)
    assign_all: bool = True                              # assign every active teacher and scanner (admin can change)
    class_name: str = Field(default="", max_length=64)
    subject: str = Field(default="", max_length=128)
    session_name: str = Field(default="", max_length=64)
    exam_date: str = Field(default="", max_length=10)
    duration_minutes: int | None = Field(default=None, ge=1, le=600)
    max_marks: str = Field(default="", pattern=r"^(\d+(\.\d+)?(/\d+)?)?$")
    pass_marks: str = Field(default="", pattern=r"^(\d+(\.\d+)?(/\d+)?)?$")

    _date = field_validator("exam_date", mode="before")(lambda v: _iso_date(v))


class SchemeNewIn(BaseModel):
    version: str = Field(default="", max_length=32, pattern=r"^[A-Za-z0-9._-]*$")   # empty: the server picks one
    doc: dict | None = None
    prefill_from_pdf: bool = False


class SchemeDocIn(BaseModel):
    doc: dict
    split_equally: bool = False                              # re-split every question's marks equally (D32)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class WithdrawIn(ReasonIn):
    revision: int


class WsBase(BaseModel):
    op_id: str = Field(min_length=8, max_length=64)
    expected_revision: int = Field(ge=0)


class RegionIn(WsBase):
    page_no: int
    revision: int
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)
    question_id: str
    option_id: str
    view_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")   # the image the screen showed


class StepIn(WsBase):
    question_id: str
    option_id: str
    step_id: str
    decision: str
    reason: str = ""


class ReferIn(WsBase):
    reason: str = Field(min_length=3, max_length=500)


class NotCountedIn(WsBase):
    reason: str = Field(default="", max_length=500)
    counted: bool = False


class ResolveIn(WsBase):
    note: str = Field(min_length=3, max_length=500)


class AdjudicateIn(ResolveIn):
    option_id: str


class SuggestionAcceptIn(WsBase):
    option_id: str = "A"


class TranscriptionIn(BaseModel):
    text: str = Field(max_length=20_000)


class SignoffIn(BaseModel):
    scheme_fingerprint: str
    questions: dict[str, dict]


class ExamMetaIn(BaseModel):
    auto_mark: bool | None = None
    title: str | None = Field(default=None, min_length=1, max_length=256)
    expected_pages: int | None = Field(default=None, ge=1, le=pdfs.MAX_PAGES)
    class_name: str | None = Field(default=None, max_length=64)
    subject: str | None = Field(default=None, max_length=128)
    session_name: str | None = Field(default=None, max_length=64)
    exam_date: str | None = Field(default=None, max_length=10)
    duration_minutes: int | None = Field(default=None, ge=1, le=600)
    max_marks: str | None = Field(default=None, pattern=r"^(\d+(\.\d+)?(/\d+)?)?$")
    pass_marks: str | None = Field(default=None, pattern=r"^(\d+(\.\d+)?(/\d+)?)?$")

    _date = field_validator("exam_date", mode="before")(lambda v: _iso_date(v))


class DeleteExamIn(BaseModel):
    confirm_set_id: str
    keep_backup: bool = True


class ThresholdIn(BaseModel):
    threshold: float = Field(ge=0.5, le=0.999)


class ReaderIn(BaseModel):
    reader: str = Field(pattern=r"^(|text|maths)$")          # "" = from the subject (Exam.reader_kind)


class MachineDecideIn(BaseModel):
    decision: str = Field(pattern=r"^(award|no_award|hold)$")
    reason: str = Field(default="", max_length=500)
    view_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")   # the image the screen showed


class PageImageIn(BaseModel):
    page_no: int
    revision: int
    view_sha: str = Field(pattern=r"^[0-9a-f]{64}$")


class ApproveIn(BaseModel):
    pages: list[PageImageIn] | None = Field(default=None, max_length=pdfs.MAX_PAGES)   # the images the screen showed


_MarkId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
_MarkInput = (
    Annotated[int, Field(strict=True, ge=0, le=10**12)]
    | Annotated[str, StringConstraints(max_length=24, pattern=r"^[0-9]+(?:\.[0-9]+|/[1-9][0-9]*)?$")]
)


class MarkQuestionStepIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: _MarkId
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1024)]
    marks: _MarkInput
    kind: StepKind
    accepted: list[Annotated[str, StringConstraints(max_length=512)]] = Field(default_factory=list, max_length=8)
    requires: list[_MarkId] = Field(default_factory=list, max_length=32)
    carry_forward: bool = False
    check_method: str = Field(default="", max_length=128)


class MarkQuestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    question_id: _MarkId
    subject: Subject
    question_text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    max_marks: _MarkInput
    steps: list[MarkQuestionStepIn] = Field(min_length=1, max_length=32)
    answer_image: str | None = Field(default=None, min_length=1, description="Base64-encoded PNG or JPEG")
    answer_text: str | None = Field(default=None, max_length=20_000)
    option_id: _MarkId | None = None
    or_group: _MarkId | None = None

    @model_validator(mode="after")
    def check_request(self):
        if (self.answer_image is None) == (self.answer_text is None):
            raise ValueError("provide exactly one of answer_image and answer_text")
        if self.answer_text is not None and not self.answer_text.strip():
            raise ValueError("answer_text must not be blank")
        maximum = Fraction(self.max_marks)
        marks = [Fraction(step.marks) for step in self.steps]
        if any(mark <= 0 for mark in marks):
            raise ValueError("each step must have positive marks")
        if maximum <= 0 or sum(marks) != maximum:
            raise ValueError("step marks must sum to the positive question maximum")
        prereqs = {step.id: step.requires for step in self.steps}
        if len(prereqs) != len(self.steps):
            raise ValueError("step IDs must be unique")
        for required in prereqs.values():
            if len(set(required)) != len(required) or any(step not in prereqs for step in required):
                raise ValueError("prerequisites must reference distinct step IDs")
        try:
            TopologicalSorter(prereqs).prepare()
        except CycleError:
            raise ValueError("step prerequisites must be acyclic") from None
        return self


class MarkQuestionStepOut(BaseModel):
    step: str
    awarded: str
    suggested: str | None = None            # only for the teacher to consider; never a mark
    evidence_text: str
    confidence: float
    box: tuple[float, float, float, float] | None


class LineReadOut(BaseModel):
    text: str
    confidence: float


class MarkQuestionOut(BaseModel):
    question_id: str
    marks: str | None
    suggested_marks: str | None = None      # teacher route only, when every step could be checked; never 0
    max_marks: str
    confidence: float
    route: Route
    steps: list[MarkQuestionStepOut]
    reason: str
    model: str
    model_version: str
    threshold: float
    timings: dict[str, int]
    lines_read: list[LineReadOut] = []
    provisional: bool = True


class AiConfigIn(BaseModel):
    enabled: bool
    authorisation_ref: str = Field(default="", max_length=256)
    confirm: bool = False


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=128)
    role: str = Field(pattern=r"^(teacher|scanner)$")
    password: str = Field(min_length=10, max_length=200)


class UserPatchIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    role: str | None = Field(default=None, pattern=r"^(teacher|scanner)$")
    active: bool | None = None
    password: str | None = Field(default=None, min_length=10, max_length=200)
    clear_review: bool = False


class AssignmentsIn(BaseModel):
    user_ids: list[int]


class RescanRequestIn(BaseModel):
    page_no: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=500)


class RemarkIn(BaseModel):
    text: str = Field(max_length=2000)


class RotateIn(BaseModel):
    revision: int
    degrees: int


class BookletPatchIn(BaseModel):
    roll_number: str = Field(max_length=32, pattern=r"^[A-Za-z0-9/._-]*$")


def _iso_date(v):
    """Exam date as YYYY-MM-DD. Accepts YYYY-MM-DD, DD-MM-YYYY, DD/MM/YYYY and DD.MM.YYYY (day first, as in India)."""
    if v is None or str(v).strip() == "":
        return v if v is None else ""
    import re
    from datetime import date
    s = str(v).strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s) or None
    if m:
        y, mo, d = map(int, m.groups())
    elif m2 := re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", s):
        d, mo, y = map(int, m2.groups())
    else:
        raise ValueError("enter the date as DD/MM/YYYY or YYYY-MM-DD, e.g. 10/03/2027")
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        raise ValueError(f"{s} is not a real date") from None
