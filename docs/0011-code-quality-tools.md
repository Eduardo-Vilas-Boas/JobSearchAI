# 0011 — Tools that check the code AI agents write

Extends 0005 (continuous integration). Nothing changes in how postings are fetched, judged,
extracted or shown.

## 1. Smaller commits

**Intention:** much of this code is written by AI agents and reviewed by the user. Some commits
were too big to review: two of them added about 2,200 and 1,600 lines, with several features
each. The aim of the whole branch is rules that a tool checks, rather than rules an agent has
to remember.

**Spec changes:**
- A commit of more than 400 changed lines is refused before it is made. The lock file, this
  log and database migrations don't count. The written rule asks for less: one behaviour per
  commit, under about 300 lines.
- Agents work with a plugin (Ponytail) that tells them to write the least code that solves
  the task.
- The instructions agents read (`CLAUDE.md`) went from 333 lines to 65, and the notes for
  extraction and the app from 133 to 61. They keep commands, rules and known traps; the
  history and reasoning are gone.

**Findings:** 19 of this branch's 20 commits are under the limit, the largest of them at 299
lines. The exception is the one that shortened the instructions (520 lines, mostly deletions).
Whether agents now write less code wasn't measured.

**Decisions:**
- Only the user commits and pushes, after reviewing (the user's call).
- Two reasons cut from the instructions are recorded nowhere else, so they are kept here:
  - Near-duplicate detection (MinHash, which compares texts through random samples of their
    words) keeps the library's fixed random seed. The same postings then always give the same
    result.
  - The original data of each posting is stored in the database, not in cloud storage such as
    S3. This is deliberate while the project runs on one computer.

## 2. Automatic checks on the code

**Intention:** catch mistakes before a person has to look for them.

**Spec changes:** these now run before every commit and on GitHub, next to the existing style
checks and tests, except where noted.

| Check | What it stops |
|---|---|
| Stricter style rules (ruff) | overly complex functions, commented-out code, common security mistakes |
| Type checker (ty) | passing the wrong kind of value; also runs after each edit by an agent |
| Import layers (import-linter) | the app loading the guard's model; ingestion calling an LLM |
| Declared dependencies (deptry) | using a package the project doesn't list |
| App image packages (GitHub only) | a package missing from the app's Docker image |

- Pylint was removed: ruff covers most of its checks, and the two gave conflicting advice.
- Seven functions with too many arguments were first exempted from the new rule, then
  rewritten to group those arguments, so the exemptions are gone.

**Findings:**
- The first set of stricter style rules reported 45 problems in existing code, none of them an
  overly complex function. The type checker reported 46. Most were fixed; the rest are
  exceptions, each with its reason in the code, or rules turned off because they don't suit
  this project.
- The dependency check found one real omission: `pandas` was used but not declared.

**Decisions:**
- One type checker, not two: a second would repeat or contradict the first.
- "Ingestion uses no LLM" was only a written rule. It is now checked on every commit.

## 3. API keys and dependency updates

**Intention:** the repository is public, and the project uses keys for four services
(Anthropic, Gemini, Langfuse, Hugging Face).

**Spec changes:**
- Commits containing an API key are refused (gitleaks). GitHub also blocks such pushes, and
  its checks scan the whole history in case the local check was skipped.
- Dependabot will propose dependency updates every week, once this branch is on `main`.
  Alerts for packages with known vulnerabilities are already on.
- SonarQube Cloud analyses `main` and pull requests for bugs, security problems and
  duplicated code.

**Findings:**
- The default rules of gitleaks missed the format of the project's own Anthropic key. Rules
  were added for Anthropic, Gemini and Langfuse keys.
- SonarQube's first scan of `main` found no duplicated lines and 21 issues. They have not been
  reviewed one by one.

**Decisions:** a key found by the scan on GitHub is already public. It has to be revoked;
deleting it from the code isn't enough.

## 4. Do the tests catch bugs?

**Intention:** the tests were almost as long as the code (3,291 lines against 3,607). Length
says nothing about whether they would notice a bug, or whether some repeat each other.

**Spec changes:**
- Pull requests fail when the tests run less than 80% of the changed lines. Older code isn't
  judged.
- Tests run in a random order, so a test that only passes after another one gets noticed.
- A `/mutation-check` command measures one module's tests. It makes small deliberate bugs in
  the code, one at a time, and checks that a test fails for each. It is slow, so it is run by
  hand.

**Findings:**
- All 236 tests pass, and passed in four random orders. They run 96% of the lines changed
  since the last push to `main` (170 of 176).
- Deliberate bugs over the whole code, 2,262 in total:

| Result | Number |
|---|---:|
| Caught by a test | 1,451 |
| Not caught | 383 |
| In code no test runs | 428 |

- Of the 383 not caught, about 236 are real gaps. The others change only wording or looks
  (72) or make no practical difference (75). They were sorted by reading them, so the split is
  a judgement.
- **The first measurements were wrong.** Early runs reported every bug caught in duplicate
  detection (84) and location comparison (25). Measured more carefully, 62 of 84 and 18 of 25
  were caught. The tool runs its tests in copies of one process that share a database
  connection, so tests can fail because of that and not because of the bug. This explains
  part of the difference; the rest has no known cause yet. `/mutation-check` still has this
  flaw, so its "caught" counts can be too high.
- The most important gaps: which job is read from a LinkedIn page, the splitting of long texts
  for the guard, the guard's fixed model version, and how companies are assigned to the
  training, validation and test sets. A bug there could go unnoticed.
- Seven tests repeat others and could be deleted; three more could become one.

**Decisions:**
- Nothing was deleted or added after these measurements. That is separate work, approved by
  the user.
- Mutation testing stays out of the automatic checks, because it takes minutes per module.

## 5. A review of the whole code

**Intention:** the checks above look at form and tests. An AI agent also read the whole code
once, looking for bugs.

**Findings:** 17 findings, none fixed on this branch. Those marked "reproduced" were made to
happen with made-up postings. The four to fix first:
- One posting the database refuses, such as a job id listed twice, makes the whole fetch fail,
  and nothing from any company is saved (reproduced).
- A job taken down and posted again can show as closed while its new copy is open
  (reproduced). One of the 9 stored duplicates has a closed original and no closing date of
  its own; whether that job is really still open wasn't checked.
- Reading postings also loads the saved web pages, 650 MB for 106 LinkedIn pages. Reading
  takes 4.4 seconds, against 0.06 without them.
- A LinkedIn page saved before it finished loading is stored without its text and can't be
  repaired by saving it again (reproduced). No stored posting has this problem today.

## Open questions

- The new GitHub checks have only been run locally. The first pull request will show whether
  they work there.
- In which order to fix the review's findings and fill the test gaps.
- How to make `/mutation-check` reliable. Running the "caught" bugs again, each in a fresh
  process, is the simplest idea.
- The 21 SonarQube issues still need a review.
