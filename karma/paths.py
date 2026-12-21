"""Where KARMA keeps data outside the repository. Stdlib only.

Layout: <data_dir>/app (database, storage), <data_dir>/models (weights + MANIFEST.tsv),
<data_dir>/tools/llama.cpp (local llama.cpp binaries unless KARMA_LLAMA_CPP_DIR overrides it).
Paths resolve at call time (karma_web.config.Settings and scripts read the environment when they run). The exception is
karma_ml/hwr/recognizers.py, which resolves its model paths once at import (tests monkeypatch module names there).
Every path is absolute. A path under OneDrive is refused so student data never syncs to the cloud (K6).
"""
from __future__ import annotations

import os
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_ONEDRIVE_VARS = ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")


def _abs(value: str | Path) -> Path:
    return Path(value).expanduser().resolve()


def _checked(p: Path) -> Path:
    """Refuse a path that is a OneDrive folder or inside one."""
    here = os.path.normcase(str(p))
    for var in _ONEDRIVE_VARS:
        root = os.environ.get(var)
        if not root:
            continue
        r = Path(os.path.normcase(str(_abs(root))))
        if Path(here) == r or Path(here).is_relative_to(r):
            raise RuntimeError(f"{p} is inside OneDrive ({var}); student data must not sync to the cloud. "
                               "Set KARMA_DATA_DIR to a local folder outside OneDrive.")
    return p


def data_dir() -> Path:
    """KARMA_DATA_DIR, else the deprecated KARMA_DATA, else the parent of KARMA_APP_DIR, else <repo>/../KARMA_DATA."""
    for var in ("KARMA_DATA_DIR", "KARMA_DATA"):
        if os.environ.get(var):
            return _checked(_abs(os.environ[var]))
    if os.environ.get("KARMA_APP_DIR"):                    # compatibility: app data used to be <KARMA_DATA>/app
        return _checked(_abs(os.environ["KARMA_APP_DIR"]).parent)
    return _checked(_abs(_REPO_ROOT.parent / "KARMA_DATA"))


def app_dir() -> Path:
    """KARMA_APP_DIR, else <data_dir>/app."""
    return _checked(_abs(os.environ["KARMA_APP_DIR"])) if os.environ.get("KARMA_APP_DIR") else data_dir() / "app"


def models_dir() -> Path:
    """KARMA_MODELS_DIR, else <data_dir>/models."""
    return _checked(_abs(os.environ["KARMA_MODELS_DIR"])) if os.environ.get("KARMA_MODELS_DIR") else data_dir() / "models"


def llama_cpp_dir() -> Path:
    """KARMA_LLAMA_CPP_DIR, else <data_dir>/tools/llama.cpp."""
    return (_checked(_abs(os.environ["KARMA_LLAMA_CPP_DIR"])) if os.environ.get("KARMA_LLAMA_CPP_DIR")
            else data_dir() / "tools" / "llama.cpp")
