"""The extraction schema: what an LLM answer, or an annotation, may contain."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from jobfit.extract.schema import JobExtraction


def test_everything_can_be_left_not_stated():
    """A blank annotation, and the answer for a posting that says nothing."""
    blank = JobExtraction()
    assert blank.leadership == []  # an individual contributor
    assert blank.min_years_experience is None
    assert blank.employment_type == []
    assert blank.required_skills == []
    assert blank.nice_to_have_skills == []
    assert blank.languages == []
    assert blank.remote_policy == "not_stated"
    assert blank.locations == []
    assert blank.salary is None
    assert blank.evidence.remote_policy == []  # no quote


def _salary(**changes) -> dict:
    return {"salary": {"min": 60000, "max": 80000, "currency": "EUR", "period": "year"} | changes}


@pytest.mark.parametrize(
    "fields",
    [
        *({"leadership": [value]} for value in ("technical_lead", "team_manager")),
        {"leadership": ["technical_lead", "team_manager"]},  # a manager can be both
        {"min_years_experience": 0},
        {"min_years_experience": 5},
        *({"employment_type": [value]} for value in ("full_time", "part_time", "freelance")),
        *({"employment_type": [value]} for value in ("fixed_term", "internship")),
        {"employment_type": ["full_time", "part_time"]},  # an "80-100%" job
        *({"languages": [{"language": "German", "level": v}]} for v in ("required", "plus")),
        *({"remote_policy": v} for v in ("onsite", "hybrid", "remote", "not_stated")),
        {"locations": [{"city": "Berlin", "country": "Germany"}]},
        {"locations": [{"city": None, "country": "Germany"}]},
        {"locations": [{"city": "Zurich", "country": None}]},
        *(_salary(period=v) for v in ("hour", "day", "month", "year")),
        _salary(currency="CHF"),
        _salary(max=None),
        _salary(min=None),
        _salary(min=80000),  # a single figure
    ],
)
def test_accepts_every_allowed_value(fields: dict):
    JobExtraction.model_validate(fields)


@pytest.mark.parametrize(
    "fields",
    [
        {"unknown_field": "x"},  # a misspelt name must not pass unnoticed
        {"locations": [{"town": "Berlin"}]},  # nor one inside a field
        {"leadership": ["lead"]},  # only the two
        {"leadership": ["individual_contributor"]},  # that is the empty list
        {"min_years_experience": -1},
        {"employment_type": ["sometimes"]},
        {"remote_policy": "sometimes"},
        {"languages": [{"language": "German", "level": "maybe"}]},
        _salary(period="decade"),
        _salary(min=90000),
    ],
)
def test_rejects_impossible_values(fields: dict):
    with pytest.raises(ValidationError):
        JobExtraction.model_validate(fields)


def test_a_field_can_quote_several_places_in_the_text():
    extraction = JobExtraction.model_validate(
        {"evidence": {"required_skills": ["Python is a must", "you will deploy on Kubernetes"]}}
    )
    assert extraction.evidence.required_skills == [
        "Python is a must",
        "you will deploy on Kubernetes",
    ]


def test_null_evidence_means_no_quote():
    """Some models answer null for a field they leave empty."""
    assert JobExtraction.model_validate({"evidence": {"salary": None}}).evidence.salary == []
