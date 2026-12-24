"""Hide examiner ink before any model sees a page.

Real scripts carry pink/red examiner ticks and circled marks over the answers. A model that sees them can learn
"evidence is where the ticks are" (leakage that will not exist on unmarked scripts), so every page is masked in
training AND prediction. Pink/red, saturated pixels are painted white (slightly dilated). This also removes the
notebooks' printed pink margin lines, which carry no answer content. Students' blue/black/violet ink is untouched.
Limit: examiner marks made in dark (black/grey) ink cannot be told apart from student ink by colour and remain.
"""
import cv2
import numpy as np

HUE_LO, HUE_HI = 12, 155        # OpenCV hue 0..179: red/pink is < HUE_LO or > HUE_HI
SAT_MIN, VAL_MIN = 60, 60


def examiner_mask(rgb):
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    m = (((h < HUE_LO) | (h > HUE_HI)) & (s > SAT_MIN) & (v > VAL_MIN)).astype(np.uint8)
    return cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=2).astype(bool)


def mask_examiner_ink(rgb):
    """rgb: HxWx3 uint8 (RGB). Returns a copy with examiner ink painted white, and the masked fraction."""
    m = examiner_mask(rgb)
    out = rgb.copy(); out[m] = 255
    return out, float(m.mean())
