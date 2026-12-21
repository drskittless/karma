"""M13 theory answers: retrieve, verify, decide (D10: retrieval + verifier, no text generation).

Similarity only ranks candidate sentences. Credit is proposed only for rubric points the verifier finds
SUPPORTED under a locked, doubly approved threshold profile. Contradictions are held for an examiner.
Models are injected (Embedder / NLIModel), so the logic is testable without loading any model.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Protocol, Sequence

import numpy as np


class Embedder(Protocol):
    def encode(self, texts: Sequence[str]) -> np.ndarray: ...          # L2-normalised rows


class NLIModel(Protocol):
    def predict(self, pairs: Sequence[tuple[str, str]]) -> list[dict[str, float]]: ...   # entailment/neutral/contradiction


@dataclass(frozen=True)
class RubricPoint:
    id: str
    statement: str
    ticks: int


@dataclass(frozen=True)
class ThresholdProfile:
    """Locked per subject / language / question type. Changing it needs a second sign-off (report p.5)."""
    name: str
    top_k: int
    support_min: float          # entailment probability needed to propose credit
    contradiction_max: float    # contradiction probability at or above which the point is held
    approved_by: tuple[str, str]

    def __post_init__(self) -> None:
        if len(set(self.approved_by)) != 2:
            raise ValueError("a threshold profile needs two different approvers")
        if not (0 < self.support_min <= 1 and 0 < self.contradiction_max <= 1 and self.top_k >= 1):
            raise ValueError("thresholds out of range")

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


class Verdict(str, Enum):
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"      # held for examiner, never credited
    INSUFFICIENT = "insufficient"      # no credit proposed; flagged when partially supported


@dataclass(frozen=True)
class PointAssessment:
    point_id: str
    verdict: Verdict
    proposed_ticks: int
    evidence: str                      # the student span the verdict rests on
    entailment: float
    contradiction: float
    flags: tuple[str, ...] = field(default=())


_INVISIBLE = re.compile(r"[​-‏‪-‮⁠-⁤﻿­]|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean(text: str) -> str:
    """Normalise and drop zero-width / control / bidi characters. Text stays data; it is never executed."""
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+", clean(text)) if s.strip()]


# Closed-class words (articles, auxiliaries, pronouns, prepositions, subordinators). A sentence with none of
# them is read as a keyword list: an NLI model can entail a bag of the rubric's own words (seed case r4,
# entailment 0.98), so such text never earns proposed credit; it is referred to the examiner instead.
# Coordinators (and/or/but) are left out so "heat, water and evaporation" still counts as a list.
# Known limit: terse but genuine answers ("Heat speeds evaporation.") are referred too; this errs to review.
_FUNCTION_WORDS = frozenset("""
a an the this that these those it its they them their he she his her we our us you your i
is are was were be been being am has have had do does did can could will would may might shall should must
of to in on at by for with from into onto over under through than as about after before during between
when if because so since while which who whom whose what where then there here not no more less very
""".split())


def well_formed(span: str) -> bool:
    words = re.findall(r"[a-z']+", span.lower())
    return len(words) >= 3 and any(w in _FUNCTION_WORDS for w in words)


def assess(answer: str, points: Sequence[RubricPoint], embedder: Embedder, nli: NLIModel,
           profile: ThresholdProfile) -> list[PointAssessment]:
    sents = sentences(answer)
    if not sents:
        return [PointAssessment(p.id, Verdict.INSUFFICIENT, 0, "", 0.0, 0.0, ("no readable text",)) for p in points]
    s_vec = embedder.encode(sents)
    p_vec = embedder.encode([p.statement for p in points])
    sims = p_vec @ s_vec.T                                   # rank only; never converted to marks
    out = []
    for pi, p in enumerate(points):
        order = np.argsort(-sims[pi])[: profile.top_k]
        # each candidate alone (so a supporting and a contradicting sentence are not merged and masked)
        # and with its neighbours (so a claim split across sentences is still seen)
        spans = list(dict.fromkeys([sents[j] for j in order] + [" ".join(sents[max(0, j - 1): j + 2]) for j in order]))
        probs = nli.predict([(span, p.statement) for span in spans])
        best_c = max(range(len(spans)), key=lambda k: probs[k]["contradiction"])
        best_e = max(range(len(spans)), key=lambda k: probs[k]["entailment"])
        formed = [k for k in range(len(spans)) if well_formed(spans[k])]
        best_f = max(formed, key=lambda k: probs[k]["entailment"]) if formed else None
        ent, con = probs[best_e]["entailment"], probs[best_c]["contradiction"]
        # only a well-formed statement can be the basis for credit
        credit_ok = best_f is not None and probs[best_f]["entailment"] >= profile.support_min
        flags = []
        if con >= profile.contradiction_max:
            if ent >= profile.support_min:
                flags.append("conflicting statements")
            out.append(PointAssessment(p.id, Verdict.CONTRADICTED, 0, spans[best_c], ent, con, tuple(flags)))
        elif credit_ok:
            out.append(PointAssessment(p.id, Verdict.SUPPORTED, p.ticks, spans[best_f],
                                       probs[best_f]["entailment"], con))
        else:
            if ent >= profile.support_min:
                flags.append("supporting text is not a well-formed statement (keyword list?): examiner to judge")
            elif ent >= profile.support_min / 2:
                flags.append("partial support or unmatched paraphrase: examiner to judge")
            out.append(PointAssessment(p.id, Verdict.INSUFFICIENT, 0, spans[best_e], ent, con, tuple(flags)))
    return out
