"""The annotated dataset, kept in Langfuse: postings with the extraction
expected for each, and the split each belongs to.

Langfuse versions the dataset on every change: passing a past time as
`version` loads it as it was then, which is how a test set is frozen.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from langfuse.api import NotFoundError

from jobfit.extract.schema import JobExtraction

if TYPE_CHECKING:
    import dspy

DATASET_NAME = "job-extraction"

Split = Literal["train", "validation", "test"]


def assign_splits(company_of: Mapping[str, str]) -> dict[str, Split]:
    """The split of each posting, given its company: 1 in 4 companies is train,
    1 in 4 validation, the rest test. Postings of one company share a template,
    so a company is never in two splits. Depends on the company's name alone,
    so adding postings never moves the others."""
    splits: dict[str, Split] = {}
    for posting_id, company in company_of.items():
        # A hash, so the name always gives the same number from 0 to 3.
        digest = hashlib.sha256(company.strip().casefold().encode()).digest()
        bucket = int.from_bytes(digest[:8]) % 4
        if bucket == 0:
            splits[posting_id] = "train"
        elif bucket == 1:
            splits[posting_id] = "validation"
        else:
            splits[posting_id] = "test"
    return splits


def save_annotation(
    client: Any,
    *,
    posting_id: str,
    posting: str,
    extraction: JobExtraction,
    split: Split,
) -> None:
    """`client` is a langfuse.Langfuse. Annotating a posting again replaces
    its annotation. The evidence is saved too, for the job page; scoring
    ignores it."""
    client.create_dataset(name=DATASET_NAME)  # does nothing if it exists
    client.create_dataset_item(
        dataset_name=DATASET_NAME,
        id=posting_id,
        input={"posting": posting},
        expected_output=extraction.model_dump(mode="json"),
        metadata={"split": split},
    )


def load_annotations(client: Any) -> dict[str, JobExtraction]:
    """Every annotation, by posting id. Empty before the first one is saved."""
    try:
        items = client.get_dataset(DATASET_NAME).items
    except NotFoundError:
        return {}
    return {item.id: JobExtraction.model_validate(item.expected_output) for item in items}


def load_examples(
    client: Any, *, split: Split, version: datetime | None = None
) -> list[dspy.Example]:
    # Imported here so the annotation page, which only saves, doesn't need DSPy.
    import dspy

    return [
        dspy.Example(
            posting=item.input["posting"],
            extraction=JobExtraction.model_validate(item.expected_output),
        ).with_inputs("posting")
        for item in client.get_dataset(DATASET_NAME, version=version).items
        if item.metadata["split"] == split
    ]
