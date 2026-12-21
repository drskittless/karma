import os

import pytest

from karma import paths

VARS = ("KARMA_DATA_DIR", "KARMA_DATA", "KARMA_APP_DIR", "KARMA_MODELS_DIR", "KARMA_LLAMA_CPP_DIR",
        "OneDrive", "OneDriveConsumer", "OneDriveCommercial")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for v in VARS:
        monkeypatch.delenv(v, raising=False)


def test_resolution_order(monkeypatch, tmp_path):
    monkeypatch.setenv("KARMA_APP_DIR", str(tmp_path / "x" / "app"))
    assert paths.data_dir() == (tmp_path / "x").resolve()
    monkeypatch.setenv("KARMA_DATA", str(tmp_path / "old"))
    assert paths.data_dir() == (tmp_path / "old").resolve()
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path / "new"))
    assert paths.data_dir() == (tmp_path / "new").resolve()
    assert paths.app_dir() == (tmp_path / "x" / "app").resolve()      # explicit app dir wins


def test_default_and_derived(monkeypatch, tmp_path):
    monkeypatch.setenv("OneDrive", str(tmp_path / "od"))                # set, but the repo is not inside it
    d = paths.data_dir()
    assert d.name == "KARMA_DATA" and d.is_absolute() and d.parent == paths._REPO_ROOT.parent
    assert paths.app_dir() == d / "app" and paths.models_dir() == d / "models"
    assert paths.llama_cpp_dir() == d / "tools" / "llama.cpp"


def test_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("KARMA_APP_DIR", str(tmp_path / "a"))
    monkeypatch.setenv("KARMA_MODELS_DIR", str(tmp_path / "m"))
    assert paths.app_dir() == (tmp_path / "a").resolve() and paths.models_dir() == (tmp_path / "m").resolve()
    monkeypatch.setenv("KARMA_LLAMA_CPP_DIR", str(tmp_path / "llama"))
    assert paths.llama_cpp_dir() == (tmp_path / "llama").resolve()


def test_relative_becomes_absolute(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("KARMA_DATA_DIR", "rel")
    assert paths.data_dir() == (tmp_path / "rel").resolve() and paths.data_dir().is_absolute()


@pytest.mark.parametrize("var", ["OneDrive", "OneDriveConsumer", "OneDriveCommercial"])
def test_onedrive_refused(monkeypatch, tmp_path, var):
    od = tmp_path / "od"
    monkeypatch.setenv(var, str(od))
    monkeypatch.setenv("KARMA_DATA_DIR", str(od / "data"))
    with pytest.raises(RuntimeError, match="KARMA_DATA_DIR"):
        paths.data_dir()
    monkeypatch.setenv("KARMA_DATA_DIR", str(od))
    with pytest.raises(RuntimeError):
        paths.app_dir()
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path / "ok"))
    monkeypatch.setenv("KARMA_MODELS_DIR", str(od / "m"))
    with pytest.raises(RuntimeError):
        paths.models_dir()
    monkeypatch.setenv("KARMA_LLAMA_CPP_DIR", str(od / "tools" / "llama.cpp"))
    with pytest.raises(RuntimeError):
        paths.llama_cpp_dir()
    monkeypatch.setenv("KARMA_MODELS_DIR", str(tmp_path / "ok" / "m"))
    monkeypatch.setenv("KARMA_LLAMA_CPP_DIR", str(tmp_path / "ok" / "tools" / "llama.cpp"))
    assert paths.models_dir().name == "m"
    assert paths.llama_cpp_dir().name == "llama.cpp"
    assert paths.data_dir() == (tmp_path / "ok").resolve()


def test_onedrive_check_ignores_sibling_prefix(monkeypatch, tmp_path):
    monkeypatch.setenv("OneDrive", str(tmp_path / "od"))
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path / "od2"))
    assert paths.data_dir() == (tmp_path / "od2").resolve()
