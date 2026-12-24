---
name: mutation-check
description: Measure one module's tests with per-test coverage and mutmut, then report duplicate tests and bugs no test would catch. Use for /mutation-check <module>, "check the tests of X", "are these tests redundant", "mutation test X". Reports only; changes no tests.
---

# Mutation check: one module

The argument is a module under `src/jobfit/`, e.g. `dedup` or `extract/metric`. Find its
file and its test file (`tests/` mirrors `src/jobfit/`; some modules are tested elsewhere,
see `CLAUDE.md`, Tests). Postgres must be running (`docker compose up -d`).

Change no tests and no code: the user decides what to delete or add.

## 1. Tests that run the same lines

```
uv run pytest -q --cov=src/jobfit --cov-context=test --cov-report= && uv run coverage json --show-contexts -q
uv run python .claude/skills/mutation-check/same_lines.py <test file>
```

Each group ran exactly the same code. For each group, read the tests, compare their
assertions as well as their inputs, and decide:
- **Different outcomes checked** (e.g. one asserts the stored rows, the other the run's
  count): keep. The most common case in integration tests, which share one path.
- **Duplicate:** same behaviour, same kind of input, same assertions. Candidate for deletion.
  Also check for the same behaviour tested at a lower level (e.g. `test_locations.py`).
- **Different inputs to one rule** (e.g. two location cases): keep, or suggest merging them
  into one parametrized test.

"Runs no line another test doesn't" is not a useful sign here: tests of different
behaviours share most code paths, so nearly every test passes it.

## 2. Bugs no test catches

```
uv run mutmut run "jobfit.<dotted.module>*"      # e.g. jobfit.ingest.dedup*
uv run mutmut results                             # survivors and timeouts only
uv run mutmut show <mutant name>                  # the change, as a diff
```

Takes from under a minute to a few minutes per module. Sort each survivor:
- **Equivalent**, behaves the same as the original, so no test can catch it: `dim=-1` to
  `dim=+1` on a 2-D tensor, a removed default that's never used, `<=` to `<` at a threshold
  no real value hits, `revision=`/`token=` for a model already in the Hugging Face cache.
- **mutmut's blind spot:** code run by a module- or session-scoped fixture, which mutmut
  counts as run by the first test only. Check by running the tests by hand on the mutant.
- **Real gap:** a behaviour no test checks. Suggest the smallest test or assertion that
  would catch it, in an existing test where possible.

A timeout means the tests ran too long on the mutant; say whether it looks like a real catch
or a slowdown.

## 3. Report

- Counts: mutants, caught, survived (real, equivalent, blind spot), timeouts; duplicate
  groups found.
- **Duplicate tests to delete**, each with the test it duplicates and why.
- **Gaps to cover**, each with the line, the mutant's change and the suggested test.
- Anything to merge into a parametrized test.

The numbers go in the branch's `docs/` entry. Deleting or adding tests is a separate commit
per change, after the user agrees.
