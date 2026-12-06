"""The annotation form starts from the stored extraction of the posting, for
the annotator to correct. Runs the real page (Streamlit's AppTest) against the
local Postgres, with a fake Langfuse. No model is called: the page only reads
what `jobfit.extract.run` stored.

AppTest can't edit tables, so languages and locations are only checked as
opened and saved.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import streamlit as st
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from jobfit.config import REPO_ROOT, CompanyConfig
from jobfit.db.models import Extraction, Posting
from jobfit.db.session import get_session
from jobfit.extract.run import extract_posting, text_hash
from jobfit.extract.schema import JobExtraction
from jobfit.ingest.guard import InjectionGuard
from jobfit.ingest.pipeline import run_ingest
from tests.fakes import (
    FakeAnonymizer,
    FakeExtractor,
    FakeFetcher,
    FakeLangfuse,
    fake_scanner,
    raw_posting,
)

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
        "evidence": {
            "remote_policy": ["two days a week at home"],
            "required_skills": ["Python is a must", "Kubernetes in production"],
        },
    }
)


@pytest.fixture
def langfuse(monkeypatch) -> FakeLangfuse:
    client = FakeLangfuse()
    monkeypatch.setattr("langfuse.get_client", lambda: client)
    # The current model and prompt, whose extractions start the form.
    monkeypatch.setattr("jobfit.extract.auto.AutoExtractor", FakeExtractor)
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


def _extract(
    extraction: JobExtraction,
    model: str = FakeExtractor.model,
    prompt_version: str = FakeExtractor.prompt_version,
) -> None:
    """Stores `extraction` as this model and prompt's result for the posting."""
    with get_session() as session:
        posting = session.scalars(select(Posting)).one()
        posting_id, text = posting.id, posting.normalized_text
    extract_posting(
        lambda posting: SimpleNamespace(extraction=extraction),
        posting_id,
        text,
        model=model,
        prompt_version=prompt_version,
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
    assert _saved(langfuse, posting_id) == FULL.model_dump(mode="json")


def _quotes(page: AppTest, field: str) -> list[str]:
    """The values of a field's evidence text boxes, in order."""
    return [box.value for box in page.text_input if box.label.startswith(f"Evidence for {field},")]


def _quote_box(page: AppTest, field: str, number: int):
    return _widget(page.text_input, f"Evidence for {field}, quote {number}")


def _click(page: AppTest, button_key: str, posting_id: str) -> None:
    page.button(key=f"{button_key}-{posting_id}").click()
    page.run()
    assert not page.exception


def test_evidence_opens_one_text_box_per_quote(langfuse, posting_id):
    _extract(FULL)
    page = _open(posting_id)
    assert _quotes(page, "required skills") == ["Python is a must", "Kubernetes in production"]
    assert _quotes(page, "salary") == []


def test_corrected_evidence_is_saved_one_quote_per_box(langfuse, posting_id):
    """For the job page to highlight the annotator's quotes."""
    _extract(FULL)
    page = _open(posting_id)
    _quote_box(page, "remote policy", 1).set_value("  two days at home ")
    _click(page, "evidence-add-remote_policy", posting_id)
    _click(page, "evidence-add-remote_policy", posting_id)  # left empty, not saved
    _quote_box(page, "remote policy", 2).set_value("Fridays are remote")
    _save(page)
    saved = _saved(langfuse, posting_id)["evidence"]
    assert saved["remote_policy"] == ["two days at home", "Fridays are remote"]
    assert saved["employment_type"] == []  # not filled in, left empty


def test_removing_a_quote_keeps_the_others(langfuse, posting_id):
    _extract(FULL)
    page = _open(posting_id)
    _click(page, "evidence-remove-required_skills-0", posting_id)
    assert _quotes(page, "required skills") == ["Kubernetes in production"]
    _save(page)
    assert _saved(langfuse, posting_id)["evidence"]["required_skills"] == [
        "Kubernetes in production"
    ]


def _previous(page: AppTest) -> list[str]:
    return [element.proto.body for element in page.get("html") if "Previous:" in element.proto.body]


def test_a_changed_field_shows_its_previous_value(langfuse, posting_id):
    _extract(FULL)
    page = _open(posting_id)
    assert not _previous(page)
    _widget(page.text_area, "Required skills").set_value("Python")
    page.run()
    assert len(_previous(page)) == 1
    assert "Previous: Python, Kubernetes" in _previous(page)[0]
    assert any(element.value == "Current:" for element in page.markdown)


def test_a_field_changed_back_shows_no_previous_value(langfuse, posting_id):
    _extract(FULL)
    page = _open(posting_id)
    _widget(page.selectbox, "Remote policy").set_value("onsite")
    page.run()
    _widget(page.selectbox, "Remote policy").set_value("hybrid")
    page.run()
    assert not _previous(page)


def test_a_blank_form_shows_no_previous_values(langfuse, posting_id):
    page = _open(posting_id)
    _widget(page.selectbox, "Remote policy").set_value("onsite")
    page.run()
    assert not _previous(page)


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


def test_extraction_by_another_model_is_not_used(langfuse, posting_id):
    """The form starts from the current model and prompt's extraction only."""
    _extract(JobExtraction(remote_policy="remote"), model="other-model")
    assert _remote_policy(_open(posting_id)) is None


def test_extraction_from_an_older_prompt_is_not_used(langfuse, posting_id):
    """Older prompts' results may not fit the current schema (evidence was one
    string per field): they are ignored, not read."""
    with get_session() as session:
        posting = session.scalars(select(Posting)).one()
        session.add(
            Extraction(
                posting_id=posting.id,
                model=FakeExtractor.model,
                prompt_version="v0",
                text_hash=text_hash(posting.normalized_text),
                data={"remote_policy": "onsite", "evidence": {"remote_policy": "in the office"}},
            )
        )
    assert _remote_policy(_open(posting_id)) is None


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


def test_failed_save_shows_an_error_and_keeps_the_corrections(langfuse, posting_id, monkeypatch):
    """Langfuse unreachable: nothing is saved, the annotator is told, and the
    corrections are still in the form to save again."""

    def fail(**kwargs):
        raise ConnectionError("Langfuse is down")

    monkeypatch.setattr(langfuse, "create_dataset_item", fail)
    _extract(FULL)
    page = _open(posting_id)
    _widget(page.selectbox, "Remote policy").set_value("onsite")
    _save(page)  # an error message, not a crash
    assert any("not saved" in error.value.lower() for error in page.error)
    assert not page.success
    assert _remote_policy(page) == "onsite"
    assert posting_id not in langfuse.items
