"""Automatic extraction with one model, kept current without anyone running a
command. Used by the job page (a posting opened without a current extraction)
and by the worker, which extracts the rest in the background:

    uv run python -m jobfit.extract.auto [--every SECONDS] [--once] [--threads N]

"Current" means by this model, with its current prompt, of the posting's
current text: a new prompt (after optimizing) or a reprocessed text makes the
posting due again. Annotated postings are never sent: the annotation is shown
instead. The rule is `run.is_due`, shared with the job page. Imports DSPy.
"""

from __future__ import annotations

import argparse
import time
import uuid
from dataclasses import dataclass
from functools import cached_property

import dspy

from jobfit.extract import program as programs
from jobfit.extract.run import extract_posting, read_annotated, run_extraction
from jobfit.extract.schema import JobExtraction

AUTO_MODEL = "haiku"  # the user's choice, until an evaluation says otherwise


@dataclass
class AutoExtractor:
    model_key: str = AUTO_MODEL

    @cached_property
    def program(self) -> dspy.Predict:
        return programs.load_program(self.model_key)

    @property
    def model(self) -> str:
        return programs.MODELS[self.model_key]

    @cached_property
    def prompt_version(self) -> str:
        return programs.prompt_version(self.program)

    def _context(self):
        # No cache: a failed posting's next try must reach the model.
        lm = programs.build_lm(self.model, cache=False)
        return dspy.context(lm=lm, adapter=programs.adapter())

    def extract(self, posting_id: uuid.UUID, text: str) -> JobExtraction:
        """Extracts one posting, due or not: callers ask `run.is_due` first.
        Sets up the model on every call, inside the calling thread: DSPy's
        model setting doesn't reach other threads, and run_extraction() calls
        this from several at once."""
        with self._context():
            return extract_posting(
                self.program,
                posting_id,
                text,
                model=self.model,
                prompt_version=self.prompt_version,
            )


def main() -> None:
    from jobfit.extract.tracing import start_tracing

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--every", type=int, default=300, help="seconds between rounds")
    parser.add_argument("--once", action="store_true", help="one round, then exit")
    parser.add_argument("--threads", type=int, default=4, help="postings sent at once")
    args = parser.parse_args()

    langfuse = start_tracing()
    while True:
        # Built again every round, so a newly optimized prompt is picked up.
        extractor = AutoExtractor()
        # Read every round: postings get annotated while this runs.
        annotated = read_annotated(langfuse)
        try:
            stats = run_extraction(extractor, annotated=annotated, threads=args.threads)
            print(
                f"{extractor.model}, prompt {extractor.prompt_version}: "
                f"extracted {stats.extracted}, failed {stats.failed}",
                flush=True,
            )
            for error in stats.errors:
                print(f"  - {error}", flush=True)
        except Exception as error:  # the worker keeps going; the next round retries
            print(f"Round failed: {type(error).__name__}: {error}", flush=True)
        langfuse.flush()
        if args.once:
            return
        time.sleep(args.every)


if __name__ == "__main__":
    main()
