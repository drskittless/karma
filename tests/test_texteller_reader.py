"""Maths reader plumbing (T028, T030): model file checks, reader status, inference lock, TexTeller pre/post-processing
and token-cap handling, with no model loaded. (The bake-off parity check lives in research/tests.)"""
from __future__ import annotations

import hashlib
import threading
from types import SimpleNamespace as NS

import numpy as np
import pytest

from karma_ml.hwr import recognizers as r
from karma_web import reading
from karma_web.config import Settings


@pytest.fixture
def models(tmp_path, monkeypatch):
    """A models/ folder with one file and a MANIFEST.tsv row for it."""
    root = tmp_path / "models"
    (root / "Toy").mkdir(parents=True)
    data = b"weights"
    (root / "Toy" / "w.bin").write_bytes(data)
    (root / "MANIFEST.tsv").write_text(
        "path\tlicence\tsha256\tbytes\turl\n"
        f"Toy/w.bin\tapache-2.0\t{hashlib.sha256(data).hexdigest()}\t{len(data)}\thttps://example.invalid\n",
        encoding="utf-8")
    monkeypatch.setattr(r, "MODELS_ROOT", root)
    monkeypatch.setattr(r, "MANIFEST", root / "MANIFEST.tsv")
    monkeypatch.setattr(r, "_hash_ok", {})
    return root


def test_manifest_size_and_sha_checked(models):
    assert r.verify_model_files("Toy") == {"Toy/w.bin": hashlib.sha256(b"weights").hexdigest()}
    assert r.check_files("Toy") == ""
    (models / "Toy" / "w.bin").write_bytes(b"weightz")                 # same size, different bytes
    with pytest.raises(r.ModelFilesInvalid, match="sha256"):
        r.verify_model_files("Toy")
    (models / "Toy" / "w.bin").write_bytes(b"short")
    with pytest.raises(r.ModelFilesInvalid, match="size"):
        r.verify_model_files("Toy")
    assert "size" in r.check_files("Toy")
    (models / "Toy" / "w.bin").unlink()
    with pytest.raises(r.ModelFilesInvalid, match="missing"):
        r.verify_model_files("Toy")


def test_manifest_rows_required_for_texteller(models):
    with pytest.raises(r.ModelFilesInvalid, match="no MANIFEST"):
        r.verify_model_files("Other")
    assert r.verify_model_files("Other", required=False) == {}
    assert "missing" in r.check_files("Other")


@pytest.fixture
def fresh(monkeypatch):
    for name in ("_models", "_errors", "_busy"):
        monkeypatch.setattr(reading, name, {})


def test_missing_model_files_degrade_to_unavailable(models, fresh):
    with pytest.raises(reading.ReadingUnavailable, match="TexTeller"):
        reading.maths_model(Settings(maths_model="texteller"))
    st = reading.reader_status(Settings(hwr_model="ppocr", maths_model="texteller"))
    assert st["maths"]["state"] == "unavailable" and "MANIFEST" in st["maths"]["reason"]
    assert st["text"]["state"] == "unavailable" and "missing" in st["text"]["reason"]   # no load attempted, no crash


def test_maths_reader_off_and_ready(fresh, monkeypatch):
    with pytest.raises(reading.ReadingUnavailable, match="switched off"):
        reading.maths_model(Settings(maths_model=""))
    assert reading.reader_status(Settings(hwr_model="", maths_model=""))["maths"] == {"model": None, "state": "off"}

    class Stub:
        name = "stub-maths@0"
        files = ()

        def __init__(self, threads):
            self.threads = threads

    monkeypatch.setitem(r.RECOGNISERS, "stub", Stub)
    assert reading.reader_status(Settings(maths_model="stub"))["maths"]["state"] == "not loaded"
    m = reading.maths_model(Settings(maths_model="stub"))
    assert m.threads == Settings().hwr_threads                          # threads come from settings, not a constant
    assert reading.reader_status(Settings(maths_model="stub"))["maths"] == {"model": "stub-maths@0", "state": "ready"}


def test_inference_lock_times_out(fresh):
    held, release = threading.Event(), threading.Event()

    def worker():
        with reading.inference("m"):
            held.set()
            release.wait(5)

    t = threading.Thread(target=worker)
    t.start()
    held.wait(5)
    with pytest.raises(reading.ReadingBusy):
        with reading.inference("m", timeout=0.05):
            pass
    release.set()
    t.join()
    with reading.inference("m", timeout=0.05):                         # free again
        pass
    assert issubclass(reading.ReadingBusy, reading.ReadingUnavailable)  # API maps both to 503


def test_texteller_postprocessing():
    assert r._tt_one_line(r"\[x= \mathbf{v}+1\]") == r"\[x= v +1\]"
    assert r._tt_one_line(r"\[\begin{array}{c}a\\b\end{array}\]") == r"\[ \begin{array} {c}a\\ b \end{array} \]"
    assert r._clean_up_tokenization("a , b .") == "a, b."


def test_texteller_preprocessing_shape():
    pytest.importorskip("torchvision")
    img = np.full((60, 300, 3), 255, np.uint8)
    assert r._tt_transform(img) is None                                 # blank crop: nothing to read
    img[20:40, 50:250] = 0
    x = r._tt_transform(img)
    assert tuple(x.shape) == (1, r.FIXED_IMG_SIZE, r.FIXED_IMG_SIZE)


def test_token_cap_gives_zero_confidence():
    torch = pytest.importorskip("torch")

    def reader(seq):
        m = object.__new__(r.TexTellerLines)
        logits = torch.tensor([[0.0, 0.0, 4.0, 0.0]])
        m.gen = NS(eos_token_id=2)
        m.tok = NS(decode=lambda ids, skip_special_tokens: "x=4")
        m.model = NS(generate=lambda **kw: NS(sequences=torch.tensor([seq]), scores=[logits, logits]))
        return m

    img = np.full((60, 300, 3), 255, np.uint8)
    img[20:40, 50:250] = 0
    text, conf, low = reader([0, 7, 2])._read_crop(img)
    assert text == "x=4" and 0.5 < low <= conf < 1
    assert reader([0, 7, 7])._read_crop(img) == ("x=4", 0.0, 0.0)      # no </s> before the cap: not trusted
    [blank] = reader([0, 7, 2]).read_lines(np.full((60, 300, 3), 255, np.uint8), [(0, 0, 300, 60)])
    assert blank.text == "" and blank.confidence == 0.0
