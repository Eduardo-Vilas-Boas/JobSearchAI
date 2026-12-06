"""Finding each field's evidence quotes in the posting's text, and marking them
without letting anything in the posting become markup."""

from __future__ import annotations

import html
import re

from jobfit.ui.evidence import find_quotes, highlighted_html

TEXT = "Senior ML Engineer\nYou will work  two days\nfrom home. Python & <SQL> required."
COLORS = {"remote_policy": "red", "required_skills": "blue"}
LABELS = {"remote_policy": "Remote policy", "required_skills": "Required skills"}


def _quoted(found, text: str = TEXT) -> dict[str, list[str]]:
    quoted: dict[str, list[str]] = {}
    for start, end, name in found.spans:
        quoted.setdefault(name, []).append(text[start:end])
    return quoted


def test_quote_is_found_ignoring_case_and_spacing():
    found = find_quotes(TEXT, {"remote_policy": ["Two days from home"]})
    assert _quoted(found) == {"remote_policy": ["two days\nfrom home"]}
    assert found.missing == {}


def test_quotes_from_several_places_are_all_found():
    found = find_quotes(TEXT, {"required_skills": ["Python", "<SQL> required"]})
    assert _quoted(found) == {"required_skills": ["Python", "<SQL> required"]}


def test_one_fields_quotes_far_apart_in_the_text_are_all_found_and_marked():
    """A posting can state a field in several places: remote work in the
    role's description and again in the benefits at the end."""
    text = (
        "Data Scientist\n"
        "You will work from our Zurich office three days a week.\n"
        + "We build forecasting models for energy markets.\n" * 20
        + "Benefits: flexible hours, and remote work on Fridays."
    )
    quotes = ["three days a week", "remote work on Fridays"]
    found = find_quotes(text, {"remote_policy": quotes})
    assert _quoted(found, text) == {"remote_policy": quotes}
    first, second = sorted(start for start, _, _ in found.spans)
    assert second - first > 500  # really in two far-apart places
    shown = highlighted_html(text, found.spans, COLORS, LABELS)
    assert shown.count('<mark title="Remote policy"') == 2


def test_quote_with_words_left_out_is_found_in_parts():
    """'…' or '...' marks words the quote skipped."""
    found = find_quotes(TEXT, {"remote_policy": ["work … from home", "two days ... home"]})
    assert _quoted(found) == {"remote_policy": ["work", "from home", "two days", "home"]}


def test_quote_not_in_the_text_is_reported_missing():
    found = find_quotes(TEXT, {"remote_policy": ["fully remote", "two days"], "salary": []})
    assert _quoted(found) == {"remote_policy": ["two days"]}
    assert found.missing == {"remote_policy": ["fully remote"]}


def test_text_and_tooltips_are_escaped():
    found = find_quotes(TEXT, {"required_skills": ["<SQL>"]})
    shown = highlighted_html(TEXT, found.spans, COLORS, LABELS)
    assert "<SQL>" not in shown
    assert '<mark title="Required skills"' in shown
    assert "&lt;SQL&gt;</mark>" in shown


def test_overlapping_quotes_name_every_field():
    spans = [(0, 10, "remote_policy"), (5, 15, "required_skills")]
    shown = highlighted_html(TEXT, spans, COLORS, LABELS)
    assert 'title="Remote policy, Required skills"' in shown
    # Nothing lost or repeated around the marks.
    assert html.unescape(re.sub(r"<[^>]+>", "", shown)) == TEXT


def test_quote_running_from_one_bullet_into_the_next_is_found():
    text = "Requirements:\n• Python.\n• Kubernetes in production."
    found = find_quotes(text, {"required_skills": ["Python. Kubernetes in production"]})
    assert _quoted(found, text) == {"required_skills": ["Python.\n• Kubernetes in production"]}
