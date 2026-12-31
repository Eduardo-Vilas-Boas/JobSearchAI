"""Tests for reading postings and setting a job's status, against the local Postgres."""

import pytest
from sqlalchemy import event, select

from jobfit.config import CompanyConfig
from jobfit.db.models import Posting
from jobfit.db.session import get_session
from jobfit.db.store import find_existing_posting, iter_canonical_postings, set_status
from jobfit.extract.run import is_due
from jobfit.ingest.guard import InjectionGuard
from jobfit.ingest.pipeline import run_ingest
from jobfit.ui.data import load_job, load_postings
from tests.fakes import FakeAnonymizer, FakeFetcher, fake_scanner, raw_posting


@pytest.fixture
def posting_id(clean_db):
    run_ingest(
        [CompanyConfig(name="Acme", ats="greenhouse", board_token="acme")],
        guard=InjectionGuard([fake_scanner("Scanner")]),
        anonymizer=FakeAnonymizer(),
        fetchers={"greenhouse": FakeFetcher({"acme": [raw_posting("a1")]})},
    )
    with get_session() as session:
        return session.scalar(select(Posting.id))


def _status(posting_id):
    with get_session() as session:
        posting = session.get_one(Posting, posting_id)
        return posting.status, posting.status_changed_at


def test_any_status_can_follow_any_other(posting_id):
    for status in ["interviewing", "new", "closed", "applied"]:
        with get_session() as session:
            set_status(session, posting_id, status)
        assert _status(posting_id)[0] == status


def test_changing_status_records_when(posting_id):
    with get_session() as session:
        set_status(session, posting_id, "applied")
    first_change = _status(posting_id)[1]

    with get_session() as session:
        set_status(session, posting_id, "interviewing")

    assert first_change is not None
    assert _status(posting_id)[1] > first_change


def test_unknown_status_is_rejected(posting_id):
    with pytest.raises(ValueError, match="ghosted"), get_session() as session:
        set_status(session, posting_id, "ghosted")
    assert _status(posting_id)[0] == "new"


def _read_for_dedup(posting_id) -> int:
    with get_session() as session:
        return len(iter_canonical_postings(session))


def _read_for_the_table(posting_id) -> int:
    load_postings.clear()  # cached, and maybe filled by another test
    return len(load_postings())


def _read_for_the_job_page(posting_id) -> bool:
    return load_job(posting_id) is not None


def _read_to_see_if_extraction_is_due(posting_id) -> bool:
    return is_due(posting_id, annotated=(), model="model-a", prompt_version="v1")


def _read_when_fetched_again(posting_id) -> bool:
    with get_session() as session:
        source_id = session.scalar(select(Posting.source_id))
        return find_existing_posting(session, source_id, "a1") is not None


@pytest.mark.parametrize(
    "read",
    [
        _read_for_dedup,
        _read_for_the_table,
        _read_for_the_job_page,
        _read_to_see_if_extraction_is_due,
        _read_when_fetched_again,
    ],
)
def test_reading_postings_leaves_the_saved_pages_in_the_database(posting_id, read):
    """raw_payload holds the whole page of a LinkedIn posting, about 6 MB each.
    Only reprocessing needs it, one posting at a time."""
    queries = []
    with get_session() as session:
        engine = session.get_bind()

    def record(conn, cursor, statement, *_):
        queries.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        assert read(posting_id) == 1
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert any("FROM postings" in query for query in queries)
    assert not any("raw_payload" in query for query in queries)
