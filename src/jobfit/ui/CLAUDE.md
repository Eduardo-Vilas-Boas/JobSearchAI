# Postings app

A Streamlit app for one user, on this machine only (http://localhost:8501). `app.py` routes to
the pages (register new ones there): `postings.py` (the table; only its empty state is tested),
`job.py` (`/job?id=`), `annotate.py` (`/annotate?id=`, needs the Langfuse keys).

- `docker compose up -d` serves it; without Docker, `uv run streamlit run src/jobfit/ui/app.py`.
- Code changes show on save, except in `jobfit.extract`: after changing it, run
  `docker compose restart extractor ui`. After changing the `ui` or `extract` dependency group
  or `Dockerfile.ui`, run `docker compose up -d` again to rebuild the image.
- The image installs only the `ui` and `extract` groups, no torch. Keep them in step with what
  the pages import, and import DSPy only inside functions.
- Posting text is untrusted. Escape it (`html.escape`) and show it as plain text, never as
  markup.
- `load_postings` is cached: call `load_postings.clear()` after changing a status. `load_job`
  is not cached, on purpose.
- The table's editor gets a new key after each save: its pending edits are keyed by row
  position and would land on other rows once the data reloads.
- `SCANNER_NAMES` in `data.py` must match `guard.default_scanners()`.
- The job page shows only the current model and prompt's extraction, since older ones may not
  fit the schema.
- The annotation page never calls a model. Its form starts from the annotation, otherwise the
  current extraction (user), otherwise blank; the start values stay in the session so a new
  extraction can't change the form mid-edit. Widget keys include the posting id. It is not an
  `st.form`, which only reruns on Save, so "Previous:" can show at each edit.
