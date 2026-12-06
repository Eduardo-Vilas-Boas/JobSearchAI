"""The extracted fields of a posting as a readable list, each with its colour,
which is also the colour of its evidence highlighted in the text.

Values come from a model that read untrusted text, or from an annotator: all
of them are escaped.
"""

from __future__ import annotations

import html

from jobfit.extract.schema import FIELDS, JobExtraction, Salary

LABELS = {
    "leadership": "Leadership",
    "min_years_experience": "Minimum experience",
    "employment_type": "Employment",
    "required_skills": "Required skills",
    "nice_to_have_skills": "Nice-to-have skills",
    "languages": "Languages",
    "remote_policy": "Remote policy",
    "locations": "Locations",
    "salary": "Salary",
}
# See-through, so the text stays readable in light and dark themes alike.
COLORS = dict(
    zip(
        FIELDS,
        [
            "rgba(239, 68, 68, 0.30)",  # red
            "rgba(249, 115, 22, 0.30)",  # orange
            "rgba(234, 179, 8, 0.35)",  # yellow
            "rgba(34, 197, 94, 0.30)",  # green
            "rgba(20, 184, 166, 0.30)",  # teal
            "rgba(59, 130, 246, 0.30)",  # blue
            "rgba(139, 92, 246, 0.30)",  # violet
            "rgba(236, 72, 153, 0.30)",  # pink
            "rgba(120, 113, 108, 0.35)",  # stone
        ],
        strict=True,
    )
)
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
    years = extraction.min_years_experience
    return {
        "leadership": ", ".join(_words(v) for v in extraction.leadership)
        or "Individual contributor",
        "min_years_experience": NOT_STATED if years is None else f"{years}+ years",
        "employment_type": ", ".join(_words(v) for v in extraction.employment_type) or NOT_STATED,
        "required_skills": extraction.required_skills,
        "nice_to_have_skills": extraction.nice_to_have_skills,
        "languages": [f"{item.language} ({item.level})" for item in extraction.languages],
        "remote_policy": _words(extraction.remote_policy),
        "locations": [
            ", ".join(part for part in (item.city, item.country) if part)
            for item in extraction.locations
        ],
        "salary": _salary(extraction.salary),
    }


def details_html(extraction: JobExtraction, missing: dict[str, list[str]]) -> str:
    """One row per field: its colour, name and value, and any evidence quote
    that couldn't be found in the text."""
    rows = []
    for name, value in field_values(extraction).items():
        if isinstance(value, list):
            shown = (
                "".join(
                    '<span style="display: inline-block; margin: 0 4px 4px 0; padding: 1px 8px; '
                    f'border-radius: 10px; background: {COLORS[name]}">{html.escape(item)}</span>'
                    for item in value
                )
                or f'<span style="opacity: 0.6">{NOT_STATED}</span>'
            )
        else:
            style = ' style="opacity: 0.6"' if value == NOT_STATED else ""
            shown = f"<span{style}>{html.escape(value)}</span>"
        lost = "".join(
            '<div style="opacity: 0.6; font-size: 0.85em; font-style: italic">'
            f"quote not found in text: “{html.escape(quote)}”</div>"
            for quote in missing.get(name, [])
        )
        rows.append(
            f'<div style="border-left: 6px solid {COLORS[name]}; padding: 4px 0 4px 10px; '
            'margin-bottom: 8px">'
            f'<div style="font-size: 0.8em; opacity: 0.7">{LABELS[name]}</div>'
            f"<div>{shown}</div>{lost}</div>"
        )
    return "".join(rows)
