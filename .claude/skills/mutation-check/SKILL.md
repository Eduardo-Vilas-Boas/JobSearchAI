---
name: mutation-check
description: Measure one Python module's tests with per-test coverage and mutmut, then report duplicate tests and bugs no test would catch. Works in any project tested with pytest. Use for /mutation-check <module>, "check the tests of X", "are these tests redundant", "mutation test X". Reports only; changes no tests.
---

# Mutation check: one module

The argument is a module, by name or path. If it matches several files, ask which one.

Change no tests and no code: the user decides what to delete or add.

## 1. Set up

- Read the project's notes (`CLAUDE.md`, `README`, `pyproject.toml`) for how it runs its
  tests, the services they need and the source folder (`src/<package>` or `<package>`).
- Run every command below the way the project runs its own: `uv run ...`, `poetry run ...`, or
  plain in its virtual environment.
- It needs `pytest-cov` and `mutmut` 3 or later. If one is missing, with uv use it for this run
  only (`uv run --with pytest-cov --with mutmut ...`); otherwise ask before installing.
- The test suite must pass first. If it doesn't, stop and say so.

## 2. Tests that run the same lines

Write the report to a temporary folder. `<skill dir>` is this file's folder.

```
pytest -q --cov=<source folder> --cov-context=test --cov-report=
coverage json --show-contexts -q -o <tmp>/coverage.json
python <skill dir>/same_lines.py <tmp>/coverage.json <test file>
```

Run the script once per test file of the module: the one named after it, and any other that
tests its behaviour (search the tests for its function names). Give `--cov` a folder, not a
package name, which misses files run as scripts.

Each group ran exactly the same code. For each group, read the tests, compare their
assertions as well as their inputs, and decide:
- **Different outcomes checked** (e.g. one asserts the stored rows, the other the returned
  count): keep. The most common case in integration tests, which share one path.
- **Duplicate:** same behaviour, same kind of input, same assertions. Candidate for deletion.
  Also check for the same behaviour tested at a lower level.
- **Different inputs to one rule:** keep, or suggest merging them into one parametrized test.

"Runs no line another test doesn't" is not a useful sign: tests of different behaviours share
most code paths, so nearly every test passes it.

## 3. Bugs no test catches

```
mutmut run --max-children 1 "<dotted.module>.*"    # as imported, e.g. "shop.cart.*" for src/shop/cart.py
mutmut results                       # survivors and timeouts only
mutmut show <mutant name>            # the change, as a diff
```

`--max-children 1`: tests that share a database would undo each other's data. Forks can also
share an open connection, whose crashes count as caught bugs. If every mutant is reported caught,
suspect that: rerun a few, each in a new process.

mutmut copies the project to `mutants/` and runs the tests there. If it can't find the source
or the tests miss a file, it needs settings in `pyproject.toml`; show the user before adding:

```toml
[tool.mutmut]
source_paths = ["src/shop"]
also_copy = ["config/"]    # anything else the tests read
```

Slow modules take minutes: run it in the background. Sort each survivor:
- **Equivalent**, behaves the same as the original, so no test can catch it: a removed default
  that's never used, `<=` to `<` at a threshold no real value hits, an argument that only
  matters on a cold cache.
- **mutmut's blind spot:** code run by a module- or session-scoped fixture, which mutmut
  counts as run by the first test only. Before calling such a survivor a gap, make the same
  change in memory (monkeypatch it in a scratch script) and run the module's tests.
- **Real gap:** a behaviour no test checks. Suggest the smallest test or assertion that
  would catch it, in an existing test where possible.

A timeout means the tests ran too long on the mutant; say whether it looks like a real catch
or a slowdown. "No tests" means no test runs that code at all: a gap.

## 4. Report

- Counts: mutants, caught, survived (real, equivalent, blind spot), timeouts, no tests;
  duplicate groups found.
- **Duplicate tests to delete**, each with the test it duplicates and why.
- **Gaps to cover**, each with the line, the mutant's change and the suggested test.
- Anything to merge into a parametrized test.
- New files the run left that git doesn't ignore (`mutants/`, `.coverage`).

Deleting or adding tests is a separate step, after the user agrees.
