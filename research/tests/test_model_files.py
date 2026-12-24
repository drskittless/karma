"""The forbidden-file check lets in only the three trained models, and only with a matching checksum."""
import hashlib

import pytest

from scripts import check_forbidden_files as check

FOLDER = "research/karma_train/models"


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(check, "ROOT", tmp_path)

    def go(name, data=b"weights", manifest=None):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if manifest is not None:
            (tmp_path / FOLDER).mkdir(parents=True, exist_ok=True)
            (tmp_path / FOLDER / "MANIFEST.tsv").write_text(manifest, encoding="utf-8")
        monkeypatch.setattr(check, "candidate_files", lambda: [path])
        return check.main(), capsys.readouterr().out
    return go


def line(name, data=b"weights"):
    return f"sha256\tfile\n{hashlib.sha256(data).hexdigest()}\t{name}\n"


@pytest.mark.parametrize("name", ["region_detector.pt", "evidence_detector.pt", "criterion_matcher.joblib"])
def test_a_listed_model_passes_even_above_two_mib(run, name):
    big = b"x" * (3 * 1024 * 1024)
    assert run(f"{FOLDER}/{name}", big, line(name, big))[0] == 0


@pytest.mark.parametrize("manifest", [None, "sha256\tfile\n", line("region_detector.pt", b"other"),
                                      line("evidence_detector.pt")])
def test_a_model_without_its_own_checksum_fails(run, manifest):
    code, out = run(f"{FOLDER}/region_detector.pt", manifest=manifest)
    assert code == 1 and "MANIFEST.tsv" in out


def test_a_model_too_big_for_github_fails(run, monkeypatch):
    monkeypatch.setattr(check, "MAX_MODEL_BYTES", 3)
    code, out = run(f"{FOLDER}/region_detector.pt", manifest=line("region_detector.pt"))
    assert code == 1 and "95 MiB" in out


@pytest.mark.parametrize("name", [f"{FOLDER}/last.pt", f"{FOLDER}/scan.png", f"{FOLDER}/old/region_detector.pt",
                                  "research/region_detector.pt", "karma_ml/model.onnx", f"{FOLDER}/student.pdf"])
def test_everything_else_stays_blocked(run, name):
    assert run(name, manifest=line(name.rsplit("/", 1)[-1]))[0] == 1
