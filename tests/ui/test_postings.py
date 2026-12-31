"""The postings page. Runs the real page (Streamlit's AppTest) against the
local Postgres.
"""

from __future__ import annotations

import streamlit as st
from streamlit.testing.v1 import AppTest

from jobfit.config import REPO_ROOT

PAGE = REPO_ROOT / "src" / "jobfit" / "ui" / "postings.py"


def test_with_nothing_stored_yet_the_page_says_how_to_fetch_postings(clean_db):
    st.cache_data.clear()  # another test may have filled it

    page = AppTest.from_file(PAGE, default_timeout=20).run()

    assert not page.exception
    (warning,) = page.warning
    assert "jobfit.ingest.cli" in warning.value
