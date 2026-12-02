"""Langfuse: traces of every DSPy call, and the annotated dataset's client."""

from __future__ import annotations

from dotenv import load_dotenv
from langfuse import Langfuse, get_client
from openinference.instrumentation.dspy import DSPyInstrumentor

from jobfit.config import REPO_ROOT


def start_tracing() -> Langfuse:
    """Loads the API keys from .env into the environment, where DSPy and
    Langfuse read them. Called by the commands only, never on import, so tests
    don't pick up real keys. Call flush() on the client before exiting."""
    load_dotenv(REPO_ROOT / ".env")
    client = get_client()
    DSPyInstrumentor().instrument()
    return client
