"""What is extracted from a posting.

The field descriptions are part of the prompt and are also the annotation
guide shown on the annotation page, so the model and the annotator follow the
same definitions.

Anthropic's structured outputs reject numeric limits ("minimum") and more than
16 optional-or-null fields per schema. So value checks here are validators,
which stay out of the JSON schema, and the evidence quotes are lists, where
an empty list means no quote.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Leadership = Literal["technical_lead", "team_manager"]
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


class Evidence(_Strict):
    """For each field, the words copied exactly from the posting that support
    it: one entry per place in the text, since a posting can state a field in
    several places. Empty if the posting doesn't state the field."""

    leadership: list[str] = []
    min_years_experience: list[str] = []
    employment_type: list[str] = []
    required_skills: list[str] = []
    nice_to_have_skills: list[str] = []
    languages: list[str] = []
    remote_policy: list[str] = []
    locations: list[str] = []
    salary: list[str] = []

    @field_validator("*", mode="before")
    @classmethod
    def _null_means_no_quote(cls, value: object) -> object:
        return [] if value is None else value


class JobExtraction(_Strict):
    leadership: list[Leadership] = Field(
        default=[],
        description=(
            "Empty for an individual contributor. 'team_manager' if the role asks the person to "
            "lead or manage people, including people-leadership skills or experience required of "
            "the candidate. 'technical_lead' if the posting says the person leads a project or a "
            "team's technical work; seniority in the title ('Staff', 'Principal') isn't enough. "
            "Both can apply. Mentoring, and mentions of the company's own managers, don't count."
        ),
    )
    min_years_experience: int | None = Field(
        default=None,
        description="The lowest number of years of experience required. Null if not stated.",
    )
    employment_type: list[EmploymentType] = Field(
        default=[],
        description=(
            "Every type the posting states. An '80-100%' job is both full_time and part_time."
        ),
    )
    required_skills: list[str] = Field(
        default=[],
        description=(
            "Technologies, methods and domain knowledge the posting requires, one per entry. Use "
            "the skill's common full name: 'Kubernetes', not 'k8s'. Not degrees, soft skills, "
            "years of experience or spoken languages."
        ),
    )
    nice_to_have_skills: list[str] = Field(
        default=[],
        description="The same kinds of skills, when they are only an advantage.",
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
    evidence: Evidence = Field(default_factory=Evidence)

    @field_validator("min_years_experience")
    @classmethod
    def _years_not_negative(cls, value: int | None) -> int | None:
        if value is not None and value < 0:
            raise ValueError("years of experience can't be negative")
        return value


# The nine fields that are annotated and scored: all but the evidence.
FIELDS = tuple(Evidence.model_fields)
