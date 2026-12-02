"""The annotation form starts from the stored extraction of the posting, for
the annotator to correct. Runs the real page (Streamlit's AppTest) against the
local Postgres, with a fake Langfuse. No model is called: the page only reads
what `jobfit.extract.run` stored.

AppTest can't edit tables, so languages and locations are only checked as
opened and saved.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import streamlit as st
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from jobfit.config import REPO_ROOT, CompanyConfig
from jobfit.db.models import Extraction, Posting
from jobfit.db.session import get_session
from jobfit.extract.run import run_extraction
from jobfit.extract.schema import JobExtraction
from jobfit.ingest.guard import InjectionGuard
from jobfit.ingest.pipeline import run_ingest
from tests.fakes import FakeAnonymizer, FakeFetcher, FakeLangfuse, fake_scanner, raw_posting

PAGE = REPO_ROOT / "src" / "jobfit" / "ui" / "annotate.py"
ACME = CompanyConfig(name="Acme", ats="greenhouse", board_token="acme")

# Every field filled in, none with its default.
FULL = JobExtraction.model_validate(
    {
        "leadership": ["technical_lead"],
        "min_years_experience": 3,
        "employment_type": ["full_time", "part_time"],
        "required_skills": ["Python", "Kubernetes"],
        "nice_to_have_skills": ["Rust"],
        "languages": [{"language": "German", "level": "plus"}],
        "remote_policy": "hybrid",
        "locations": [
            {"city": "Zurich", "country": "Switzerland"},
            {"city": None, "country": "Germany"},
        ],
        "salary": {"min": 100000, "max": 120000, "currency": "CHF", "period": "year"},
        "evidence": {"remote_policy": "two days a week at home"},
    }
)


@pytest.fixture
def langfuse(monkeypatch) -> FakeLangfuse:
    client = FakeLangfuse()
    monkeypatch.setattr("langfuse.get_client", lambda: client)
    # The page must not load the real keys into the tests' environment.
    monkeypatch.setattr("dotenv.load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "fake")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "fake")
    # Both are shared by every run of the page, so by every test.
    st.cache_data.clear()
    st.cache_resource.clear()
    return client


@pytest.fixture
def posting_id(clean_db) -> str:
    run_ingest(
        [ACME],
        fetchers={"greenhouse": FakeFetcher({"acme": [raw_posting("1")]})},
        anonymizer=FakeAnonymizer(),
        guard=InjectionGuard([fake_scanner("Scanner", flag_on="Ignore previous")]),
    )
    with get_session() as session:
        return str(session.scalars(select(Posting.id)).one())


def _extract(extraction: JobExtraction, model: str = "model-a") -> None:
    run_extraction(
        lambda posting: SimpleNamespace(extraction=extraction), model=model, prompt_version="v1"
    )


def _open(posting_id: str) -> AppTest:
    page = AppTest.from_file(PAGE, default_timeout=20)
    page.query_params["id"] = posting_id
    page.run()
    assert not page.exception
    return page


def _save(page: AppTest) -> None:
    next(button for button in page.button if button.label == "Save").click()
    page.run()
    assert not page.exception


def _widget(widgets, label: str):
    return next(widget for widget in widgets if widget.label.startswith(label))


def _remote_policy(page: AppTest) -> str | None:
    return _widget(page.selectbox, "Remote policy").value


def _saved(langfuse: FakeLangfuse, posting_id: str) -> dict:
    return langfuse.items[posting_id].expected_output


def test_saving_the_form_as_opened_saves_every_extracted_field(langfuse, posting_id):
    _extract(FULL)
    _save(_open(posting_id))
    assert _saved(langfuse, posting_id) == FULL.model_dump(mode="json", exclude={"evidence"})


def test_a_correction_replaces_the_extracted_value(langfuse, posting_id):
    _extract(FULL)
    page = _open(posting_id)
    _widget(page.selectbox, "Remote policy").set_value("onsite")
    _widget(page.text_area, "Required skills").set_value("Python")
    _save(page)
    saved = _saved(langfuse, posting_id)
    assert saved["remote_policy"] == "onsite"
    assert saved["required_skills"] == ["Python"]
    assert saved["nice_to_have_skills"] == ["Rust"]  # not corrected


def test_posting_not_extracted_yet_has_a_blank_form(langfuse, posting_id):
    page = _open(posting_id)
    assert _remote_policy(page) is None
    assert _widget(page.text_area, "Required skills").value == ""


def test_extraction_of_an_older_text_is_not_used(langfuse, posting_id):
    _extract(FULL)
    with get_session() as session:
        session.scalars(select(Posting)).one().normalized_text = "Corrected"
        session.commit()
    assert _remote_policy(_open(posting_id)) is None


def test_latest_extraction_is_used(langfuse, posting_id):
    _extract(JobExtraction(remote_policy="remote"), model="model-a")
    _extract(JobExtraction(remote_policy="onsite"), model="model-b")
    with get_session() as session:
        for row in session.scalars(select(Extraction)):
            year = 2026 if row.model == "model-a" else 2025
            row.extracted_at = datetime(year, 1, 1, tzinfo=UTC)
        session.commit()
    assert _remote_policy(_open(posting_id)) == "remote"


def test_annotated_posting_opens_with_its_annotation(langfuse, posting_id):
    """Otherwise saving it again would put the model's answers back over the
    corrections."""
    _extract(JobExtraction(remote_policy="remote", required_skills=["Java"]))
    page = _open(posting_id)
    _widget(page.selectbox, "Remote policy").set_value("onsite")
    _widget(page.text_area, "Required skills").set_value("Python")
    _save(page)
    reopened = _open(posting_id)
    assert _remote_policy(reopened) == "onsite"
    assert _widget(reopened.text_area, "Required skills").value == "Python"
