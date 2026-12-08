"""Scores one extraction against the expected one, field by field.

Used by dspy.Evaluate and, with its feedback text, by the GEPA optimizer.
"""

from __future__ import annotations

from collections.abc import Hashable
from typing import Any

import dspy
from dspy.teleprompt.gepa.gepa_utils import ScoreWithFeedback
from pydantic import BaseModel

from jobfit.extract.schema import FIELDS, JobExtraction


def extraction_metric(  # noqa: PLR0913, PLR0917 (GEPA's metric protocol)
    gold: dspy.Example,  # gold/pred: the names in GEPA's metric protocol
    pred: dspy.Prediction,
    trace=None,  # this and the rest: passed by DSPy's optimizers, unused
    pred_name=None,
    pred_trace=None,
    program_trace=None,
) -> ScoreWithFeedback:
    """score: the plain average over the fields.
    objective_scores: each field's score (GEPA reads it under this name).
    feedback: the fields that were wrong, for the optimizer."""
    expected: JobExtraction = gold.extraction
    predicted: JobExtraction = pred.extraction
    scores = {}
    feedback = []
    for field in FIELDS:
        wanted, got = getattr(expected, field), getattr(predicted, field)
        scores[field] = _field_score(wanted, got)
        if scores[field] < 1.0:
            feedback.append(f"{field}: expected {_show(wanted)}, got {_show(got)}")
    return ScoreWithFeedback(
        score=sum(scores.values()) / len(scores),
        objective_scores=scores,
        feedback="\n".join(feedback) or "Every field is right.",
    )


def _field_score(expected: Any, predicted: Any) -> float:
    if isinstance(expected, list):
        return _f1({_comparable(i) for i in expected}, {_comparable(i) for i in predicted})
    return float(_comparable(expected) == _comparable(predicted))


def _f1(expected: set[Hashable], predicted: set[Hashable]) -> float:
    if not expected and not predicted:
        return 1.0  # rightly left empty
    return 2 * len(expected & predicted) / (len(expected) + len(predicted))


def _comparable(value: Any) -> Hashable:
    """Text ignoring case and spacing; a model by its fields' values."""
    if isinstance(value, str):
        return " ".join(value.casefold().split())
    if isinstance(value, BaseModel):
        return tuple(_comparable(item) for _, item in value)
    return value


def _show(value: Any) -> str:
    if isinstance(value, list):
        return f"[{', '.join(_show(item) for item in value)}]"
    return value.model_dump_json() if isinstance(value, BaseModel) else repr(value)
