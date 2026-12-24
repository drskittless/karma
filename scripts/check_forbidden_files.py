"""Block data, secrets, personal machine paths and oversized files from the public repo."""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = {".git", "node_modules", "dist", "__pycache__", ".pytest_cache", ".venv", ".worktrees"}
FORBIDDEN_SUFFIXES = {".pdf", ".db", ".sqlite", ".sqlite3", ".onnx", ".gguf", ".safetensors", ".pth", ".pt", ".parquet",
                      ".bin", ".ckpt", ".h5", ".zip", ".7z", ".tar", ".gz", ".xlsx", ".xls"}
# The only model files allowed in git (decision K27), each with its SHA-256 in MANIFEST.tsv beside it.
MODEL_DIR = "research/karma_train/models"
ALLOWED_MODELS = {f"{MODEL_DIR}/{name}" for name in
                  ("region_detector.pt", "evidence_detector.pt", "criterion_matcher.joblib")}
MAX_MODEL_BYTES = 95 * 1024 * 1024     # GitHub refuses files over 100 MiB
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif"}
SECRET_PATTERNS = [
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b"),
    re.compile(r"(?i)authorization\s*:\s*bearer\s+(?!\$\{)[A-Za-z0-9._~-]{16,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
]
PERSONAL_PATH = re.compile(r"(?i)(?:[A-Z]:[\\/]" + r"Users[\\/][^\\/\s]+[\\/]|/(?:home|Users)/[^/\s]+/)")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def candidate_files() -> list[Path]:
    """Tracked and to-be-committed files; falls back to the working tree outside git."""
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT, capture_output=True, check=True,
        ).stdout.decode("utf-8")
        return [ROOT / name for name in out.split("\0") if name]
    except (OSError, subprocess.CalledProcessError):
        return list(ROOT.rglob("*"))


def model_errors(path: Path, rel: str) -> list[str]:
    errors = []
    if path.stat().st_size > MAX_MODEL_BYTES:
        errors.append(f"model exceeds 95 MiB: {rel}")
    manifest = ROOT / MODEL_DIR / "MANIFEST.tsv"
    listed = manifest.read_text(encoding="utf-8").splitlines() if manifest.is_file() else []
    if f"{hashlib.sha256(path.read_bytes()).hexdigest()}\t{path.name}" not in listed:
        errors.append(f"model has no matching SHA-256 line in {MODEL_DIR}/MANIFEST.tsv: {rel}")
    return errors


def main() -> int:
    errors: list[str] = []
    for path in candidate_files():
        if not path.is_file() or any(part in SKIP_PARTS or part.endswith(".egg-info") for part in path.relative_to(ROOT).parts):
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel in ALLOWED_MODELS:
            errors.extend(model_errors(path, rel))
            continue
        suffix = path.suffix.lower()
        if suffix in FORBIDDEN_SUFFIXES:
            errors.append(f"forbidden file type: {rel}")
        if suffix in IMAGE_SUFFIXES and not rel.startswith("tests/fixtures/"):
            errors.append(f"image outside synthetic fixtures: {rel}")
        if path.stat().st_size > 2 * 1024 * 1024:
            errors.append(f"file exceeds 2 MiB: {rel}")
        if path.name == ".env" or path.name.startswith(".env."):
            errors.append(f"environment file is forbidden: {rel}")
        if path.suffix.lower() not in {".py", ".md", ".json", ".toml", ".yml", ".yaml", ".txt", ".sh", ".ps1", ".ts", ".tsx", ".js", ".css", ".html", ".editorconfig", ".gitignore"}:
            continue
        if path.resolve() == Path(__file__).resolve():
            continue  # the checker necessarily contains the patterns it scans for
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if PERSONAL_PATH.search(text):
            errors.append(f"personal absolute path found: {rel}")
        if EMAIL.search(text):
            errors.append(f"email address found: {rel}")
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(f"secret-like value found: {rel}")
                break
    if errors:
        print("Forbidden-file check failed:")
        print("\n".join(f"- {item}" for item in errors))
        return 1
    print("Forbidden-file check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
