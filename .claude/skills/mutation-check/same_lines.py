"""Prints groups of tests that run exactly the same lines, from a coverage JSON report written
with per-test contexts. Only groups with a test from the given file. Cases of one parametrized
test are skipped. Usage: same_lines.py <coverage.json> <test file, e.g. tests/test_cart.py>"""

import json
import sys
from collections import defaultdict
from pathlib import Path

report, prefix = sys.argv[1:]
lines_by_test = defaultdict(set)
for path, data in json.loads(Path(report).read_text())["files"].items():
    for line, tests in data["contexts"].items():
        for test in filter(None, tests):  # "" is import time, not a test
            lines_by_test[test.rsplit("|", 1)[0]].add((path, line))  # drop |setup, |run

if not any(test.startswith(prefix) for test in lines_by_test):
    sys.exit(f"No test in the report starts with {prefix}")

groups = defaultdict(list)
for test, lines in lines_by_test.items():
    groups[frozenset(lines)].append(test)
for tests in groups.values():
    one_parametrized_test = len({test.split("[")[0] for test in tests}) == 1
    if len(tests) > 1 and not one_parametrized_test and any(t.startswith(prefix) for t in tests):
        print("\n".join(sorted(tests)), end="\n\n")
