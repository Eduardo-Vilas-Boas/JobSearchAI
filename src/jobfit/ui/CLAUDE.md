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
  verdict, other stored copies, the extracted fields, and its stored text with each field's
  evidence highlighted in that field's colour. The text is hidden behind a toggle that shows it beside the
  fields; with no extraction the text is always shown.
  The fields are the annotation if there is one; otherwise the page extracts the posting
  with `jobfit.extract.auto` (Haiku) if `run.is_due` says so, and shows the current model and
  prompt's extraction only (older versions may not fit the schema). If the annotations can't
  be read (no Langfuse keys, Langfuse down), it warns and extracts nothing. Tested in
  `tests/ui/test_job.py` with `tests.fakes.FakeExtractor`.
- `annotate.py` (at `/annotate?id=<posting id>`): the form for annotating a posting for the
  extraction dataset. Linked from the job page, for postings that get extracted (not
  quarantined, not a duplicate). Needs the Langfuse keys. Tested in `tests/ui/test_annotate.py`
  with Streamlit's AppTest.
- `data.py`: queries and display helpers for the postings and job pages, and the current
  extractor (`current_extractor`) and its stored extraction (`stored_extraction`), used by the
  job and annotation pages.
- `details.py`: the extracted fields as display rows, with one colour per field.
- `evidence.py`: finds each evidence quote in the text (ignoring case, spacing and bullets; a
  quote with "…" or "..." is looked for in parts) and marks it; quotes not found are listed
  under their field. Tested in `tests/ui/test_evidence.py`.

## Running it

`docker compose up -d` serves it. `src/` and `config/` are mounted into the container and
Streamlit re-runs on save, so code changes show at once in the app. The `extractor` worker
is a long-running process that doesn't reload code: after changing `jobfit.extract`, run
`docker compose restart extractor`. After changing the `ui` or `extract` dependency group or
`Dockerfile.ui`, run `docker compose up -d` again: it rebuilds the image
(`pull_policy: build`).
Without Docker: `uv run streamlit run src/jobfit/ui/app.py`.

The image installs the `ui` and `extract` dependency groups in `pyproject.toml`: DSPy, but no
torch or guard models. Keep them in step with what the pages import, and don't import
`jobfit.ingest.guard`. The same image runs the `extractor` service (the worker in
`jobfit.extract.auto`). To extract, the job page needs the API key of the current model's
provider (`API_KEYS` in `jobfit/extract/program.py`: `ANTHROPIC_API_KEY` or `GEMINI_API_KEY`;
Compose passes both). `data/programs/` is mounted so it uses the same optimized prompt as the
commands. It imports DSPy only inside functions, so the other pages load without it.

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
- The annotation form starts from the posting's annotation, otherwise from the current model
  and prompt's extraction of its current text (`data.stored_extraction`), otherwise blank,
  evidence included (below each field, one text box per quote, "+" adds one, "−" removes it): the annotator
  corrects the quotes too, and they are saved with the annotation. A field whose value differs
  from its start value shows "Previous: <start value>" above its widget, then "Current:"
  (not on a blank form). It is not an `st.form`, which can't hold the evidence buttons and
  only reruns on Save; so each edit reruns the page. If saving to Langfuse fails, it says "Not saved" and keeps the
  form. The annotation page never calls a model. Those start values are kept in the session
  (so a new extraction can't change the form mid-edit) and dropped on save. The help texts
  are the schema's field descriptions, so change them in `jobfit/extract/schema.py`. A change
  there also changes the prompt.
- Widget keys in the annotation form include the posting id, so each posting gets its own form.

The postings page has no tests.
