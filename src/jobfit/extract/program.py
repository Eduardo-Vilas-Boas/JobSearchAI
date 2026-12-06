"""The DSPy program that extracts a posting, and the models it runs on.

Each model has its own optimized prompt, written by `optimize.py` to
data/programs/ (gitignored) and stored in Langfuse. Until one exists, the
instructions below are the prompt.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import dspy

from jobfit.config import REPO_ROOT
from jobfit.extract.schema import JobExtraction

MODELS = {
    "haiku": "anthropic/claude-haiku-5-5",
    "gemini": "gemini/gemini-3.5-flash-lite",
}
# The environment variable holding each provider's API key, by the provider
# part of a model's name.
API_KEYS = {"anthropic": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}
# Rewrites the prompts of both models during optimization.
PROMPT_WRITER = "anthropic/claude-opus-5-5"
PROGRAMS_DIR = REPO_ROOT / "data" / "programs"


class ExtractJob(dspy.Signature):
    """Extract the details of a job posting, in whatever language it is written.

    Use only what the posting states; leave anything it doesn't state at its
    default. For every field you fill in, copy into `evidence` the exact words
    from the posting that support it, one entry per place in the posting that
    states it."""

    posting: str = dspy.InputField(desc="The posting's title and text.")
    extraction: JobExtraction = dspy.OutputField()


def build_lm(model: str, *, cache: bool = True) -> dspy.LM:
    """`model` is a full name, e.g. MODELS["haiku"]. The API key comes from
    the environment. No temperature: the Claude models here reject it."""
    return dspy.LM(model, max_tokens=16_000, cache=cache)


def adapter() -> dspy.Adapter:
    """Sends the schema to the provider, which enforces it. DSPy's default
    adapter doesn't, and makes a second call when an answer doesn't parse."""
    return dspy.JSONAdapter()


def program_path(model: str) -> Path:
    return PROGRAMS_DIR / f"{model}.json"


def load_program(model: str) -> dspy.Predict:
    """With the model's optimized prompt, if there is one."""
    program = dspy.Predict(ExtractJob)
    if program_path(model).exists():
        program.load(program_path(model))
    return program


def prompt_version(program: dspy.Predict) -> str:
    """Changes when the instructions, the examples in the prompt or the schema
    change. Stored with every extraction."""
    content = json.dumps(
        [
            program.signature.instructions,
            [dict(demo) for demo in program.demos],
            JobExtraction.model_json_schema(),
        ],
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(content.encode()).hexdigest()[:12]
