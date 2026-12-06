"""One posting in full, at /job?id=<posting id>: its details, status
(editable), lifecycle dates, guard verdict, other stored copies, the
extracted fields, and the stored text (after PII redaction and the guard)
with each field's evidence highlighted.

The extracted fields are the posting's annotation if it has one. Otherwise
they are the current model and prompt's extraction, made here and now if the
posting is due (jobfit.extract.run.is_due, the rule the worker in
jobfit.extract.auto also follows). Extractions by other versions aren't
shown."""

from __future__ import annotations

import os
import uuid

import streamlit as st

from jobfit.db.models import JobStatus
from jobfit.db.session import get_session
from jobfit.db.store import set_status
from jobfit.extract.dataset import load_annotations
from jobfit.extract.run import is_due
from jobfit.extract.schema import JobExtraction
from jobfit.ui.data import (
    SCANNER_NAMES,
    current_extractor,
    date_or,
    job_page_link,
    load_job,
    load_postings,
    status_label,
    stored_extraction,
)
from jobfit.ui.details import COLORS, LABELS, details_html
from jobfit.ui.evidence import Found, find_quotes, highlighted_html


def _posting_id() -> uuid.UUID | None:
    try:
        return uuid.UUID(st.query_params.get("id", ""))
    except ValueError:
        return None


posting_id = _posting_id()
job = load_job(posting_id) if posting_id else None
if job is None:
    st.title("Posting not found")
    st.write("This link doesn't point to a stored posting.")
    st.page_link("postings.py", label="All postings", icon=":material/arrow_back:")
    st.stop()

st.title(job.title)
st.markdown(
    f"{f'**{job.company}**' if job.company else 'company unknown'} · "
    f"{job.location or 'location unknown'} · "
    f"[original posting on {job.source}]({job.url})"
)
if job.duplicate_of:
    st.info(
        "This is a duplicate copy; status is tracked on the "
        f"[original posting]({job_page_link(str(job.duplicate_of), job.title)})."
    )

status_column, dates_column, guard_column = st.columns([1, 2, 2])
with status_column:
    status = st.selectbox(
        "Status",
        list(JobStatus),
        index=list(JobStatus).index(JobStatus(job.status)),
        format_func=status_label,
        disabled=job.duplicate_of is not None,
    )
    st.caption(f"Changed {date_or(job.status_changed_at, 'never')}")
    if status != job.status:
        with get_session() as session:
            set_status(session, job.id, status)
        load_postings.clear()  # the table's cached copy
        st.rerun()

with dates_column:
    st.markdown(
        f"**Posted:** {date_or(job.posted_at, 'unknown')}  \n"
        f"**First seen:** {date_or(job.first_seen, 'unknown')}  \n"
        f"**Last seen:** {date_or(job.last_seen, 'unknown')}  \n"
        f"**Closed:** {date_or(job.closed_at, 'still open')}"
    )

with guard_column:
    verdict = "quarantined" if job.quarantined else "allowed"
    flagged = f" (flagged by {', '.join(job.flagged_by)})" if job.flagged_by else ""
    scores = " · ".join(
        f"{name}: {job.scores[name]:.2f}" if name in job.scores else f"{name}: n/a"
        for name in SCANNER_NAMES
    )
    st.markdown(f"**Guard verdict:** {verdict}{flagged}  \n{scores}")
    st.caption(f"Language: {job.language or 'unknown'}")

extracted = not job.quarantined and job.duplicate_of is None  # only these are extracted
if extracted:
    st.markdown(f"[Annotate for extraction](/annotate?id={job.id})")

if job.copies:
    links = ", ".join(f"[{copy.source}]({copy.url})" for copy in job.copies)
    st.markdown(f"**Also posted on:** {links}")


@st.cache_resource
def _start_tracing() -> None:
    """Once per app process: loads .env and traces DSPy calls to Langfuse."""
    from jobfit.extract.tracing import start_tracing

    start_tracing()


@st.cache_data(ttl=60)
def _annotations() -> dict[str, dict]:
    from langfuse import get_client

    return {
        posting_id: extraction.model_dump(mode="json")
        for posting_id, extraction in load_annotations(get_client()).items()
    }


def _annotated() -> dict[str, dict] | None:
    """The annotations by posting id, or None (with a warning) if they can't
    be read: then nothing is extracted here (see is_due)."""
    if not (os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")):
        st.warning(
            "Can't check whether this posting is annotated: the annotations are in Langfuse "
            "(set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY). Nothing is extracted until then."
        )
        return None
    try:
        return _annotations()
    except Exception as error:  # shown; the page still shows what is stored
        st.warning(
            f"Couldn't read the annotations from Langfuse ({type(error).__name__}: {error}). "
            "Nothing is extracted until they can be read."
        )
        return None


def _extraction() -> tuple[JobExtraction | None, str]:
    """The fields to show, and where they come from: the annotation, else the
    current model and prompt's extraction, made now if the posting is due."""
    _start_tracing()
    annotated = _annotated()
    if annotated is not None and str(job.id) in annotated:
        return JobExtraction.model_validate(annotated[str(job.id)]), "Annotated by hand"

    extractor = current_extractor()
    version = {"model": extractor.model, "prompt_version": extractor.prompt_version}
    if is_due(job.id, annotated=annotated, **version):
        from jobfit.extract.program import API_KEYS

        key = API_KEYS.get(extractor.model.split("/")[0])
        if key and not os.environ.get(key):
            st.caption(f"Set {key} to extract postings here with {extractor.model}.")
        else:
            try:
                with st.spinner(f"Extracting with {extractor.model}…"):
                    extractor.extract(job.id, job.text)
            except Exception as error:  # shown; the worker will try again
                st.warning(f"Extraction failed: {type(error).__name__}: {error}")

    stored = stored_extraction(job.id, job.text, **version)
    if stored is None:
        return None, "Not extracted yet."
    return (
        JobExtraction.model_validate(stored.data),
        f"Extracted by {stored.model} · prompt {stored.prompt_version} · "
        f"{date_or(stored.extracted_at, 'unknown')}",
    )


extraction, source = _extraction() if extracted else (None, "")
found = find_quotes(job.text, extraction.evidence.model_dump()) if extraction else Found()
# Plain text with its line breaks kept; escaped, so nothing in a posting is
# rendered as markup.
text_html = (
    '<div style="white-space: pre-wrap; line-height: 1.6; max-width: 80ch">'
    f"{highlighted_html(job.text, found.spans, COLORS, LABELS)}</div>"
)

st.divider()
show_text = st.toggle(
    "Show the text beside the extracted fields",
    key="show_text",
    disabled=extraction is None,
)
if extraction is not None:
    if show_text:
        fields_column, text_column = st.columns([2, 3])
    else:
        fields_column, text_column = st.container(), None
    with fields_column:
        st.subheader("Extracted details")
        hint = " Point at a highlight in the text to see its field." if show_text else ""
        st.caption(f"{source}.{hint}")
        st.html(details_html(extraction, found.missing))
    if text_column is not None:
        with text_column:
            st.caption("Stored text, after PII redaction and the guard")
            st.html(text_html)
else:
    if source:
        st.caption(source)
    st.caption("Stored text, after PII redaction and the guard")
    st.html(text_html)
