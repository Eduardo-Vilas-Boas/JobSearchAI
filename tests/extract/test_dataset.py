"""The annotated dataset: postings with the extraction expected for each.

Annotations live in a Langfuse dataset and load as DSPy examples: the posting
is the question, its expected extraction the answer.

Postings of one company share a template, so a company is never in two splits.
"""

from __future__ import annotations

import subprocess
import sys
from collections import defaultdict

import pytest

from jobfit.extract.dataset import assign_splits, load_examples, save_annotation
from jobfit.extract.schema import JobExtraction
from tests.fakes import FakeLangfuse

# 20 companies with 1 to 5 postings each.
COMPANY_OF = {f"job-{c}-{i}": f"company-{c}" for c in range(20) for i in range(1 + c % 5)}


@pytest.fixture
def client() -> FakeLangfuse:
    return FakeLangfuse()


def test_importing_it_loads_no_dspy():
    """So the app's pages that only read or save annotations load without DSPy. A fresh
    process, since other tests have loaded DSPy into this one."""
    check = "import sys, jobfit.extract.dataset; sys.exit('dspy' in sys.modules)"
    subprocess.run([sys.executable, "-c", check], check=True)  # noqa: S603 (fixed command)


def _extraction(**fields) -> JobExtraction:
    return JobExtraction.model_validate(fields)


def test_saved_annotation_loads_as_a_question_and_answer(client):
    expected = _extraction(
        remote_policy="hybrid",
        languages=[{"language": "German", "level": "plus"}],
        employment_type=["full_time", "part_time"],
        hard_skills=["Python", "PyTorch"],
    )
    save_annotation(
        client, posting_id="p1", posting="We build ML.", extraction=expected, split="test"
    )
    [example] = load_examples(client, split="test")
    assert example.inputs().toDict() == {"posting": "We build ML."}
    assert example.extraction == expected


def test_annotating_a_posting_again_replaces_its_annotation(client):
    for policy in ["onsite", "hybrid"]:
        expected = _extraction(remote_policy=policy)
        save_annotation(
            client, posting_id="p1", posting="We build ML.", extraction=expected, split="test"
        )
    [example] = load_examples(client, split="test")
    assert example.extraction.remote_policy == "hybrid"


def test_only_the_requested_split_is_loaded(client):
    save_annotation(
        client, posting_id="p1", posting="Train me", extraction=_extraction(), split="train"
    )
    save_annotation(
        client, posting_id="p2", posting="Test me", extraction=_extraction(), split="test"
    )
    assert [example.posting for example in load_examples(client, split="test")] == ["Test me"]


def test_every_posting_gets_exactly_one_split_and_none_is_empty():
    splits = assign_splits(COMPANY_OF)
    assert set(splits) == set(COMPANY_OF)
    assert set(splits.values()) == {"train", "validation", "test"}


def test_no_company_is_in_two_splits():
    splits_of_company = defaultdict(set)
    for posting_id, split in assign_splits(COMPANY_OF).items():
        splits_of_company[COMPANY_OF[posting_id]].add(split)
    assert all(len(splits) == 1 for splits in splits_of_company.values())


def test_same_postings_always_split_the_same_way():
    """The test set must not change because rows came back in another order."""
    reordered = dict(reversed(COMPANY_OF.items()))
    assert assign_splits(COMPANY_OF) == assign_splits(reordered)
