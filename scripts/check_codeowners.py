"""Check the basic syntax and owner handles in the repository CODEOWNERS file."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / ".github" / "CODEOWNERS"
INTEGRATOR = "@drskittless"
HANDLE = re.compile(r"^@[A-Za-z0-9][A-Za-z0-9-]{0,38}$")


def main() -> int:
    errors = []
    if not FILE.is_file():
        print("Missing .github/CODEOWNERS")
        return 1
    for number, line in enumerate(FILE.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split()
        pattern, owners = parts[0], parts[1:]
        if not pattern.startswith("/") and pattern != "*":
            errors.append(f"line {number}: path pattern must start with / or be *")
        if ".." in pattern or not owners:
            errors.append(f"line {number}: invalid path or missing owner")
        if owners and INTEGRATOR not in owners:
            errors.append(f"line {number}: {pattern} must include {INTEGRATOR}; a PR author must never be the sole code owner")
        for owner in owners:
            if not HANDLE.fullmatch(owner):
                errors.append(f"line {number}: invalid owner handle {owner!r}")
    if errors:
        print("CODEOWNERS check failed:")
        print("\n".join(f"- {error}" for error in errors))
        return 1
    print("CODEOWNERS check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
