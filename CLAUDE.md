# CLAUDE.md

Job-fit ranking for the Swiss AI job market: ingestion (`jobfit.ingest`), extraction
(`jobfit.extract`), Streamlit app (`jobfit.ui`). Rules marked (user) are the user's decisions:
ask before changing them.

## Commands

```
docker compose up -d                                # Postgres, app (:8501), extractor (paid model calls)
uv run alembic upgrade head
uv run python -m jobfit.ingest.cli                  # fetch new postings
uv run python -m jobfit.ingest.reprocess --dry-run  # after a guard, parser or cleaning change
uv run python -m jobfit.ingest.capture.server       # for the Chrome extension in extension/
uv run pytest                                       # needs Postgres; one run at a time (shared test database)
uv run pytest -m live                               # real ATS boards; the only test that sees a format change
```

Pre-commit runs all checks and tests. `.env.example` lists the settings.

## Rules

- Never commit or push: the user does. Say what's ready for review.
- One behaviour per commit, under ~300 changed lines (pre-commit refuses over 400); if it grows
  past that, stop and propose a split.
- Prefer existing code, the standard library or an installed dependency over new code.
- Never publish anything from `data/` (real postings' text); only results, in `docs/`.
- Publish ports on `127.0.0.1` only.

## Ingestion

fetch → normalize → anonymize → guard → dedup → store. No LLM. Only fetch and store touch the
network or the DB. Postings in any language are normal postings.

- Greenhouse's `content` is double HTML-escaped: keep `html.unescape()` in `html_to_text`.
- Add a company to `config/companies.yaml` only after its board endpoint returns 200.
- Anonymize runs before the guard and redacts only emails and phone numbers: no name detection.
- Guard (user): one classifier, default threshold, no tuning; no second model or custom
  detector. Its check stays named "PromptInjection" whichever model backs it. After a model
  change, re-score the adversarial fixtures and record it in `docs/`.
- Dedup: the same role in another or an extra city is not a duplicate (user). Keep the title
  gate, `MinHash`'s default seed and the `first_seen` ordering.
- Only the user sets `status`; the pipeline only sets `last_seen` and `closed_at`.
- Reprocess starts from `raw_payload`, never the stored text (the guard already stripped it,
  so an attack would pass), and never re-runs dedup (user).
- LinkedIn captures: class names are hashed, so parse by structure. Real pages hold the user's
  profile: keep them in `data/` and the local DB; committed fixtures are hand-written.

## Tests

- Tests first (user): write them, show them failing, then stop. Implement only after the user
  approves them; if not approved, refine them and stop again.
- Test behaviour, not implementation or libraries, once, at the lowest level possible. Check
  first that no existing test covers it. Shared fakes go in `tests/fakes.py`.
- Measure coverage with `--cov=src/jobfit`, not `--cov=jobfit`, which misses the Streamlit
  pages. CI fails pull requests that test under 80% of changed lines (diff-cover).
- `/mutation-check <module>` finds weak and duplicate tests; slow, by hand only.

## Development log

`docs/NNNN-short-slug.md`: one entry per branch or AI/data task, so the user can explain the
project later. Draft it, unasked, when the branch is ready to merge; the user reviews it.

- Never edit or renumber a committed entry; a new one revises it ("revises 0003, topic 2").
- One section per topic, with what applies: Intention, Spec changes (behaviour, not files),
  Findings (numbers, uncertainty, what failed), Decisions (why; mark the user's), Open questions.
- Plain language for a non-specialist. Don't overclaim.
