"""Scoring one extraction against the expected one.

Expected scores are worked out by hand. The feedback text is what the prompt
optimizer (GEPA) learns from.
"""

from __future__ import annotations

import dspy
import pytest

from jobfit.extract.metric import extraction_metric
from jobfit.extract.schema import JobExtraction


def _job(**fields) -> JobExtraction:
    return JobExtraction.model_validate(fields)


def _score(expected: JobExtraction, predicted: JobExtraction) -> dspy.Prediction:
    """Calls the metric the way DSPy's evaluation and optimizers do."""
    return extraction_metric(
        dspy.Example(extraction=expected), dspy.Prediction(extraction=predicted)
    )


EXPECTED = {
    "employment_type": ["full_time", "part_time"],
    "hard_skills": ["Python", "PyTorch"],
    "soft_skills": ["Communication"],
    "languages": [{"language": "German", "level": "plus"}],
    "remote_policy": "hybrid",
}


def test_identical_extraction_scores_full_marks_everywhere():
    score = _score(_job(**EXPECTED), _job(**EXPECTED))
    assert set(score.objective_scores.values()) == {1.0}
    assert score.score == 1.0


def test_wrong_value_costs_only_its_own_field():
    score = _score(_job(**EXPECTED), _job(**EXPECTED | {"remote_policy": "onsite"}))
    assert score.objective_scores["remote_policy"] == 0.0
    assert {name for name, value in score.objective_scores.items() if value < 1.0} == {
        "remote_policy"
    }
    assert 0.0 < score.score < 1.0


def test_total_is_the_plain_average_over_the_seven_fields():
    predicted = _job(**EXPECTED | {"remote_policy": "onsite", "hard_skills": ["Python", "SQL"]})
    score = _score(_job(**EXPECTED), predicted)
    # remote_policy 0, hard_skills 0.5, the other five 1
    assert score.score == pytest.approx(5.5 / 7)


def test_inventing_a_value_for_something_not_stated_is_wrong():
    score = _score(_job(), _job(remote_policy="remote", soft_skills=["Teamwork"]))
    assert score.objective_scores["remote_policy"] == 0.0
    assert score.objective_scores["soft_skills"] == 0.0


def test_employment_types_match_in_any_order():
    predicted = _job(**EXPECTED | {"employment_type": ["part_time", "full_time"]})
    assert _score(_job(**EXPECTED), predicted).objective_scores["employment_type"] == 1.0


def test_missing_one_of_two_employment_types_is_partly_right():
    predicted = _job(**EXPECTED | {"employment_type": ["full_time"]})
    score = _score(_job(**EXPECTED), predicted)
    # precision 1, recall 1/2
    assert score.objective_scores["employment_type"] == pytest.approx(2 / 3)


@pytest.mark.parametrize(
    ("expected", "predicted", "expected_score"),
    [
        (["Python", "PyTorch"], ["PyTorch", "Python"], 1.0),  # order doesn't matter
        (["Python", "PyTorch"], ["python", " pytorch "], 1.0),
        (["Kubernetes"], ["k8s"], 0.0),  # the model must write the standard name
        (["Python", "PyTorch"], ["Python", "SQL"], 0.5),  # precision 1/2, recall 1/2
        (["Python", "PyTorch"], ["Python"], 2 / 3),  # precision 1, recall 1/2
        (["Python"], ["Python", "python"], 1.0),  # repeating a skill gains nothing
        ([], [], 1.0),
        (["Python"], [], 0.0),
        ([], ["Python"], 0.0),
    ],
)
def test_skills_score_is_f1_over_normalized_skills(expected, predicted, expected_score):
    score = _score(_job(hard_skills=expected), _job(hard_skills=predicted))
    assert score.objective_scores["hard_skills"] == pytest.approx(expected_score)


def test_hard_and_soft_skills_are_not_interchangeable():
    score = _score(_job(hard_skills=["Teamwork"]), _job(soft_skills=["Teamwork"]))
    assert score.objective_scores["hard_skills"] == 0.0
    assert score.objective_scores["soft_skills"] == 0.0


def test_language_required_instead_of_a_plus_is_wrong():
    required = [{"language": "German", "level": "required"}]
    score = _score(_job(**EXPECTED), _job(**EXPECTED | {"languages": required}))
    assert score.objective_scores["languages"] == 0.0


def test_feedback_names_the_wrong_field_with_both_values():
    feedback = _score(_job(**EXPECTED), _job(**EXPECTED | {"remote_policy": "onsite"})).feedback
    assert "remote_policy" in feedback
    assert "onsite" in feedback
    assert "hybrid" in feedback
    assert "hard_skills" not in feedback  # they were right
