from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, defer

from jobfit.db.models import Company, GuardResult, JobStatus, Posting, Source

if TYPE_CHECKING:  # the postings app imports this module without torch installed
    from jobfit.ingest.guard import ScannerResult


def get_or_create_company(session: Session, name: str) -> Company:
    company = session.scalar(select(Company).where(Company.name == name))
    if company is None:
        company = Company(name=name)
        session.add(company)
        session.flush()
    return company


def get_or_create_source(session: Session, name: str) -> Source:
    source = session.scalar(select(Source).where(Source.name == name))
    if source is None:
        source = Source(name=name)
        session.add(source)
        session.flush()
    return source


def find_existing_posting(session: Session, source_id, external_id: str) -> Posting | None:
    return session.scalar(
        select(Posting).where(Posting.source_id == source_id, Posting.external_id == external_id)
    )


def iter_canonical_postings(session: Session) -> list[Posting]:
    """Postings not already marked as a duplicate of another — the set a new
    posting's MinHash signature gets compared against for near-dup detection.

    Ordered by first_seen so that, when a new posting matches more than one
    existing candidate, the earliest one deterministically wins as canonical
    — without this, Postgres gives no row-order guarantee and the winner
    could differ between runs.
    """
    query = (
        select(Posting)
        .options(defer(Posting.raw_payload))  # whole saved pages, about 6 MB each on LinkedIn
        .where(Posting.is_duplicate_of.is_(None))
        .order_by(Posting.first_seen)
    )
    return list(session.scalars(query))


def mark_closed_postings(
    session: Session, company_id, source_id, seen_external_ids: Collection[str], now: datetime
) -> None:
    """Sets closed_at on a company's postings that are no longer on its board
    (and weren't already closed)."""
    session.execute(
        update(Posting)
        .where(
            Posting.company_id == company_id,
            Posting.source_id == source_id,
            Posting.external_id.not_in(seen_external_ids),
            Posting.closed_at.is_(None),
        )
        .values(closed_at=now)
    )


def set_guard_results(session: Session, posting_id, results: Iterable[ScannerResult]) -> None:
    """Stores a posting's guard results, replacing any it already has."""
    session.execute(delete(GuardResult).where(GuardResult.posting_id == posting_id))
    session.add_all(
        GuardResult(
            posting_id=posting_id,
            scanner=result.scanner,
            score=result.score,
            flagged=result.flagged,
            model=result.model,
        )
        for result in results
    )


def set_status(session: Session, posting_id, status: str) -> None:
    """Sets a posting's status. Any status can follow any other."""
    posting = session.get_one(Posting, posting_id)
    posting.status = JobStatus(status)  # raises ValueError on an unknown status
    posting.status_changed_at = datetime.now(UTC)
