"""Accuracy of each model on an annotated split:

    uv run python -m jobfit.extract.evaluate [--split validation|test]
        [--version 2027-01-31T12:00:00+00:00]

Models and prompts are chosen on the validation split. The test split is for
the final number: looking at it to choose anything makes that number
optimistic. `--version` loads the dataset as it was at that time.
"""

from __future__ import annotations

import argparse
from datetime import datetime

import dspy

from jobfit.extract import program as programs
from jobfit.extract.dataset import load_examples
from jobfit.extract.metric import extraction_metric
from jobfit.extract.schema import FIELDS
from jobfit.extract.tracing import start_tracing


def evaluate(model: str, examples: list[dspy.Example]) -> tuple[dict[str, float], int]:
    """Each field's average score, and how many postings failed. A failed
    posting scores 0 on every field; leaving it out would reward failing on
    the hard ones."""
    run = dspy.Evaluate(
        devset=examples,
        metric=extraction_metric,
        num_threads=4,
        max_errors=len(examples) + 1,  # count failures, don't stop at them
    )
    with dspy.context(lm=programs.build_lm(programs.MODELS[model]), adapter=programs.adapter()):
        results = run(programs.load_program(model)).results
    # DSPy gives a failed posting the bare score 0.0 instead of the metric's.
    scored = [score for _, _, score in results if isinstance(score, dspy.Prediction)]
    averages = {
        field: sum(score.objective_scores[field] for score in scored) / len(results)
        for field in FIELDS
    }
    return averages, len(results) - len(scored)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=["validation", "test"], default="validation")
    parser.add_argument("--version", type=datetime.fromisoformat, help="with a time zone")
    args = parser.parse_args()
    if args.version and args.version.tzinfo is None:
        parser.error("--version needs a time zone, e.g. 2027-01-31T12:00:00+00:00")

    langfuse = start_tracing()
    examples = load_examples(langfuse, split=args.split, version=args.version)
    if not examples:
        raise SystemExit(f"No annotated postings in the {args.split} split.")
    results = {model: evaluate(model, examples) for model in programs.MODELS}
    langfuse.flush()

    print(f"\n{args.split} split, {len(examples)} postings")
    print(f"{'':22}" + "".join(f"{model:>10}" for model in results))
    for field in FIELDS:
        row = "".join(f"{averages[field]:>10.1%}" for averages, _ in results.values())
        print(f"{field:22}{row}")
    totals = (sum(averages.values()) / len(FIELDS) for averages, _ in results.values())
    print(f"{'average':22}" + "".join(f"{total:>10.1%}" for total in totals))
    print(f"{'failed postings':22}" + "".join(f"{failed:>10}" for _, failed in results.values()))


if __name__ == "__main__":
    main()
