"""The extracted fields of a posting as a readable list.

Values come from a model that read untrusted text, or from an annotator: all
of them are escaped.
"""

from __future__ import annotations

import html

from jobfit.extract.schema import JobExtraction, Salary

LABELS = {
    "employment_type": "Employment",
    "hard_skills": "Hard skills, most important first",
    "soft_skills": "Soft skills, most important first",
    "languages": "Languages",
    "remote_policy": "Remote policy",
    "locations": "Locations",
    "salary": "Salary",
}
# See-through, so it suits light and dark themes alike.
TAG_COLOR = "rgba(128, 128, 128, 0.20)"
NOT_STATED = "not stated"


def _words(value: str) -> str:
    """'full_time' -> 'Full time'."""
    return value.replace("_", " ").capitalize()


def _salary(salary: Salary | None) -> str:
    if salary is None:
        return NOT_STATED
    low, high = salary.min, salary.max
    if low is not None and high is not None:
        amount = f"{low:,.0f}" if low == high else f"{low:,.0f}–{high:,.0f}"
    elif low is not None:
        amount = f"from {low:,.0f}"
    else:
        amount = f"up to {high:,.0f}"
    return f"{salary.currency} {amount} per {salary.period}"


def field_values(extraction: JobExtraction) -> dict[str, str | list[str]]:
    """Each field as display text, or a list of items shown as tags."""
    return {
        "employment_type": ", ".join(_words(v) for v in extraction.employment_type) or NOT_STATED,
        "hard_skills": extraction.hard_skills,
        "soft_skills": extraction.soft_skills,
        "languages": [f"{item.language} ({item.level})" for item in extraction.languages],
        "remote_policy": _words(extraction.remote_policy),
        "locations": [
            ", ".join(part for part in (item.city, item.country) if part)
            for item in extraction.locations
        ],
        "salary": _salary(extraction.salary),
    }


def details_html(extraction: JobExtraction) -> str:
    """One row per field: its name and value."""
    rows = []
    for name, value in field_values(extraction).items():
        if isinstance(value, list):
            shown = (
                "".join(
                    '<span style="display: inline-block; margin: 0 4px 4px 0; padding: 1px 8px; '
                    f'border-radius: 10px; background: {TAG_COLOR}">{html.escape(item)}</span>'
                    for item in value
                )
                or f'<span style="opacity: 0.6">{NOT_STATED}</span>'
            )
        else:
            style = ' style="opacity: 0.6"' if value == NOT_STATED else ""
            shown = f"<span{style}>{html.escape(value)}</span>"
        rows.append(
            '<div style="margin-bottom: 8px">'
            f'<div style="font-size: 0.8em; opacity: 0.7">{LABELS[name]}</div>'
            f"<div>{shown}</div></div>"
        )
    return "".join(rows)
