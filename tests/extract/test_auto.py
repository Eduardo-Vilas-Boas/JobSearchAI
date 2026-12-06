"""AutoExtractor, the extractor of the job page, the worker and the command,
run in parallel: DSPy's model setting belongs to the thread that sets it, so
each extraction must set it in its own thread. Uses DSPy's own test model
(DummyLM) against the local Postgres: no real model is called.
"""

from __future__ import annotations

import json

import dspy
from dspy.utils import DummyLM

from jobfit.config import CompanyConfig
from jobfit.extract.auto import AutoExtractor
from jobfit.extract.program import ExtractJob
from jobfit.extract.run import run_extraction
from jobfit.ingest.guard import InjectionGuard
from jobfit.ingest.pipeline import run_ingest
from tests.fakes import FakeAnonymizer, FakeFetcher, fake_scanner, raw_posting

ACME = CompanyConfig(name="Acme", ats="greenhouse", board_token="acme")
ANSWER = {"extraction": json.dumps({"remote_policy": "hybrid"})}


def test_every_parallel_extraction_reaches_the_model(clean_db, monkeypatch):
    """A thread that doesn't set the model fails with "No LM is loaded"."""
    monkeypatch.setattr(
        "jobfit.extract.program.build_lm",
        lambda *args, **kwargs: DummyLM([ANSWER], adapter=dspy.JSONAdapter()),
    )
    # The plain program, not an optimized prompt from data/programs/.
    monkeypatch.setattr(
        "jobfit.extract.program.load_program", lambda model: dspy.Predict(ExtractJob)
    )
    run_ingest(
        [ACME],
        fetchers={
            "greenhouse": FakeFetcher(
                {
                    "acme": [
                        raw_posting(str(i), title=t)
                        for i, t in enumerate(["Cook", "Nurse", "Pilot"])
                    ]
                }
            )
        },
        anonymizer=FakeAnonymizer(),
        guard=InjectionGuard([fake_scanner("Scanner", flag_on="Ignore previous")]),
    )
    stats = run_extraction(AutoExtractor(), threads=3, annotated=set())
    assert (stats.extracted, stats.failed) == (3, 0), stats.errors
