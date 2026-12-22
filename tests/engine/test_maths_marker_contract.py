import os
import subprocess
import sys
from pathlib import Path


def test_real_marker_passes_the_marking_contract():
    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "KARMA_CONTRACT_SERVICE_FACTORY": "karma.automark.maths:MathsMarker"}
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/contracts"], cwd=root, env=env,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
