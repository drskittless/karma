"""Verify local model manifests without requiring or downloading model files in CI."""
from __future__ import annotations

import os
import sys


def main() -> int:
    if not os.environ.get("KARMA_DATA_DIR") and not os.environ.get("KARMA_DATA") and not os.environ.get("KARMA_MODELS_DIR"):
        print("Model check skipped: set KARMA_DATA_DIR (or KARMA_MODELS_DIR) to verify private models.")
        return 0
    from karma_ml.hwr import recognizers

    failures = []
    for name, reader in sorted(recognizers.RECOGNISERS.items()):
        files = getattr(reader, "files", ())
        prefixes = sorted({path.split("/", 1)[0] for path in files})
        for prefix in prefixes:
            try:
                recognizers.verify_model_files(prefix)
            except Exception as exc:
                failures.append(f"{name}/{prefix}: {type(exc).__name__}: {exc}")
    if failures:
        print("Model check failed:")
        print("\n".join(f"- {item}" for item in failures))
        return 1
    print("Model manifests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
