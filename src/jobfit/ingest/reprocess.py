"""Re-runs the pipeline's steps on postings already stored, without fetching:

    uv run python -m jobfit.ingest.reprocess [--company NAME] [--stale] [--dry-run]

Each posting is parsed again from its raw_payload, then normalized,
anonymized and guarded, and the results overwrite the stored ones. It starts
from the payload, not the stored text, because the guard's hidden-character
check strips what it finds: run on the stored text it would find nothing and
release the posting.

Left alone: the user's status, the lifecycle dates, the posting's identity
(company, source, ids) and its payload. Dedup is not re-run, so a posting the
user is tracking can't be hidden as a duplicate. content_hash is updated
along with the title and location it is made from, so later ingests compare
against the posting as it now reads.
"""

from __future__ import annotations

import argparse
import uuid
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobfit.config import load_blocked_companies
from jobfit.db.models import Company, GuardResult, Posting
from jobfit.db.session import get_session
from jobfit.db.store import set_guard_results
from jobfit.ingest.anonymize import Anonymizer, get_anonymizer
from jobfit.ingest.capture import parse_capture
from jobfit.ingest.dedup import content_hash
from jobfit.ingest.fetchers.base import RawPosting
from jobfit.ingest.fetchers.registry import PARSERS
from jobfit.ingest.guard import InjectionGuard, get_guard
from jobfit.ingest.normalize import detect_language, html_to_text
from jobfit.ingest.pipeline import clean_and_guard, company_key


@dataclass(frozen=True)
class PostingRef:
    """Names a posting in the report, by its title before reprocessing."""

    company: str
    source: str
    external_id: str
    title: str

    def __str__(self) -> str:
        return f"{self.company}: {self.title} ({self.source} {self.external_id})"


@dataclass
class ReprocessStats:
    processed: int = 0
    newly_quarantined: list[PostingRef] = field(default_factory=list)
    newly_released: list[PostingRef] = field(default_factory=list)
    text_changed: list[PostingRef] = field(default_factory=list)
    # Stored postings whose company is on the blocklist now. Only reported.
    blocked: list[PostingRef] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class BadParse(ValueError):
    """The payload was read, but not into a usable version of this posting."""


@dataclass(frozen=True)
class Scope:
    """Which stored postings to reprocess; by default, all of them.

    `company` limits it to one company, by its stored name. `only_stale`
    limits it to postings judged by other checks or models than the current
    guard's.
    """

    company: str | None = None
    only_stale: bool = False


def reprocess(
    scope: Scope = Scope(),
    guard: InjectionGuard | None = None,
    anonymizer: Anonymizer | None = None,
    dry_run: bool = False,
    blocked_companies: Collection[str] = (),
) -> ReprocessStats:
    """Reprocesses the postings in `scope`, closed ones included, oldest first.

    `dry_run` reports what would change and writes nothing.

    Each posting is saved on its own: one that fails is reported, keeps its
    old result, and doesn't stop the rest.
    """
    guard = guard or get_guard()
    anonymizer = anonymizer or get_anonymizer()
    blocked = frozenset(company_key(name) for name in blocked_companies)
    stats = ReprocessStats()

    with get_session() as session:
        posting_ids = _select_postings(session, scope, guard)

    for posting_id in posting_ids:
        with get_session() as session:
            posting = session.get_one(Posting, posting_id)
            ref = PostingRef(
                company=posting.company.name,
                source=posting.source.name,
                external_id=posting.external_id,
                title=posting.title,
            )
        if company_key(ref.company) in blocked:
            stats.blocked.append(ref)
        try:
            with get_session() as session:
                change = _reprocess_posting(session, posting_id, guard, anonymizer, dry_run)
        except Exception as exc:  # one bad posting shouldn't stop the run
            stats.errors.append(f"{ref}: {type(exc).__name__}: {exc}")
            continue
        # Counted once the session has committed, so a failed save isn't counted as done.
        stats.processed += 1
        if change.newly_quarantined:
            stats.newly_quarantined.append(ref)
        if change.newly_released:
            stats.newly_released.append(ref)
        if change.text_changed:
            stats.text_changed.append(ref)

    return stats


def _select_postings(session: Session, scope: Scope, guard: InjectionGuard) -> list[uuid.UUID]:
    query = select(Posting.id).order_by(Posting.first_seen, Posting.id)
    if scope.company is not None:
        company_id = session.scalar(select(Company.id).where(Company.name == scope.company))
        if company_id is None:
            raise ValueError(f"no stored company named {scope.company!r}")
        query = query.where(Posting.company_id == company_id)
    posting_ids = list(session.scalars(query))
    if not scope.only_stale:
        return posting_ids

    judged_by: dict[uuid.UUID, dict[str, str | None]] = defaultdict(dict)
    for posting_id, scanner, model in session.execute(
        select(GuardResult.posting_id, GuardResult.scanner, GuardResult.model)
    ):
        judged_by[posting_id][scanner] = model
    return [i for i in posting_ids if judged_by[i] != guard.models]


@dataclass(frozen=True)
class _Change:
    newly_quarantined: bool
    newly_released: bool
    text_changed: bool


def _reprocess_posting(
    session: Session,
    posting_id: uuid.UUID,
    guard: InjectionGuard,
    anonymizer: Anonymizer,
    dry_run: bool,
) -> _Change:
    posting = session.get_one(Posting, posting_id)
    raw = _parse(posting)
    result = clean_and_guard(raw, anonymizer, guard)

    text = result.sanitized_text
    change = _Change(
        newly_quarantined=result.quarantined and not posting.is_quarantined,
        newly_released=posting.is_quarantined and not result.quarantined,
        text_changed=posting.normalized_text != text,
    )
    if not dry_run:
        posting.title = raw.title
        posting.location_raw = raw.location
        posting.url = raw.url
        posting.posted_at = raw.posted_at
        posting.language = detect_language(text)
        posting.normalized_text = text
        posting.content_hash = content_hash(raw.title, posting.company.name, raw.location)
        posting.is_quarantined = result.quarantined
        set_guard_results(session, posting.id, result.results)
    return change


def _parse(posting: Posting) -> RawPosting:
    """The posting as the current parser reads its stored payload."""
    parse_job = PARSERS.get(posting.source.name)
    if parse_job is not None:
        raw = parse_job(posting.raw_payload, posting.company.name)
    else:
        # A captured page. first_seen is when it was captured, to within
        # seconds, which the page's relative dates ("2 weeks ago") count from.
        payload = posting.raw_payload
        raw = parse_capture(payload["html"], payload["url"], posting.first_seen)

    if raw.external_id != posting.external_id:
        raise BadParse(f"parsed as a different job, {raw.external_id!r}")
    if not raw.title.strip():
        raise BadParse("parsed to an empty title")
    if not html_to_text(raw.description_html):
        raise BadParse("parsed to an empty description")
    return raw


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m jobfit.ingest.reprocess",
        description="Re-run parsing, redaction and the guard on stored postings.",
    )
    parser.add_argument("--company", help="only this company's postings")
    parser.add_argument(
        "--stale",
        action="store_true",
        help="only postings judged by other checks or models than the current guard's; "
        "parser and code changes aren't detected",
    )
    parser.add_argument("--dry-run", action="store_true", help="report changes, write nothing")
    args = parser.parse_args()

    try:
        stats = reprocess(
            Scope(company=args.company, only_stale=args.stale),
            dry_run=args.dry_run,
            blocked_companies=load_blocked_companies(),
        )
    except ValueError as exc:
        parser.error(str(exc))

    if args.dry_run:
        print("Dry run: nothing was written.")
    print(f"Reprocessed:       {stats.processed}")
    _print_list("Newly quarantined", stats.newly_quarantined)
    _print_list("Newly released", stats.newly_released)
    _print_list("Text changed", stats.text_changed)
    _print_list("Blocked companies", stats.blocked)
    _print_list("Errors", stats.errors)


def _print_list(label: str, items: Collection[object]) -> None:
    print(f"{label + ':':<18} {len(items)}")
    for item in items:
        print(f"  - {item}")


if __name__ == "__main__":
    main()
