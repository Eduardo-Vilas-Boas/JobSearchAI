"""Writes a model's prompt with DSPy's GEPA optimizer:

    uv run python -m jobfit.extract.optimize --model haiku|gemini [--effort light]

Claude Opus 5.5 rewrites the instructions (GEPA) from the metric's feedback on the train split
and keeps what scores best on the validation split. The result goes to
data/programs/ and, as a new prompt version, to Langfuse. Makes many model
calls: --effort sets how many.
"""

from __future__ import annotations

import argparse

import dspy

from jobfit.extract import program as programs
from jobfit.extract.dataset import load_examples
from jobfit.extract.metric import extraction_metric
from jobfit.extract.tracing import start_tracing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", choices=programs.MODELS, required=True)
    parser.add_argument("--effort", choices=["light", "medium", "heavy"], default="light")
    args = parser.parse_args()

    langfuse = start_tracing()
    train = load_examples(langfuse, split="train")
    validation = load_examples(langfuse, split="validation")
    if not train or not validation:
        raise SystemExit("The train and validation splits both need annotated postings.")

    lm = programs.build_lm(programs.MODELS[args.model])
    optimizer = dspy.GEPA(
        metric=extraction_metric,
        auto=args.effort,
        reflection_lm=programs.build_lm(programs.PROMPT_WRITER),
        num_threads=4,
    )
    with dspy.context(lm=lm, adapter=programs.adapter()):
        optimized = optimizer.compile(
            programs.load_program(args.model), trainset=train, valset=validation
        )

    path = programs.program_path(args.model)
    path.parent.mkdir(parents=True, exist_ok=True)
    optimized.save(path)
    langfuse.create_prompt(name=f"job-extraction-{args.model}", prompt=path.read_text())
    langfuse.flush()
    assert isinstance(optimized, dspy.Predict)  # GEPA returns a copy of the Predict it was given
    print(f"Saved {path} (prompt version {programs.prompt_version(optimized)})")


if __name__ == "__main__":
    main()
