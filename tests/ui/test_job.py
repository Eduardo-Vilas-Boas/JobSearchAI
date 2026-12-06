"""The job page extracts a posting it opens if it has no current extraction,
and shows the annotation instead for an annotated one. Runs the real page
(Streamlit's AppTest) against the local Postgres, with a fake extractor and a
fake Langfuse: no model is called.
"""

from __future__ import annotations

import pytest
import streamlit as st
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from jobfit.config import REPO_ROOT, CompanyConfig
from jobfit.db.models import Extraction, Posting
from jobfit.db.session import get_session
from jobfit.extract.dataset import save_annotation
from jobfit.extract.run import text_hash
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

PAGE = REPO_ROOT / "src" / "jobfit" / "ui" / "job.py"
ACME = CompanyConfig(name="Acme", ats="greenhouse", board_token="acme")
# Stored by an older prompt, when each field's evidence was one string: the
# current schema can't read it, and doesn't have to.
OLD_PROMPT_DATA = {"remote_policy": "onsite", "evidence": {"remote_policy": "in the office"}}


@pytest.fixture
def langfuse(monkeypatch) -> FakeLangfuse:
    client = FakeLangfuse()
    monkeypatch.setattr("langfuse.get_client", lambda: client)
    monkeypatch.setattr("jobfit.extract.auto.AutoExtractor", FakeExtractor)
    # The page must not load the real keys or trace to the real Langfuse.
    monkeypatch.setattr("jobfit.extract.tracing.start_tracing", lambda: None)
    for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(name, "fake")
    FakeExtractor.calls = []
    # Both are shared by every run of the page, so by every test.
    st.cache_data.clear()
    st.cache_resource.clear()
    return client


@pytest.fixture
def posting(clean_db) -> Posting:
    run_ingest(
        [ACME],
        fetchers={"greenhouse": FakeFetcher({"acme": [raw_posting("1")]})},
        anonymizer=FakeAnonymizer(),
        guard=InjectionGuard([fake_scanner("Scanner", flag_on="Ignore previous")]),
    )
    with get_session() as session:
        found = session.scalars(select(Posting)).one()
        session.expunge(found)
    return found


def _open(posting: Posting) -> AppTest:
    page = AppTest.from_file(PAGE, default_timeout=20)
    page.query_params["id"] = str(posting.id)
    page.run()
    assert not page.exception
    return page


def _store_old_extraction(posting: Posting) -> None:
    with get_session() as session:
        session.add(
            Extraction(
                posting_id=posting.id,
                model=FakeExtractor.model,
                prompt_version="v0",
                text_hash=text_hash(posting.normalized_text),
                data=OLD_PROMPT_DATA,
            )
        )


def _captions(page: AppTest) -> str:
    return " | ".join(caption.value for caption in page.caption)


def test_posting_without_an_extraction_is_extracted_when_opened(langfuse, posting):
    page = _open(posting)
    assert FakeExtractor.calls == [str(posting.id)]
    assert "Extracted by fake-model" in _captions(page)


def test_current_extraction_is_not_made_again(langfuse, posting):
    _open(posting)
    _open(posting)
    assert len(FakeExtractor.calls) == 1


def test_annotated_posting_shows_its_annotation_and_is_not_extracted(langfuse, posting):
    save_annotation(
        langfuse,
        posting_id=str(posting.id),
        posting=posting.normalized_text,
        extraction=JobExtraction(remote_policy="onsite"),
        split="test",
    )
    page = _open(posting)
    assert FakeExtractor.calls == []
    assert "Annotated by hand" in _captions(page)


def _without_keys(monkeypatch, langfuse):
    monkeypatch.delenv("LANGFUSE_SECRET_KEY")


def _unreachable(monkeypatch, langfuse):
    def fail(*args, **kwargs):
        raise ConnectionError("Langfuse is down")

    monkeypatch.setattr(langfuse, "get_dataset", fail)


@pytest.mark.parametrize(
    "break_langfuse", [_without_keys, _unreachable], ids=["no keys", "unreachable"]
)
def test_posting_is_not_extracted_when_the_annotations_cannot_be_read(
    langfuse, posting, monkeypatch, break_langfuse
):
    """It might be annotated: better to show what is stored than to extract it again."""
    break_langfuse(monkeypatch, langfuse)
    page = _open(posting)
    assert FakeExtractor.calls == []
    assert any("annotations" in warning.value for warning in page.warning)


def test_extraction_from_an_older_prompt_is_replaced_when_opened(langfuse, posting):
    _store_old_extraction(posting)
    page = _open(posting)
    assert FakeExtractor.calls == [str(posting.id)]
    assert "prompt v1" in _captions(page)


def test_extraction_from_an_older_prompt_is_not_shown(langfuse, posting, monkeypatch):
    """Even when no new one can be made: only the current version is shown."""
    _store_old_extraction(posting)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY")  # annotations unreadable, so nothing is due
    captions = _captions(_open(posting))
    assert "Not extracted yet" in captions
    assert "Extracted by" not in captions


def test_posting_is_not_extracted_without_the_models_api_key(langfuse, posting, monkeypatch):
    """The key checked is the current model's provider's, named on the page."""
    monkeypatch.setattr(FakeExtractor, "model", "gemini/fake-model")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    page = _open(posting)
    assert FakeExtractor.calls == []
    assert "GEMINI_API_KEY" in _captions(page)
