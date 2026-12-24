"""The real trained detectors from a karma-data clone (KARMA_TRAINED_DIR). Needs KARMA_RUN_MODELS=1."""
import os

import numpy as np
import pytest

from karma_ml.trained import TrainedModels

pytestmark = pytest.mark.skipif(os.environ.get("KARMA_RUN_MODELS") != "1" or not os.environ.get("KARMA_TRAINED_DIR"),
                                reason="needs KARMA_RUN_MODELS=1 and KARMA_TRAINED_DIR")


def test_both_detectors_pass_their_checks_load_and_run():
    m = TrainedModels(threads=4)
    page = np.full((1754, 1240, 3), 255, np.uint8)          # a blank A4 page at 150 DPI
    for kind in ("region", "evidence"):
        assert m.problem(kind) == ""
        det = m.load(kind)
        found = det.find(page, [(100, 100, 1100, 600)] if kind == "evidence" else None)
        assert all(0 <= f.score <= 1 for f in found)
        del det
