"""Extracts the stored postings with one model and stores the results:

    uv run python -m jobfit.extract.run --model haiku|gemini [--limit N]

Skips quarantined postings, duplicates, and postings already extracted from
the same text by the same model and prompt. A posting that fails (no valid
answer, provider down) is reported and tried again by the next run.
"""

from __future__ import annotations

import argparse
import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from jobfit.db.models import Extraction, Posting
from jobfit.db.session import get_session


@dataclass
class ExtractionStats:
    extracted: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def failed(self) -> int:
        return len(self.errors)


def run_extraction(
    program: Callable[..., Any], *, model: str, prompt_version: str, limit: int | None = None
) -> ExtractionStats:
    """`program` takes `posting` and returns an object with `extraction`. Each
    result is committed on its own, so an interrupted run keeps what it has.
    `limit` counts postings sent to the model."""
    stats = ExtractionStats()
    for posting_id, title, text in _pending(model, prompt_version)[:limit]:
        try:
            extraction = program(posting=text).extraction
        except Exception as error:  # one posting must not stop the others
            stats.errors.append(f"{title}: {type(error).__name__}: {error}")
            continue
        with get_session() as session:
            row = session.scalars(
                select(Extraction).where(
                    Extraction.posting_id == posting_id,
                    Extraction.model == model,
                    Extraction.prompt_version == prompt_version,
                )
            ).one_or_none()
            if row is None:
                row = Extraction(posting_id=posting_id, model=model, prompt_version=prompt_version)
                session.add(row)
            row.text_hash = text_hash(text)
            row.data = extraction.model_dump(mode="json")
        stats.extracted += 1
    return stats


def _pending(model: str, prompt_version: str) -> list[tuple[uuid.UUID, str, str]]:
    """(id, title, text) of the postings to extract, oldest first."""
    with get_session() as session:
        postings = session.execute(
            select(Posting.id, Posting.title, Posting.normalized_text)
            .where(~Posting.is_quarantined, Posting.is_duplicate_of.is_(None))
            .order_by(Posting.first_seen, Posting.id)
        ).all()
        done = dict(
            session.execute(
                select(Extraction.posting_id, Extraction.text_hash).where(
                    Extraction.model == model, Extraction.prompt_version == prompt_version
                )
            ).all()
        )
    return [
        (posting_id, title, text)
        for posting_id, title, text in postings
        if done.get(posting_id) != text_hash(text)
    ]


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def main() -> None:
    import dspy

    from jobfit.extract import program as programs
    from jobfit.extract.tracing import start_tracing

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", choices=programs.MODELS, required=True)
    parser.add_argument("--limit", type=int, help="extract at most this many postings")
    args = parser.parse_args()

    langfuse = start_tracing()
    program = programs.load_program(args.model)
    # No cache: a failed posting's next try must reach the model.
    lm = programs.build_lm(programs.MODELS[args.model], cache=False)
    with dspy.context(lm=lm, adapter=programs.adapter()):
        stats = run_extraction(
            program,
            model=programs.MODELS[args.model],
            prompt_version=programs.prompt_version(program),
            limit=args.limit,
        )
    langfuse.flush()

    print(f"Extracted: {stats.extracted}")
    print(f"Failed:    {stats.failed}")
    for error in stats.errors:
        print(f"  - {error}")


if __name__ == "__main__":
    main()
