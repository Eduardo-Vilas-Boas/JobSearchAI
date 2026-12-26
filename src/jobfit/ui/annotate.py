"""Annotating one posting, at /annotate?id=<posting id>: the text on the left,
the form for the expected extraction on the right. Saved to the Langfuse
dataset (see jobfit.extract.dataset).

The form starts from the posting's annotation if it has one, otherwise from
the current model and prompt's extraction of its current text (other
versions are ignored), for the annotator to correct. A field the annotator
changed shows its start value above it ("Previous:"). No model is called
here."""

from __future__ import annotations

import html
import os
import random
import uuid

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from langfuse import Langfuse, get_client
from langfuse.api import NotFoundError
from pydantic import ValidationError
from sqlalchemy import select

from jobfit.config import REPO_ROOT
from jobfit.db.models import Company, Posting
from jobfit.db.session import get_session
from jobfit.extract.dataset import DATASET_NAME, assign_splits, save_annotation
from jobfit.extract.run import current_extraction
from jobfit.extract.schema import (
    EmploymentType,
    JobExtraction,
    LanguageLevel,
    RemotePolicy,
    SalaryPeriod,
)
from jobfit.ui.data import current_extractor

load_dotenv(REPO_ROOT / ".env")
if not (os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")):
    st.error("Annotations are saved to Langfuse: set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY.")
    st.stop()


@st.cache_resource
def _langfuse() -> Langfuse:
    return get_client()


@st.cache_data(ttl=60)
def _annotations() -> dict[str, dict]:
    """The annotated postings' dataset items (split, expected extraction), by
    posting id."""
    try:
        items = _langfuse().get_dataset(DATASET_NAME).items
    except NotFoundError:
        return {}  # nothing annotated yet
    return {
        item.id: {"split": item.metadata["split"], "expected": item.expected_output}
        for item in items
    }


def _postings() -> dict[str, str]:
    """The company of each posting that gets extracted, by posting id."""
    with get_session() as session:
        rows = session.execute(
            select(Posting.id, Company.name)
            .join(Company)
            .where(~Posting.is_quarantined, Posting.is_duplicate_of.is_(None))
        ).all()
    return {str(posting_id): company for posting_id, company in rows}


def _open_next() -> None:
    waiting = [posting_id for posting_id in companies if posting_id not in annotated]
    if waiting:
        st.query_params["id"] = random.choice(waiting)  # noqa: S311 (picks a posting, not a secret)
    else:
        st.toast("Every posting is annotated.")


def _help(field: str) -> str | None:
    return JobExtraction.model_fields[field].description


def _table(rows: list[dict], *columns: str) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=list(columns), dtype=object)


def _index(options: tuple[str, ...], value: str | None) -> int | None:
    return options.index(value) if value is not None else None


def _rows(table: pd.DataFrame) -> list[dict]:
    """The rows with something in them, with empty cells as None."""
    rows = table.astype(object).where(table.notna(), None).to_dict("records")
    return [row for row in rows if any(row.values())]


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


companies = _postings()
annotated = _annotations()
splits = [item["split"] for item in annotated.values()]
st.caption(
    "Annotated: "
    + " · ".join(f"{name} {splits.count(name)}" for name in ("train", "validation", "test"))
)
st.button("Next posting without annotation", on_click=_open_next)

posting_id = st.query_params.get("id", "")
if posting_id not in companies:
    st.write("Pick a posting with the button above, or from its job page.")
    st.stop()
if posting_id in annotated:
    st.info("Already annotated. Saving replaces that annotation.")

with get_session() as session:
    posting = session.get(Posting, uuid.UUID(posting_id))
    assert posting is not None  # checked against the stored postings above
    title, text = posting.title, posting.normalized_text
    if posting_id in annotated:
        found = annotated[posting_id]["expected"]
    else:
        extractor = current_extractor()
        stored = current_extraction(
            posting.id,
            posting.normalized_text,
            model=extractor.model,
            prompt_version=extractor.prompt_version,
        )
        found = stored.data if stored else None

# Kept for the session, so the form doesn't change under the annotator if an
# extraction is stored meanwhile. A JobExtraction, for its defaults.
start = st.session_state.setdefault(
    f"start-{posting_id}", JobExtraction.model_validate(found or {})
)
if found is None:
    st.caption("Not extracted yet: the form starts blank.")
start_salary = start.salary

st.title(title)
text_column, form_column = st.columns(2)
with text_column:
    # Escaped, so nothing in a posting is rendered as markup.
    st.html(f'<div style="white-space: pre-wrap; line-height: 1.6">{html.escape(text)}</div>')


def key(name: str) -> str:
    """The posting id in every key gives each posting its own form."""
    return f"{name}-{posting_id}"


def _field(label: str, help: str | None = None):
    """The field's label, and below it a slot for its previous value, filled
    by `_changed` once the widget's current value is known."""
    st.markdown(f"**{label}**", help=help)
    return st.container()


def _changed(slot, previous: object, current: object, shown: str) -> None:
    """Shows the start value above the widget if the annotator changed it.
    Nothing to show on a blank form: there was no previous value."""
    if found is not None and current != previous:
        with slot:
            # Escaped: the start values come from the posting's text.
            st.html(f'<div style="opacity: 0.6">Previous: {html.escape(shown)}</div>')
            st.markdown("Current:")


def _list(values: list) -> str:
    return ", ".join(str(value) for value in values) or "(empty)"


def _value(value: object) -> str:
    return "(empty)" if value is None or value == "" else str(value)


# Not an st.form: a form only reruns on Save, so it couldn't show which fields
# were changed.
with form_column:
    slot = _field("Employment type", _help("employment_type"))
    employment = st.multiselect(
        "Employment type",
        EmploymentType.__args__,
        default=start.employment_type,
        label_visibility="collapsed",
        key=key("employment"),
    )
    _changed(slot, sorted(start.employment_type), sorted(employment), _list(start.employment_type))

    slot = _field("Hard skills, most important first, one per line", _help("hard_skills"))
    hard = st.text_area(
        "Hard skills",
        "\n".join(start.hard_skills),
        label_visibility="collapsed",
        key=key("hard"),
    )
    _changed(slot, start.hard_skills, _lines(hard), _list(start.hard_skills))

    slot = _field("Soft skills, most important first, one per line", _help("soft_skills"))
    soft = st.text_area(
        "Soft skills",
        "\n".join(start.soft_skills),
        label_visibility="collapsed",
        key=key("soft"),
    )
    _changed(slot, start.soft_skills, _lines(soft), _list(start.soft_skills))

    start_languages = [item.model_dump() for item in start.languages]
    slot = _field("Languages", _help("languages"))
    languages = st.data_editor(
        _table(start_languages, "language", "level"),
        column_config={
            "language": st.column_config.TextColumn(required=True),
            "level": st.column_config.SelectboxColumn(
                options=LanguageLevel.__args__, required=True
            ),
        },
        num_rows="dynamic",
        hide_index=True,
        key=key("languages"),
    )
    _changed(
        slot,
        start_languages,
        _rows(languages),
        _list([f"{item.language} ({item.level})" for item in start.languages]),
    )

    # Blank when there is nothing to start from: "not_stated" must be chosen.
    start_remote = start.remote_policy if found else None
    slot = _field("Remote policy", _help("remote_policy"))
    remote = st.selectbox(
        "Remote policy",
        RemotePolicy.__args__,
        index=_index(RemotePolicy.__args__, start_remote),
        label_visibility="collapsed",
        key=key("remote"),
    )
    _changed(slot, start_remote, remote, _value(start_remote))

    start_locations = [item.model_dump() for item in start.locations]
    slot = _field("Locations", _help("locations"))
    locations = st.data_editor(
        _table(start_locations, "city", "country"),
        column_config={
            "city": st.column_config.TextColumn(),
            "country": st.column_config.TextColumn(),
        },
        num_rows="dynamic",
        hide_index=True,
        key=key("locations"),
    )
    _changed(
        slot,
        start_locations,
        _rows(locations),
        _list([", ".join(filter(None, (item.city, item.country))) for item in start.locations]),
    )

    st.markdown("**Salary**", help=_help("salary"))
    start_min = start_salary and start_salary.min
    slot = _field("From")
    salary_min = st.number_input(
        "From",
        min_value=0.0,
        value=start_min,
        label_visibility="collapsed",
        key=key("salary_min"),
    )
    _changed(slot, start_min, salary_min, _value(start_min))
    start_max = start_salary and start_salary.max
    slot = _field("To")
    salary_max = st.number_input(
        "To",
        min_value=0.0,
        value=start_max,
        label_visibility="collapsed",
        key=key("salary_max"),
    )
    _changed(slot, start_max, salary_max, _value(start_max))
    start_currency = start_salary.currency if start_salary else ""
    slot = _field("Currency")
    currency = st.text_input(
        "Currency", start_currency, label_visibility="collapsed", key=key("currency")
    )
    _changed(slot, start_currency, currency.strip().upper(), _value(start_currency))
    start_period = start_salary and start_salary.period
    slot = _field("Per")
    period = st.selectbox(
        "Per",
        SalaryPeriod.__args__,
        index=_index(SalaryPeriod.__args__, start_period),
        label_visibility="collapsed",
        key=key("period"),
    )
    _changed(slot, start_period, period, _value(start_period))

    submitted = st.button("Save", type="primary", key=key("save"))

if submitted:
    if remote is None:
        st.error("Choose a remote policy (there is a 'not_stated').")
        st.stop()
    salary = None
    if salary_min is not None or salary_max is not None:
        salary = {
            "min": salary_min,
            "max": salary_max,
            "currency": currency.strip().upper(),
            "period": period,
        }
        if not salary["currency"]:
            st.error("The salary needs a currency.")
            st.stop()
    try:
        extraction = JobExtraction.model_validate(
            {
                "employment_type": employment,
                "hard_skills": _lines(hard),
                "soft_skills": _lines(soft),
                "languages": _rows(languages),
                "remote_policy": remote,
                "locations": _rows(locations),
                "salary": salary,
            }
        )
    except ValidationError as error:
        st.error("\n".join(f"{e['loc']}: {e['msg']}" for e in error.errors()))
        st.stop()
    try:
        save_annotation(
            _langfuse(),
            posting_id=posting_id,
            posting=text,
            extraction=extraction,
            split=assign_splits(companies)[posting_id],
        )
    except Exception as error:  # the form keeps the corrections, to save again
        st.error(
            f"Not saved: couldn't reach Langfuse ({type(error).__name__}: {error}). "
            "Your corrections are still in the form; save again when it's back."
        )
        st.stop()
    _annotations.clear()
    st.session_state.pop(f"start-{posting_id}")  # it now starts from the annotation
    st.success("Saved.")
