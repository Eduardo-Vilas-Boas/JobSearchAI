"""What is extracted from a posting.

The field descriptions are part of the prompt and are also the annotation
guide shown on the annotation page, so the model and the annotator follow the
same definitions.

Anthropic's structured outputs reject numeric limits ("minimum") and more than
16 optional-or-null fields per schema. So value checks here are validators,
which stay out of the JSON schema.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

EmploymentType = Literal["full_time", "part_time", "freelance", "fixed_term", "internship"]
LanguageLevel = Literal["required", "plus"]
RemotePolicy = Literal["onsite", "hybrid", "remote", "not_stated"]
SalaryPeriod = Literal["hour", "day", "month", "year"]


class _Strict(BaseModel):
    """Rejects names it doesn't know, so a misspelt field can't be dropped."""

    model_config = ConfigDict(extra="forbid")


class Language(_Strict):
    language: str = Field(description="The spoken language's English name, e.g. 'German'.")
    level: LanguageLevel = Field(description="'plus' if it is an advantage but not required.")


class Location(_Strict):
    city: str | None = None
    country: str | None = Field(default=None, description="The country's English name.")


class Salary(_Strict):
    min: float | None = None
    max: float | None = None
    currency: str = Field(description="Three-letter code, e.g. 'CHF'.")
    period: SalaryPeriod

    @model_validator(mode="after")
    def _min_not_above_max(self) -> Salary:
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("the minimum salary is above the maximum")
        return self


# How hard and soft skills are ordered, the same for the model and the annotator.
_IMPORTANCE = (
    "Most important first: required ones before those that are only an advantage; among "
    "those, the ones the posting stresses most (named in the title or summary, repeated, more "
    "years asked) first, the rest in the posting's order."
)


class JobExtraction(_Strict):
    employment_type: list[EmploymentType] = Field(
        default=[],
        description=(
            "Every type the posting states. An '80-100%' job is both full_time and part_time."
        ),
    )
    hard_skills: list[str] = Field(
        default=[],
        description=(
            "Technologies, tools, methods and domain knowledge the posting asks for, one per "
            "entry. Use the skill's common full name: 'Kubernetes', not 'k8s'. Not degrees, "
            f"years of experience, spoken languages or soft skills. {_IMPORTANCE}"
        ),
    )
    soft_skills: list[str] = Field(
        default=[],
        description=(
            "Personal and interpersonal qualities the posting asks for, one per entry, each as a "
            "short common name: 'Communication', 'Teamwork', 'Ownership'. Not spoken languages. "
            f"{_IMPORTANCE}"
        ),
    )
    languages: list[Language] = Field(
        default=[], description="Spoken languages the posting asks for."
    )
    remote_policy: RemotePolicy = Field(
        default="not_stated",
        description="'hybrid' if part of the work is in the office and part remote.",
    )
    locations: list[Location] = Field(default=[], description="Where the job is based.")
    salary: Salary | None = Field(
        default=None,
        description=(
            "Null if no figure is stated. A single figure goes in both min and max; 'from' or "
            "'up to' only in min or max."
        ),
    )


# The fields that are annotated and scored.
FIELDS = tuple(JobExtraction.model_fields)
