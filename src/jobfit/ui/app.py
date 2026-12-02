"""Entry point of the Streamlit app: routes to its pages.

Run with: uv run streamlit run src/jobfit/ui/app.py

- postings.py: the table of stored postings (the default page, at /).
- job.py: one posting in full, at /job?id=<posting id>; opened in a new tab
  by clicking a title in the table. Hidden from the navigation menu.
- annotate.py: annotating one posting for the extraction dataset, at
  /annotate?id=<posting id>; linked from the job page.
"""

import streamlit as st

st.set_page_config(page_title="Job postings", layout="wide")
st.navigation(
    [
        st.Page("postings.py", title="Job postings", default=True),
        st.Page("job.py", title="Job", url_path="job"),
        st.Page("annotate.py", title="Annotate", url_path="annotate"),
    ],
    position="hidden",
).run()
