# Postings app

A Streamlit app for one user, on this machine only (http://localhost:8501).

- `app.py`: the entry point. It only sets the page layout and routes to the pages
  with `st.navigation`; register a new page there. The menu is hidden, so pages are reached
  by links.
- `postings.py` (at `/`): one table of stored postings, duplicates hidden, with the job status
  (edited in the table, saved at once), posted / last seen / closed dates, per-check guard
  scores, the verdict and which checks flagged it. Filters for status, verdict and posting
  date. Clicking a title opens the job page in a new tab.
- `job.py` (at `/job?id=<posting id>`): the posting's details, editable status, dates, guard
  verdict, other stored copies, and its stored text.
- `annotate.py` (at `/annotate?id=<posting id>`): the form for annotating a posting for the
  extraction dataset. Linked from the job page, for postings that get extracted (not
  quarantined, not a duplicate). Needs the Langfuse keys. Tested in `tests/ui/test_annotate.py`
  with Streamlit's AppTest.
- `data.py`: queries and display helpers for the postings and job pages.

## Running it

`docker compose up -d` serves it. `src/` and `config/` are mounted into the container and
Streamlit re-runs on save, so code changes show at once. After changing the `ui` dependency
group or `Dockerfile.ui`, run `docker compose up -d` again: it rebuilds the image
(`pull_policy: build`).
Without Docker: `uv run streamlit run src/jobfit/ui/app.py`.

The image installs only the `ui` dependency group in `pyproject.toml`: no torch, DSPy or
models. Keep that group in step with what the pages import, and don't import modules that need
more (`jobfit.ingest.guard`, `jobfit.extract.program`). `jobfit.extract.dataset` and
`jobfit.extract.schema` are safe.

## Things to know

- Posting text is untrusted. Escape it (`html.escape`) and show it as plain text, never as
  markup.
- `load_postings` is cached. Call `load_postings.clear()` after changing a status, or the table
  shows the old one. `load_job` is not cached, on purpose.
- The table's editor gets a new key after each save, because its pending edits are keyed by row
  position and would land on other rows once the data reloads.
- Streamlit's table can't catch double-clicks or serve `/job/<id>` paths, so the title is a link
  column whose URL carries the title for display (`data.job_page_link`).
- `SCANNER_NAMES` in `data.py` must match `guard.default_scanners()`.
- The annotation form starts from the posting's annotation, otherwise from the latest extraction
  of its current text stored by `jobfit.extract.run` (any model), otherwise blank. The page
  never calls a model. Those start values are kept in the session (so a new extraction can't
  change the form mid-edit) and dropped on save. The help texts are the schema's field
  descriptions, so change them in `jobfit/extract/schema.py`. A change there also changes the
  prompt.
- Widget keys in the annotation form include the posting id, so each posting gets its own form.

The other pages have no tests.
