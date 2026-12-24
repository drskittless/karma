"""Runtime settings, read from environment variables (see docs/DEVELOPMENT.md)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
import math
from pathlib import Path

from karma.paths import app_dir


def _unit_float(name: str, default: str) -> float:
    """Read a 0-1 probability gate from the environment; reject junk, NaN/inf and out-of-range values."""
    raw = os.environ.get(name, default)
    try:
        v = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number between 0 and 1, got {raw!r}") from None
    if not math.isfinite(v) or not 0.0 <= v <= 1.0:
        raise ValueError(f"{name} must be a number between 0 and 1, got {raw!r}")
    return v


def _switch(name: str) -> bool:
    raw = os.environ.get(name, "") or "off"
    if raw not in ("on", "off"):
        raise ValueError(f"{name} must be 'on' or 'off', got {raw!r}")
    return raw == "on"


@dataclass(frozen=True)
class Settings:
    # Private app data (database, uploaded scans) lives outside OneDrive and outside the repository.
    app_dir: Path = field(default_factory=app_dir)
    database_url: str = field(default_factory=lambda: os.environ.get("KARMA_DATABASE_URL", ""))
    render_dpi: int = field(default_factory=lambda: int(os.environ.get("KARMA_RENDER_DPI", "150")))   # viewer only
    session_hours: int = field(default_factory=lambda: int(os.environ.get("KARMA_SESSION_HOURS", "12")))
    max_upload_mb: int = field(default_factory=lambda: int(os.environ.get("KARMA_MAX_UPLOAD_MB", "80")))
    # Machine handwriting reading (raw readings for the examiner to confirm). "" disables it.
    hwr_model: str = field(default_factory=lambda: os.environ.get("KARMA_HWR_MODEL", "ppocr"))
    # Maths reader (LaTeX per answer line, maths-routed exams only; raw readings, never marks). "" disables it.
    maths_model: str = field(default_factory=lambda: os.environ.get("KARMA_MATHS_MODEL", "texteller"))
    # Maths reader gates for machine draft scores (T037, 40-page bake-off, 408 matched lines): a confident award needs
    # mean token probability >= max(exam review threshold, this) and every token >= maths_min_token. No pair reaches
    # the 0.97 target precision; these are the strictest tested (precision 0.85, Wilson lower bound 0.81, 70% of lines
    # pass), so only the surest lines go unreviewed. See KARMA_DATA/bakeoff/calibration.md.
    maths_min_conf: float = field(default_factory=lambda: _unit_float("KARMA_MATHS_MIN_CONF", "0.99"))
    maths_min_token: float = field(default_factory=lambda: _unit_float("KARMA_MATHS_MIN_TOKEN", "0.90"))
    # CPU threads per reading model (the spec targets 4-6 cores)
    hwr_threads: int = field(default_factory=lambda: int(os.environ.get("KARMA_HWR_THREADS",
                                                                        str(min(6, os.cpu_count() or 4)))))
    # document processing jobs: "process" (background; "thread" is an alias), "inline" (tests), "off"
    job_mode: str = field(default_factory=lambda: os.environ.get("KARMA_JOB_MODE", "process"))
    # Which service auto-marks an exam that switched it on: "fake" (refers everything) or "real" (local models;
    # accuracy is uncalibrated, so it is off by default).
    auto_marker: str = field(default_factory=lambda: os.environ.get("KARMA_AUTO_MARKER", "fake"))
    # Answer Sheet Tester: a trial page for teachers and admins that shows suggestions, never marks. Off by default.
    sheet_tester: bool = field(default_factory=lambda: _switch("KARMA_SHEET_TESTER"))
    trained_dir: str = field(default_factory=lambda: os.environ.get("KARMA_TRAINED_DIR", ""))   # a karma-data clone
    allowed_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        os.environ.get("KARMA_ALLOWED_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173").split(",")))

    def __post_init__(self) -> None:
        if self.auto_marker not in ("fake", "real"):
            raise ValueError(f"KARMA_AUTO_MARKER must be 'fake' or 'real', got {self.auto_marker!r}")

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.app_dir / 'karma.db').as_posix()}"

    @property
    def storage_dir(self) -> Path:
        return self.app_dir / "storage"
