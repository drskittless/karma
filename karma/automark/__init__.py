"""Automatic marking engines. Pure: no web, ML or research imports."""

from .choice import CHOICE_THRESHOLD, ChoiceMarker
from .confidence import DEFAULT_THRESHOLD, MIN_TOKEN_WEIGHT, line_confidence, question_confidence
from .maths import MODEL, MODEL_VERSION, MathsMarker
from .prompt import (PROMPT_VERSION, PromptError, PromptTooLong, addressed_to_marker, build_prompt, decision_schema,
                     label_map, prompt_fits, sanitise)
from .prose import EnglishMarker, ProseMarker, TheoryMarker
from .protocols import AnswerReader, LineReading, LLMClient, ReaderUnavailable
from .spans import SpanMatch, keyword_overlap, normalise, verify_quote

__all__ = ["AnswerReader", "CHOICE_THRESHOLD", "ChoiceMarker",
           "DEFAULT_THRESHOLD", "EnglishMarker", "LLMClient", "LineReading", "MIN_TOKEN_WEIGHT", "MODEL", "MODEL_VERSION",
           "MathsMarker", "PROMPT_VERSION", "PromptError", "PromptTooLong", "ProseMarker", "ReaderUnavailable", "SpanMatch", "TheoryMarker", "addressed_to_marker", "build_prompt",
           "decision_schema", "keyword_overlap", "label_map", "line_confidence", "normalise", "prompt_fits", "question_confidence",
           "sanitise", "verify_quote"]
