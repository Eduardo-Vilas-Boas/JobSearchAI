"""Annotating one posting, at /annotate?id=<posting id>: the text on the left,
the form for the expected extraction on the right. Saved to the Langfuse
dataset (see jobfit.extract.dataset).

The form starts from the posting's annotation if it has one, otherwise from
the current model and prompt's extraction of its current text (other
versions are ignored), for the annotator to correct. That includes the
evidence quotes, one per line, which are saved with the annotation for the
job page to highlight. No model is called here."""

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
from jobfit.extract.schema import (
    FIELDS,
    EmploymentType,
    JobExtraction,
    LanguageLevel,
    Leadership,
    RemotePolicy,
    SalaryPeriod,
)
from jobfit.ui.data import current_extractor, stored_extraction
from jobfit.ui.details import LABELS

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
        st.query_params["id"] = random.choice(waiting)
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
    title, text = posting.title, posting.normalized_text
    if posting_id in annotated:
        found = annotated[posting_id]["expected"]
    else:
        extractor = current_extractor()
        stored = stored_extraction(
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

# The posting id in every key gives each posting its own form.
with form_column, st.form(f"annotation-{posting_id}"):

    def key(name: str) -> str:
        return f"{name}-{posting_id}"

    leadership = st.multiselect(
        "Leadership (empty for an individual contributor)",
        Leadership.__args__,
        default=start.leadership,
        help=_help("leadership"),
        key=key("leadership"),
    )
    years = st.number_input(
        "Minimum years of experience",
        min_value=0,
        value=start.min_years_experience,
        step=1,
        help=_help("min_years_experience"),
        key=key("years"),
    )
    employment = st.multiselect(
        "Employment type",
        EmploymentType.__args__,
        default=start.employment_type,
        help=_help("employment_type"),
        key=key("employment"),
    )
    required = st.text_area(
        "Required skills, one per line",
        "\n".join(start.required_skills),
        help=_help("required_skills"),
        key=key("required"),
    )
    nice = st.text_area(
        "Nice-to-have skills, one per line",
        "\n".join(start.nice_to_have_skills),
        help=_help("nice_to_have_skills"),
        key=key("nice"),
    )
    st.caption("Languages", help=_help("languages"))
    languages = st.data_editor(
        _table([item.model_dump() for item in start.languages], "language", "level"),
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
    remote = st.selectbox(
        "Remote policy",
        RemotePolicy.__args__,
        # Blank when there is nothing to start from: "not_stated" must be chosen.
        index=_index(RemotePolicy.__args__, start.remote_policy if found else None),
        help=_help("remote_policy"),
        key=key("remote"),
    )
    st.caption("Locations", help=_help("locations"))
    locations = st.data_editor(
        _table([item.model_dump() for item in start.locations], "city", "country"),
        column_config={
            "city": st.column_config.TextColumn(),
            "country": st.column_config.TextColumn(),
        },
        num_rows="dynamic",
        hide_index=True,
        key=key("locations"),
    )
    st.caption("Salary", help=_help("salary"))
    salary_min = st.number_input(
        "From", min_value=0.0, value=start_salary and start_salary.min, key=key("salary_min")
    )
    salary_max = st.number_input(
        "To", min_value=0.0, value=start_salary and start_salary.max, key=key("salary_max")
    )
    currency = st.text_input(
        "Currency", start_salary.currency if start_salary else "", key=key("currency")
    )
    period = st.selectbox(
        "Per",
        SalaryPeriod.__args__,
        index=_index(SalaryPeriod.__args__, start_salary and start_salary.period),
        key=key("period"),
    )
    with st.expander("Evidence: the words in the text behind each field"):
        st.caption(
            "Copied exactly from the text, so the job page can highlight them. Several "
            "quotes for one field go on separate lines. Empty if the text doesn't say."
        )
        evidence = {
            name: st.text_area(
                f"Evidence for {LABELS[name].lower()}",
                "\n".join(getattr(start.evidence, name)),
                key=key(f"evidence-{name}"),
            )
            for name in FIELDS
        }
    submitted = st.form_submit_button("Save", type="primary")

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
                "leadership": leadership,
                "min_years_experience": years,
                "employment_type": employment,
                "required_skills": _lines(required),
                "nice_to_have_skills": _lines(nice),
                "languages": _rows(languages),
                "remote_policy": remote,
                "locations": _rows(locations),
                "salary": salary,
                "evidence": {name: _lines(quotes) for name, quotes in evidence.items()},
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
