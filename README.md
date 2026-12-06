# JobSearchAI

[![CI](https://github.com/Eduardo-Vilas-Boas/JobSearchAI/actions/workflows/ci.yml/badge.svg)](https://github.com/Eduardo-Vilas-Boas/JobSearchAI/actions/workflows/ci.yml)

A job-fit ranking system for the Swiss AI job market. This repository holds its first two
stages. "Data in" is a plain, testable pipeline that fetches job postings from public ATS job boards
(Greenhouse, Lever) and LinkedIn captures, cleans them, redacts contact details, screens them
for prompt injection, removes duplicates and stores them in Postgres. "Extraction" turns each posting into structured
fields (hard and soft skills, languages, salary and so on) with an LLM.

The reasoning behind each decision is logged in [`docs/`](docs/).

## Quick start

```
uv sync
docker compose up -d
uv run alembic upgrade head
uv run python -m jobfit.ingest.cli   # fetch from live job boards
uv run python -m jobfit.ingest.reprocess --dry-run   # re-run on stored postings
uv run pytest                        # tests (needs the Postgres container)
```

The postings page is then at http://localhost:8501.

## LLM extraction

Built with [DSPy](https://dspy.ai), which optimizes each model's prompt on annotated postings
(Claude Haiku 5.5 and Gemini 3.5 Flash-Lite). Annotations and traces are kept in
[Langfuse](https://langfuse.com). Copy `.env.example` to `.env` and fill in the API keys, then:

```
uv run python -m jobfit.extract.run --model haiku --limit 3   # extract a few postings
uv run python -m jobfit.extract.optimize --model haiku        # write a better prompt
make eval                                                     # accuracy per field and model
```

Postings are annotated in the app, from a posting's page. Optimized prompts and postings' text
stay out of git: `optimize` writes the prompts to `data/programs/` and to Langfuse.
