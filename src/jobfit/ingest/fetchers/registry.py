from __future__ import annotations

from collections.abc import Callable

from jobfit.ingest.fetchers.base import Fetcher, RawPosting
from jobfit.ingest.fetchers.greenhouse import GreenhouseFetcher
from jobfit.ingest.fetchers.lever import LeverFetcher

FETCHERS: dict[str, type[Fetcher]] = {
    "greenhouse": GreenhouseFetcher,
    "lever": LeverFetcher,
}

# Reads one job as the ATS's API returned it (and raw_payload keeps it), given
# the company it belongs to.
PARSERS: dict[str, Callable[[dict, str], RawPosting]] = {
    "greenhouse": GreenhouseFetcher.parse,
    "lever": LeverFetcher.parse,
}


def get_fetcher(ats: str) -> Fetcher:
    try:
        return FETCHERS[ats]()
    except KeyError:
        raise ValueError(f"No fetcher registered for ATS type '{ats}'") from None
