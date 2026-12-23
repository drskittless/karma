"""Criterion-to-evidence alignment and the mark decision. numpy only, so it is testable without any model.

There is no automatic zero. A criterion is either AWARD (a box was found, it was read, and the matcher is confident)
or TEACHER_REVIEW with no mark (marks None): no box, an empty reading, an unclear match or a missing score.
"""
import numpy as np

AWARD, TEACHER_REVIEW = "AWARD", "TEACHER_REVIEW"


def align(P, none_logp=np.log(0.05)):
    """P[i, j] = P(criterion i matched by box j), boxes in reading order. Box indices along the criteria are
    non-decreasing (criteria of one question may share a box); a criterion may also get no box (-1).
    Answers written in a different order from the scheme therefore end up with no box or a poor match, which
    decide() sends to a teacher; they are never scored 0."""
    n, m = P.shape
    L = np.log(np.clip(P, 1e-6, 1))
    prev = np.full(m + 1, -np.inf); prev[0] = 0.0        # state k: last used box = k-1 (k=0: none yet)
    back = []
    for i in range(n):
        pm, pa = np.empty(m + 1), np.empty(m + 1, int)  # prefix max of prev over states <= k
        best, arg = -np.inf, 0
        for k in range(m + 1):
            if prev[k] > best:
                best, arg = prev[k], k
            pm[k], pa[k] = best, arg
        cur = prev + none_logp; src = np.arange(m + 1); took = np.zeros(m + 1, bool)
        tk = pm[1:] + L[i]                               # take box j: from any state <= j+1
        better = tk > cur[1:]
        cur[1:][better] = tk[better]; src[1:][better] = pa[1:][better]; took[1:][better] = True
        back.append((src, took)); prev = cur
    k = int(np.argmax(prev)); out = []
    for i in range(n - 1, -1, -1):
        src, took = back[i]
        out.append(k - 1 if took[k] else -1); k = int(src[k])
    return out[::-1]


def decide(p, box, reading, thr_award, maximum):
    """Return (status, proposed_marks, p_used). p is None when there is no box or no score.
    Only AWARD carries a mark (the criterion's maximum); everything else is TEACHER_REVIEW with None."""
    if box is None or box < 0 or p is None or not np.isfinite(p) or not (reading or "").strip():
        return TEACHER_REVIEW, None, (0.0 if p is None or not np.isfinite(p) else float(p))
    if p >= thr_award:
        return AWARD, maximum, float(p)
    return TEACHER_REVIEW, None, float(p)
