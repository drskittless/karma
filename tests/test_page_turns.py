"""A page turned while its maths is being read (#53): every answer line is read before scoring, or the teacher
reads the answer. Stub readers and made-up data only."""
from __future__ import annotations

from dataclasses import replace

import pytest
from sqlalchemy import null

from karma_web import demo, jobs, processing, reading
from karma_web.db import Document, DocumentPage, MachineScore
from karma_ml.hwr.recognizers import Reading
from tests.test_autoscore import _maths_booklet, _rescore
from tests.test_web_api import H, client, settings  # noqa: F401


def _line(text, y, x=0.3):
    return {"text": text, "confidence": 0.999, "box": [x, y, 0.3, 0.02]}


def _upside_down(lines):
    """The lines as stored for a page that lies upside down."""
    return [{**ln, "box": [round(1 - ln["box"][0] - ln["box"][2], 4), round(1 - ln["box"][1] - ln["box"][3], 4),
                           *ln["box"][2:]]} for ln in lines]


# Line heights differ, upright and turned, so the stub reader can tell from a box which line it is reading.
Q22 = [_line("22) equations", 0.30, 0.02), _line("x = 2", 0.40)]
Q22_WHOLE = [*Q22, _line("x = 9", 0.80)]
Q21_PAGE = [_line("21. a", 0.05, 0.02)]
CONTINUED = [_line("x = 9", 0.15), _line("21. a", 0.54, 0.02), _line("x = 1", 0.66)]


class Booklet:
    """A processed maths booklet laid out by the test, with a maths reader that reads the line it is shown."""

    name = "stub-maths"

    def __init__(self, client, H, settings, monkeypatch, pages):
        b, self.sessions, self.pk = _maths_booklet(client, H, settings, monkeypatch)
        self.client, self.H, self.id = client, H, b["id"]
        client.app.state.jobs.mode = "off"               # a turn or rescan only queues: the tests run the work
        self.settings = replace(settings, maths_model="stub-maths")
        self.read: list[list[str]] = []                  # the lines of each call to the reader
        self.turns: list[int] = []
        self.on_read = None                              # called during inference with the lines being read
        self.lines = {}
        for page in pages.values():
            for ln in [*page, *_upside_down(page)]:
                self.lines[ln["box"][1] + ln["box"][3] / 2] = ln["text"]
        with self.sessions() as s:
            rows = s.query(DocumentPage).filter_by(document_id=self.pk).order_by(DocumentPage.page_no).all()
            for r in rows:
                r.lines = pages.get(r.page_no, [])
                r.markers = processing.find_markers(r.lines, r.page_no)
            s.query(DocumentPage).filter_by(document_id=self.pk).update({"maths_lines": null(), "maths_attempts": 0})
            s.query(MachineScore).delete()
            s.commit()
            self.keys = [(r.page_no, r.revision) for r in rows]
        monkeypatch.setattr(processing, "_maths_model", lambda _: (self, "stub-maths"))

    def read_lines(self, img, boxes):
        ys = [(b[1] + b[3]) / 2 / img.shape[0] for b in boxes]
        texts = [next((t for c, t in self.lines.items() if abs(c - y) < 0.008), "?") for y in ys]
        self.read.append(texts)
        if len(self.read) > 12:                          # BaseException: the code cannot take it for a bad crop
            pytest.fail("the reader is called again and again: is the per-page read limit broken?")
        if self.on_read:
            self.on_read(texts)
        return [Reading(t, 0.999, b, 0.95) for t, b in zip(texts, boxes)]

    def turn(self, page_no, degrees=180):
        r = self.client.post(f"/api/booklets/{self.id}/pages/{page_no}/rotate",
                             json={"revision": 1, "degrees": degrees}, headers=self.H["scanner"])
        self.turns.append(r.status_code)

    def process(self):
        processing.process_document(self.sessions, self.settings, self.pk)
        with self.sessions() as s:
            d = s.get(Document, self.pk)
            assert d.status == "processed", d.message
        assert set(self.turns) <= {200}

    def maths_pass(self):
        with self.sessions() as s:
            processing._maths_pass(s, self.settings, s.get(Document, self.pk), self.keys)

    def page(self, page_no):
        with self.sessions() as s:
            return s.query(DocumentPage).filter_by(document_id=self.pk, page_no=page_no).one()

    def stored(self, page_no):
        lines = self.page(page_no).maths_lines
        return None if lines is None else [ln["latex"] for ln in lines]

    def q22(self):
        with self.sessions() as s:
            return {m.step_id: (m.suggestion, m.needs_teacher) for m in
                    s.query(MachineScore).filter_by(booklet_id=self.id, question_id="Q22")}

    def assert_disagreement_seen(self, page_no):
        assert "x = 9" in (self.stored(page_no) or []), self.stored(page_no)
        assert all(self.page(n).maths_lines is not None and not self.page(n).maths_incomplete for n in (1, 2, 3))
        assert self.q22()["S1"] == ("none", True)


@pytest.fixture
def booklet(client, H, settings, monkeypatch):
    return lambda pages: Booklet(client, H, settings, monkeypatch, pages)


def test_a_later_page_turned_while_an_earlier_one_is_read(booklet):
    pages = {1: [*Q21_PAGE, _line("x = 1", 0.20), _line("99. z", 0.50, 0.02)], 2: Q22_WHOLE}
    b = booklet({**pages, 2: _upside_down(Q22_WHOLE)})
    b.lines.update({ln["box"][1] + 0.01: ln["text"] for ln in pages[1]})
    b.on_read = lambda _: len(b.read) == 1 and b.turn(2)
    b.process()
    b.assert_disagreement_seen(2)


def test_a_page_turned_during_its_own_read_is_read_again(booklet):
    b = booklet({1: Q21_PAGE, 2: _upside_down(Q22_WHOLE)})
    b.on_read = lambda _: len(b.read) == 2 and b.turn(2)
    b.process()
    b.assert_disagreement_seen(2)


def test_an_earlier_page_turned_after_a_later_one_was_read(booklet):
    b = booklet({1: _upside_down(Q22), 2: CONTINUED})
    b.process()
    assert "x = 9" not in b.stored(2)                   # not yet known to belong to Q22
    b.turn(1)
    b.process()
    b.assert_disagreement_seen(2)


def test_a_page_turned_between_the_maths_stage_and_scoring(booklet, monkeypatch):
    b = booklet({1: _upside_down(Q22), 2: CONTINUED})
    real = processing._maths_pass

    def then_turn(*args, **kwargs):
        note = real(*args, **kwargs)
        if not b.turns:
            b.turn(1)
        return note

    monkeypatch.setattr(processing, "_maths_pass", then_turn)
    b.process()
    assert b.turns == [200]
    b.assert_disagreement_seen(2)


def _turn_twice_after_the_maths_stage(b, monkeypatch, page_no):
    """Turn a page there and back between the first maths pass and scoring: same image, reading cleared."""
    real, turned = processing._maths_pass, []

    def then_turn(*args, **kwargs):
        note = real(*args, **kwargs)
        if not turned:
            turned.append(page_no)
            b.turn(page_no)
            b.turn(page_no)
        return note

    monkeypatch.setattr(processing, "_maths_pass", then_turn)


def test_a_read_page_turned_twice_before_scoring_is_read_again(booklet, monkeypatch):
    b = booklet({1: Q22_WHOLE})
    _turn_twice_after_the_maths_stage(b, monkeypatch, 1)
    b.process()
    assert len(b.read) == 2
    b.assert_disagreement_seen(1)


def test_a_capped_page_turned_twice_before_scoring_still_goes_to_the_teacher(booklet, monkeypatch):
    b = booklet({1: Q22, 2: CONTINUED})
    b.on_read = lambda texts: "x = 2" not in texts and b.turn(2)
    _turn_twice_after_the_maths_stage(b, monkeypatch, 2)
    b.process()
    assert sum("x = 2" not in texts for texts in b.read) == processing.MATHS_MAX_READS
    assert (b.page(2).maths_lines, b.page(2).maths_incomplete) == (None, True)
    assert b.q22() and all(needs for _, needs in b.q22().values())


def test_a_page_that_keeps_being_turned_goes_to_the_teacher(booklet):
    b = booklet({1: Q22, 2: CONTINUED})                  # page 2 has answer lines whichever way up it lies
    b.on_read = lambda texts: "x = 2" not in texts and b.turn(2)
    b.process()
    assert len(b.read) == 1 + processing.MATHS_MAX_READS == 4
    page = b.page(2)
    assert (page.maths_lines, page.maths_incomplete, page.maths_attempts) == (None, True, 0)
    assert b.q22() and all(needs for _, needs in b.q22().values())
    with b.sessions() as s:                             # still pending for a later run
        assert processing._missing_pages(s, s.get(Document, b.pk), b.settings)


def test_a_page_turned_back_during_its_read_is_read_again(booklet):
    b = booklet({1: Q22})
    sha = b.page(1).view_sha

    def there_and_back(_):
        if len(b.read) == 1:
            b.turn(1)
            b.turn(1)

    b.on_read = there_and_back
    b.process()
    assert b.page(1).view_sha == sha and len(b.read) == 2
    assert "x = 2" in b.stored(1)


def test_a_reading_that_covers_its_lines_is_not_read_again(booklet):
    b = booklet({1: Q22, 2: CONTINUED})
    b.maths_pass()
    calls = len(b.read)
    assert calls == 2
    b.maths_pass()
    assert len(b.read) == calls


def test_a_failed_page_is_attempted_once_per_run(booklet):
    b = booklet({1: [_line("22) equations", 0.30, 0.02)]})

    def fail(_):
        raise RuntimeError("bad read")

    b.on_read = fail
    b.process()
    assert len(b.read) == 1 and b.page(1).maths_attempts == 1
    b.maths_pass()                                      # a later run tries again
    assert len(b.read) == 2 and b.page(1).maths_attempts == 2


@pytest.mark.parametrize("error", [RuntimeError, reading.ReadingBusy, "no model"])
def test_a_reread_that_fails_never_leaves_the_old_reading_complete(booklet, monkeypatch, error):
    b = booklet({1: _upside_down(Q22), 2: CONTINUED})
    b.process()
    assert b.stored(2) and not b.page(2).maths_incomplete
    b.turn(1)

    def fail(texts):
        if "x = 9" in texts:
            raise error("not read")

    def missing(_):
        raise reading.ReadingUnavailable("no weights")

    if error == "no model":
        monkeypatch.setattr(processing, "_maths_model", missing)
    else:
        b.on_read = fail
    b.process()
    assert b.page(2).maths_incomplete and "x = 9" not in (b.stored(2) or [])
    assert b.q22() and all(needs for _, needs in b.q22().values())


def test_a_page_rescanned_during_a_run_is_scored_by_the_follow_up_job(booklet, monkeypatch):
    header = _line("22) equations", 0.30, 0.02)
    old, new = [header, _line("x = 9", 0.45)], [header, _line("x = 2", 0.60), _line("done", 0.70)]
    b = booklet({1: old})
    b.lines.update({ln["box"][1] + ln["box"][3] / 2: ln["text"] for ln in new})

    class Text:                                          # the text reader's lines for the new scan
        name = "stub"

        def read(self, img):
            h, w = img.shape[:2]
            return [Reading(ln["text"], 0.95, (int(x * w), int(y * h), int((x + lw) * w), int((y + lh) * h)))
                    for ln in new for x, y, lw, lh in [ln["box"]]]

    def rescan(_):
        if len(b.read) == 1:
            monkeypatch.setattr(processing, "_model", lambda _: (Text(), ""))
            r = b.client.post(f"/api/booklets/{b.id}/pages/1/rescan", data={"reason": "blurred"},
                              files={"file": ("p.pdf", demo.booklet_pdf("BK0009", pages=1, seed=7))},
                              headers=b.H["scanner"])
            assert r.status_code == 200, r.text

    b.on_read = rescan
    queue = jobs.Jobs(b.sessions, b.settings)
    with b.sessions() as s:
        jobs.enqueue(s, s.get(Document, b.pk))
        s.commit()
    assert queue.run_one() is True
    assert b.read == [["22) equations", "x = 9"]] and b.q22()["S1"][0] != "award"
    assert queue.run_one() is True                       # the follow-up job the rescan queued
    assert "x = 2" in b.read[-1]
    assert b.q22()["S1"] == ("award", False)
    assert queue.run_one() is False


# A tall line of the next answer (#59): its box lies over a line of Q22 but belongs to Q21 by its centre.
def _tall(y, h):
    return {"text": "tall working", "confidence": 0.999, "box": [0.3, y, 0.3, h]}


def test_a_line_under_a_tall_box_of_the_next_answer_is_read(booklet):
    b = booklet({1: [*Q22, _line("x = 9", 0.50), _line("21. a", 0.60, 0.02)]})
    stored = [{"latex": ln["text"], "text": ln["text"], "confidence": 0.999, "min_conf": 0.95, "box": ln["box"],
               "model": "stub-maths"} for ln in [*Q22, _line("21. a", 0.60, 0.02), _tall(0.48, 0.30)]]
    with b.sessions() as s:                              # "x = 9" was never read
        s.query(DocumentPage).filter_by(document_id=b.pk, page_no=1).one().maths_lines = stored
        s.commit()
    b.maths_pass()
    _rescore(b.sessions, b.id)
    assert b.q22()["S1"] == ("none", True)
    assert "x = 9" in b.stored(1)


def test_a_line_always_merged_into_the_next_answer_goes_to_the_teacher(booklet):
    page2 = [*CONTINUED, _tall(0.14, 0.86)]              # one box with "x = 9", centred in Q21
    b = booklet({1: _upside_down(Q22), 2: page2})
    b.process()
    assert b.stored(2) == ["tall working"]
    b.turn(1)                                            # now the top of page 2 is known to continue Q22
    before = len(b.read)
    b.process()
    assert b.q22() and all(needs for _, needs in b.q22().values()), b.q22()
    assert sum("tall working" in texts for texts in b.read[before:]) == processing.MATHS_MAX_READS
    assert (b.page(2).maths_lines, b.page(2).maths_incomplete) == (None, True)


def test_a_line_where_two_answers_meet_is_not_read_again(booklet):
    b = booklet({1: [*Q22, _line("x = 9", 0.5825), _line("21. a", 0.60, 0.02)]})   # in both areas
    b.maths_pass()
    b.maths_pass()
    assert len(b.read) == 1 and not b.page(1).maths_incomplete
