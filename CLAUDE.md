# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

The first two sections of a larger project: a job-fit ranking system for the Swiss AI job
market. Sections not yet built: ranking, agents, AWS deployment. The reasoning behind
decisions is in `docs/`.

Ingestion (`jobfit.ingest`) is deliberately agent-free and LLM-free: a plain, testable
pipeline that fetches job postings, cleans them, and stores them in Postgres. Postings in any
language are normal postings. Extraction (`jobfit.extract`) reads the stored postings with an
LLM; its notes are in `src/jobfit/extract/CLAUDE.md`.

## Commands

Setup:
```
uv sync                    # installs deps into .venv (Python 3.12, pinned via .python-version)
docker compose up -d       # starts local Postgres+pgvector, the postings app and its worker
uv run alembic upgrade head
uv run pre-commit install  # git hook: ruff + the full test suite before every commit
```

Run the ingestion pipeline end to end (fetches from live ATS APIs):
```
uv run python -m jobfit.ingest.cli
```

Capture server for the Chrome extension (`extension/`, loaded unpacked from
chrome://extensions with Developer mode on), on http://127.0.0.1:8765:
```
uv run python -m jobfit.ingest.capture.server
```

Postings app (`src/jobfit/ui/`, Streamlit): browse stored postings, set job statuses, see each
posting's extracted fields, annotate postings for extraction.
`docker compose up -d` serves it at http://localhost:8501 and starts the `extractor` worker,
which extracts new postings with Haiku in the background (`docker compose logs -f extractor`;
`docker compose stop extractor` pauses it, and its model calls); its notes are in
`src/jobfit/ui/CLAUDE.md`.

Re-running the CLI skips postings already stored. After a guard, parser or cleaning change,
update them without fetching:
```
uv run python -m jobfit.ingest.reprocess --dry-run            # report changes, write nothing
uv run python -m jobfit.ingest.reprocess --stale              # only other models/checks' verdicts
uv run python -m jobfit.ingest.reprocess --company "Scandit"  # one company
```
`--stale` only notices a changed model or set of checks; after a parser or code change,
reprocess everything.

All of `data/` is gitignored and never published: it can hold real postings' text, which
isn't ours to publish. Only results are disclosed, in `docs/`.

Tests:
```
uv run pytest tests/                                    # full suite
uv run pytest tests/ingest/test_anonymize.py -v          # one module
uv run pytest tests/ingest/test_anonymize.py::test_redacts_email -v  # one test
uv run pytest -m live                                   # live ATS smoke tests (network)
```
`tests/ingest/test_pipeline.py` is an integration test and needs the local Postgres running
(`docker compose up -d`). Tests run against a separate `_test` database in the same
container, created and migrated automatically by `tests/conftest.py`, so the suite never
touches data the CLI ingested.

Tests check behaviour, not implementation details or library behaviour. Pipeline tests pass
fake fetchers (`run_ingest(fetchers=...)`) that return `RawPosting`s directly, so they don't
depend on ATS URLs or JSON formats. Shared fakes live in `tests/fakes.py`; don't import
helpers from other test modules. ATS formats are covered twice: `test_fetchers.py` maps
recorded responses (`tests/fixtures/`) through an `httpx.MockTransport` client and asserts
values copied by hand, and `test_fetchers_live.py` (marker `live`, deselected by default)
checks one real board per ATS. Only the live test notices an ATS changing its format.
Guard tests come in two kinds: `test_guard_unit.py` checks the guard's own logic with fake
scanners (fast, no models); `test_guard.py` runs the real model on hand-written fixtures
(`tests/fixtures/adversarial_postings.json`), so it's slower. It tests the guard's own code
(the model's attack class is read correctly, chunking past 512 tokens, the hidden-character
check, no false alarms on clean postings), not how many attacks the model catches: that is a
measurement of the model, which nothing in this repo can fix without tuning, so it's
recorded in `docs/` instead. After a model change, re-score all the adversarial fixtures and
record the result in a new `docs/` entry. `test_anonymize.py` runs the real Presidio recognizers. Duplicate detection is tested
through the pipeline (`test_pipeline.py`, postings built from one shared company template)
and `test_locations.py`.

Lint/format: `uv run ruff check .` / `uv run ruff format .`. A `PostToolUse` hook
(`.claude/settings.json`) also auto-runs ruff via `uvx` after every `Write`/`Edit`
on a `.py` file — if a diff looks reformatted beyond what you changed, that's why — then
type-checks that file with ty (`uv run ty check`) and reports its errors back to fix.
`.pre-commit-config.yaml` runs `gitleaks` (API keys in the staged diff; rules in
`.gitleaks.toml`), `ruff check`, `ruff format --check`, `ty check` on the whole
repo, `lint-imports` (the layer rules in `[tool.importlinter]`: the UI never imports the guard
or torch, ingestion never imports `jobfit.extract` or an LLM library), `deptry` (every import
declared in `pyproject.toml`, every dependency used) and the full test suite
(live tests excluded) before every commit, and aborts the commit if any fails. The test hook
starts Postgres itself (only that service), so Docker must be running to commit. `alembic/versions/` is excluded from ruff (generated code).

Migrations: `uv run alembic revision --autogenerate -m "..."` then `uv run alembic upgrade head`.

Database URL comes from `JOBFIT_DATABASE_URL` in `.env` (see `jobfit.config.Settings`,
`pydantic-settings` with `env_prefix="JOBFIT_"`). `.env.example` lists every variable; the
API keys are read from the environment by DSPy and Langfuse, not through `Settings`, which
ignores `.env` keys it doesn't know. Inside Docker Compose the UI reaches
Postgres as `postgres:5432` instead. Postgres and the app publish on `127.0.0.1` only; the worker
publishes no port.

## Architecture

Pipeline shape, in `jobfit.ingest.pipeline.run_ingest`: **fetch → normalize → anonymize →
guard → dedup → store**, one company at a time, driven by `config/companies.yaml`. Every
stage is a pure function operating on plain data (no DB, no network) except the fetchers and
the store calls — that's what keeps the test suite fast and fixture-based.

**Anonymize** (`jobfit.ingest.anonymize`): PII redaction with Microsoft Presidio's pattern
recognizers for email addresses and phone numbers only (`<EMAIL_ADDRESS>`,
`<PHONE_NUMBER>`). No name detection (NER): the PII that matters in a posting is a
recruiter's contact details, and NER misread place and company names ("Geneva", "Sonar") as
people. The recognizers are called directly, not through Presidio's `AnalyzerEngine`, which
would load a spaCy model they don't need. Phone numbers use `PHONE_REGIONS` (Switzerland and
the main European countries; Presidio's default list lacks Switzerland). It only redacts and
never quarantines: a PII hit isn't an attack. It runs before the guard, so neither the guard
nor any LLM step sees the original PII. Whether PII was found is not recorded yet.

**Normalize** (`jobfit.ingest.normalize`): HTML to text with BeautifulSoup, plus a language
tag per posting (stored as data; nothing is filtered on it).

**Fetchers** (`jobfit.ingest.fetchers`): one class per ATS type (`greenhouse.py`, `lever.py`),
selected at runtime via `registry.get_fetcher(ats)`. Both hit the ATS's *public, unauthenticated
job-board API* — the same endpoint the company embeds on its own careers page — not the
authenticated internal recruiting API, and not a third-party scraper library; neither Greenhouse
nor Lever ships an official SDK for this, so these are thin `httpx` clients written against the
real response shapes (recorded as fixtures in `tests/fixtures/`). Gotcha: Greenhouse's `content`
field is **double HTML-escaped** (literal `&lt;p&gt;` text, not a real tag) — `normalize.html_to_text`
calls `html.unescape()` before parsing to handle this; don't remove that without checking.
Lever splits a posting into `description` (often just the company intro), `lists`
(responsibilities, requirements) and `additional`; `lever._description_html` joins all three
in page order, since the role is mostly in the last two.

Only add a company to `config/companies.yaml` after confirming its board endpoint actually
returns 200 — every current entry was verified live before being committed, not guessed. A
board can return 200 with no postings (Squirro and DFINITY did on 2026-11-22).

**Captures** (`jobfit.ingest.capture`): for sites with no public board API, LinkedIn first.
The extension is a side panel (toolbar icon opens it): it sends the active tab's rendered
HTML and URL to the capture server, shows every field parsed (full description text, job id,
whether it's already stored), and re-reads when the tab switches or its URL changes. All parsing
is in Python (`capture/linkedin.py`), so a LinkedIn markup change is a Python fix and stored
pages can be re-parsed. LinkedIn's class names are hashed and unstable, so the parser uses
structure instead: `currentJobId` or `/jobs/view/<id>` for the id, the `/jobs/view/` link
for the title, the `/company/` link before it, the "·" line after it (location, relative
date anchored at capture time via `dateparser`), the first `expandable-text-box` after it for
the description. `pipeline.ingest_capture` runs the same anonymize → guard → dedup → store
steps as fetched postings and applies the blocklist, but never marks anything closed (no
board to vanish from). The whole page is kept in `raw_payload` (it holds the logged-in user's
own name and profile; local DB only). The server accepts only `chrome-extension://` origins,
since any open website can reach localhost. `/previews` parses without storing; `/captures`
stores. Real captured pages for the local-only test live in `data/html_samples/linkedin/`;
the committed fixture `tests/fixtures/linkedin_job_search.html` is hand-written with the
real structure and made-up text.

**Blocked companies**: `blocked_companies` in `config/companies.yaml` lists consultancies
and agencies whose postings are skipped before any processing and never stored (counted in
`RunStats.blocked`). Matched against each posting's own `company` field, ignoring case and
spacing. It only matters for boards that list several companies' jobs; the current ATS
boards list only their own.

**Dedup** (`jobfit.ingest.dedup`) only compares postings of the same company (`company_id`,
so the same company on two ATSs is one company). Two layers:
- Exact: `content_hash(title, company, location)`. Title+company alone collapses genuinely
  different open reqs (same role title posted separately per city) into one — location is
  part of the key for that reason.
- Near-dup: MinHash over word shingles of the posting *with its company's boilerplate
  removed*, gated by title-word-overlap and location-non-conflict. Boilerplate
  (`boilerplate_lines`) is every line found in postings for at least 3 distinct titles and
  20% of the company's titles, learned each run from the company's stored and new postings;
  below 5 distinct titles nothing is stripped. Counting per distinct title, not per posting,
  keeps a role posted in many cities from looking like boilerplate. A posting with fewer
  than 20 words left after stripping is never a near-dup (only an exact one). Signatures are
  computed per run, not stored, since they depend on the company's current postings.
- Locations (`jobfit.ingest.locations`) are compared as sets of places: each `,;/|` piece is
  looked up in `geonamescache` (Zurich = Zürich; an ambiguous name goes to its most populous
  city), country and US-state names/codes are dropped as qualifiers, "Remote ..." is its own
  place, unrecognised text is kept as text. Two postings can only be duplicates if both
  locations name the same set of places; a missing location matches only another missing
  one. The user's rule: the same
  role in another city, or in an extra city, can be a different team, so it's kept.
- The title gate still matters for companies with too few postings to learn a template
  from: without it, different roles can share 90%+ of their text through boilerplate.
- `MinHash` (datasketch) is constructed with its **fixed default seed (1)**, not a random one.
  Don't pass a custom seed without re-checking this.

**Guard** (`jobfit.ingest.guard`) is off-the-shelf models with their default decisions: no
threshold tuning, by the user's decision (there are no real attacked postings to tune on). It
doesn't use the LLM Guard library (no longer maintained); models run directly with
`transformers`. Two checks run in order, each one's output text feeding the next:
- `InvisibleText`: strips Unicode format/private-use/unassigned characters (zero-width
  spaces, tag characters) and flags the posting if it found any. A short port of LLM Guard's
  scanner of the same name (MIT), kept as a flag by the user's decision.
- `PromptInjection`: one Hugging Face classifier, `PROMPT_INJECTION_MODEL` pinned to
  `PROMPT_INJECTION_REVISION` (a repo commit, so upstream updates can't change behaviour
  silently). Currently Meta's `meta-llama/Llama-Prompt-Guard-2-86M` (multilingual), which
  replaced `protectai/deberta-v3-base-prompt-injection-v2` (mainly English). Its config
  names the classes only `LABEL_0`/`LABEL_1`; class 1 is the attack class, checked by
  running the model. Flagged when the attack probability is above 0.5 (the model's own top
  label). Text is split into overlapping 512-token chunks (the model's limit) and the
  highest score counts. The check keeps the name "PromptInjection" whichever model backs
  it, so stored scores stay comparable.

The model repo is gated: downloading it needs a Hugging Face token from an account that
accepted Meta's license. `HF_TOKEN` in `.env` (read by `Settings.hf_token`, no `JOBFIT_`
prefix) or `hf auth login`; in CI, the `HF_TOKEN` repository secret. Don't add a second
model or a custom detector without asking: the user chose one classifier, and kept Prompt
Guard 2 although it caught fewer of the hand-written fixtures than ProtectAI's (3/8 vs
5/8), trusting Meta's larger benchmark until there's real data to evaluate on.

A posting is quarantined (`Posting.is_quarantined`) if any check flags it; per-check scores
are kept in the `guard_results` table (one row per posting per check) for the review page.
Quarantined postings are stored, not discarded, so a human can review and release them later.

Known, measured gaps (details in `docs/0001`):
- A short attack inside a long chunk is diluted: one attack sentence scored 1.0 alone and
  ~0.00001 inside a 512-token chunk. Smaller chunks catch more but raise false alarms
  (line by line flagged 14 of 135 clean real postings, 512 tokens flagged none).
- Prompt Guard 2 misses 5 of the 8 adversarial fixtures: the French and German overrides
  (in its stated scope, so real misses; it catches the French one lowercased), and "this is
  a test" framing, exfiltration via a summary request and the scoring override (no explicit
  "ignore previous instructions", outside the scope Meta states for it). Details in
  `docs/0006`. It catches the French one lowercased, so capital
  letters seem to lower its score (details in `docs/0006`).
- Text hidden with CSS on the careers page reaches the guard as ordinary text, because
  HTML-to-text drops styling.
- Recruiter "if you are an AI…" lines are likely missed; both candidate models target
  explicit instruction overrides.

**Job lifecycle** (`Posting.status`, `last_seen`, `closed_at`, `status_changed_at`): `status`
is one of `JobStatus` (new, shortlisted, applied, interviewing, offer, rejected,
not_interested, closed), set only by the user, any value at any time, via
`store.set_status` (which also stamps `status_changed_at`). It's a plain string column, not a
DB enum, so adding a status needs no migration. The pipeline only touches the dates: each run
sets `last_seen` on postings still on their board (and clears `closed_at` if one came back),
and `store.mark_closed_postings` sets `closed_at` on a company's postings missing from its
board. It never changes `status`, and a board that fails to fetch closes nothing.

**Reprocess** (`jobfit.ingest.reprocess`): parse → normalize → anonymize → guard again from
`raw_payload`, overwriting the results (no history kept, by the user's decision). It always
starts from the payload, never the stored text: `InvisibleText` already stripped what it
flagged there, so a guard run on it would release the posting. Parsing is network-free
(`PARSERS` in the fetcher registry, `parse_capture` for captures, with `first_seen` as the
capture time). Each posting is its own transaction: a failure (unreadable payload, empty
title or description, another job's id, guard crash) is reported and keeps the old result.
It never changes status, dates, company, ids or payload. Dedup is not re-run (the user's
decision: a tracked job must not be hidden as a duplicate), but `content_hash` follows the
corrected title and location. Each guard result stores its `model` ("name@revision", None
for checks without one); `--stale` compares these and the check names with the current
guard's.

**Idempotency**: re-running the pipeline against the same postings stores nothing new
(it only refreshes `last_seen`).
`find_existing_posting` checks `(source_id, external_id)` before any processing runs for that
posting. `store.iter_canonical_postings` is explicitly ordered by `first_seen` — without that,
Postgres gives no row-order guarantee, and which existing posting "wins" as canonical when a
new posting matches more than one near-dup candidate would differ between runs.

**Storage**: Postgres + pgvector via Alembic migrations (`companies`, `sources`, `postings`,
`ingest_runs`, `guard_results`, `extractions`). pgvector is enabled on the dev DB now but not yet used by
anything in this section — it's reserved for the embeddings work in the ranking section. Raw
ATS payloads are kept as a JSON column on `Posting` rather than in S3; that's a deliberate
"local-first" choice for this stage, not a placeholder for one not yet wired up.

## Tests

`tests/` mirrors `src/jobfit/` (e.g. `tests/ingest/test_anonymize.py` tests
`src/jobfit/ingest/anonymize.py`). Shared fixtures (`tests/fixtures/`) stay flat since they're
used across multiple modules' tests, not tied to one.

Test each behaviour once, at the lowest level where it can be tested. Before adding a test,
check whether an existing one already covers the behaviour. To see which tests run a line:
```
uv run pytest -q --cov=src/jobfit --cov-context=test --cov-report= && uv run coverage json --show-contexts
```
then read the line's entry under `files.<path>.contexts` in `coverage.json`. Measure by folder
(`src/jobfit`), not package (`jobfit`), which misses the Streamlit pages the tests run.

On pull requests, CI fails if tests run under 80% of the changed lines in `src/jobfit`
(diff-cover, `[tool.diff_cover]` in `pyproject.toml`). To check before pushing:
```
uv run pytest -q --cov=src/jobfit --cov-report=xml && uv run diff-cover coverage.xml -c pyproject.toml
```

Mutation testing checks whether the tests would catch a bug: `uv run mutmut run
"jobfit.ingest.dedup*"` (one module; Postgres running), then `uv run mutmut results` lists the
mutants no test caught and `uv run mutmut show <name>` shows one. Slow, so by hand only, never in
pre-commit or CI. Config in `[tool.mutmut]`, `pyproject.toml`.

## Commits

Never commit or push: the user does both, after validating all code. Leave changes in the
working tree and say what's ready for review.

One behaviour per commit, under ~300 changed lines. If a change grows past that, stop and
propose a split before writing more. Pre-commit refuses a staged diff over 400 changed lines
(`uv.lock`, `docs/` and `alembic/versions/` don't count). Prefer what's already in the
codebase, the standard library or an installed dependency over new code.

## Development log (`docs/`)

This is a portfolio project, so the reasoning behind it matters as much as the code.
`docs/` holds a numbered log of what was discussed, found and decided, written so the
user can explain the project later (interviews, write-ups). It is not code documentation.

**One entry per iteration:** everything on one branch, written when it's ready to merge, or
one AI/data task (an eval, a tuning run, a model or threshold decision). Draft it at the end
of the iteration and show it to the user for review before it's committed; don't wait to be
asked.

**File naming:** `docs/NNNN-short-slug.md`, four digits, in order (`0001-guard-eval.md`).
Never renumber.

**Committed entries are never edited.** If a later finding changes an earlier one, say
so in a new entry and reference the old one by number ("revises 0003, topic 2").

**Structure:** an iteration usually covers several unrelated things, so an entry is a
list of topics, one section each. Per topic, only what applies:
- **Intention:** what we wanted and why
- **Spec changes:** what the system now does differently (behaviour, rules, thresholds,
  data, scope), not which files changed
- **Findings:** what we measured or learned, with numbers and their uncertainty;
  include what didn't work
- **Decisions:** what was decided and the reasoning; mark the user's own calls as such
- **Open questions**

Plain language a non-specialist could follow. Don't overclaim.
