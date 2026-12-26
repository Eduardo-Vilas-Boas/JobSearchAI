"""Extracts the stored postings with one model and stores the results:

    uv run python -m jobfit.extract.run --model haiku|gemini [--limit N] [--threads N]

Extracts the postings that are due (see `is_due`, the rule the worker and the
job page follow too): not annotated, not quarantined, not duplicates, and not
already extracted from the same text by the same model and prompt. If the
annotations can't be read, nothing is extracted. A posting that fails (no
valid answer, provider down) is reported and tried again by the next run.
"""

from __future__ import annotations

import argparse
import hashlib
import uuid
from collections.abc import Callable, Collection
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from jobfit.db.models import Extraction, Posting
from jobfit.db.session import get_session
from jobfit.extract.dataset import load_annotations
from jobfit.extract.schema import JobExtraction


@dataclass
class ExtractionStats:
    extracted: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def failed(self) -> int:
        return len(self.errors)


class Extractor(Protocol):
    """What run_extraction() needs, as jobfit.extract.auto.AutoExtractor has:
    the model and prompt, and `extract`, which sets up the model itself on
    each call (so it works in any thread) and stores the result."""

    # Properties, so a class may provide them read-only (AutoExtractor computes them).
    @property
    def model(self) -> str: ...

    @property
    def prompt_version(self) -> str: ...

    def extract(self, posting_id: uuid.UUID, text: str) -> JobExtraction: ...


def run_extraction(
    extractor: Extractor,
    *,
    limit: int | None = None,
    annotated: Collection[str] | None = frozenset(),
    threads: int = 1,
) -> ExtractionStats:
    """Extracts every posting that is due (see `is_due`), oldest first,
    `threads` at a time. Each result is committed on its own, so an
    interrupted run keeps what it has, and one failure doesn't stop the
    others. `limit` counts postings sent to the model."""
    due = [
        (posting_id, title, text)
        for posting_id, title, text in _candidates()
        if is_due(
            posting_id,
            annotated=annotated,
            model=extractor.model,
            prompt_version=extractor.prompt_version,
        )
    ][:limit]

    def extract(row: tuple[uuid.UUID, str, str]) -> str | None:
        """None, or the error, so it is reported rather than stopping the run."""
        posting_id, title, text = row
        try:
            extractor.extract(posting_id, text)
        except Exception as error:  # one posting must not stop the others
            return f"{title}: {type(error).__name__}: {error}"
        return None

    stats = ExtractionStats()
    with ThreadPoolExecutor(max_workers=threads) as pool:
        for error in pool.map(extract, due):
            if error is None:
                stats.extracted += 1
            else:
                stats.errors.append(error)
    return stats


def is_due(
    posting_id: uuid.UUID,
    *,
    annotated: Collection[str] | None,
    model: str,
    prompt_version: str,
) -> bool:
    """Whether the posting should be sent to the model: the one rule the job
    page and the worker share.

    Not due if it is annotated (the annotation is shown instead), quarantined
    or a duplicate, or already extracted by this model and prompt from its
    current text. So a posting never extracted is due, and so is one whose
    extraction comes from another prompt or an older text. `annotated` holds
    the annotated postings' ids as text; None means they couldn't be read, and
    then nothing is due, rather than risk extracting an annotated one."""
    if annotated is None or str(posting_id) in annotated:
        return False
    with get_session() as session:
        posting = session.get(Posting, posting_id)
        if posting is None or posting.is_quarantined or posting.is_duplicate_of is not None:
            return False
        text = posting.normalized_text
    return current_extraction(posting_id, text, model=model, prompt_version=prompt_version) is None


def extract_posting(
    program: Callable[..., Any],
    posting_id: uuid.UUID,
    text: str,
    *,
    model: str,
    prompt_version: str,
) -> JobExtraction:
    """Extracts one posting's text and stores the result, replacing this model
    and prompt's earlier one. Safe to run for the same posting from two places
    at once (the job page and the worker): the later result wins."""
    extraction = program(posting=text).extraction
    values = {"text_hash": text_hash(text), "data": extraction.model_dump(mode="json")}
    with get_session() as session:
        session.execute(
            insert(Extraction)
            .values(
                id=uuid.uuid4(),
                posting_id=posting_id,
                model=model,
                prompt_version=prompt_version,
                **values,
            )
            .on_conflict_do_update(
                constraint="uq_extraction_posting_model_prompt",
                set_={**values, "extracted_at": func.now()},
            )
        )
    return extraction


def current_extraction(
    posting_id: uuid.UUID, text: str, *, model: str, prompt_version: str
) -> Extraction | None:
    """The stored extraction of this text by this model and prompt, if any.
    Other versions are ignored: they may not fit the current schema."""
    with get_session() as session:
        return session.scalars(
            select(Extraction).where(
                Extraction.posting_id == posting_id,
                Extraction.model == model,
                Extraction.prompt_version == prompt_version,
                Extraction.text_hash == text_hash(text),
            )
        ).one_or_none()


def _candidates() -> list[tuple[uuid.UUID, str, str]]:
    """(id, title, text) of every posting, oldest first; `is_due` decides."""
    with get_session() as session:
        rows = session.execute(
            select(Posting.id, Posting.title, Posting.normalized_text).order_by(
                Posting.first_seen, Posting.id
            )
        ).all()
    return [(posting_id, title, text) for posting_id, title, text in rows]


def read_annotated(client: Any) -> set[str] | None:
    """The annotated postings' ids, for `is_due`; None, with the reason
    printed, if they can't be read. `client` is a langfuse.Langfuse."""
    try:
        return set(load_annotations(client))
    except Exception as error:  # then nothing is due
        print(f"Couldn't read the annotations: {type(error).__name__}: {error}", flush=True)
        return None


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def main() -> None:
    from jobfit.extract.auto import AutoExtractor
    from jobfit.extract.program import MODELS
    from jobfit.extract.tracing import start_tracing

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--limit", type=int, help="extract at most this many postings")
    parser.add_argument("--threads", type=int, default=4, help="postings sent at once")
    args = parser.parse_args()

    langfuse = start_tracing()
    stats = run_extraction(
        AutoExtractor(args.model),
        limit=args.limit,
        annotated=read_annotated(langfuse),
        threads=args.threads,
    )
    langfuse.flush()

    print(f"Extracted: {stats.extracted}")
    print(f"Failed:    {stats.failed}")
    for error in stats.errors:
        print(f"  - {error}")


if __name__ == "__main__":
    main()
