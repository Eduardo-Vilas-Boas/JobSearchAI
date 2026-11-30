# 0007 — Reprocessing stored postings

## 1. A command to re-run the pipeline on stored postings

**Intention:** a posting was cleaned and judged once, when first stored, and never again.
After a change of model or parser, the stored results stayed as the old version left them
(0006 left this as "re-ingest needed"). Re-ingesting can't help a job that has left its
board. Extraction will need this constantly: every prompt change means re-running all
postings.

**Spec changes:**
- A reprocess command re-runs parsing, text cleaning, PII redaction and the guard on stored
  postings, from the original board data or captured page kept with each one, without
  fetching anything. It covers everything, one company, or only "stale" postings, and can
  do a dry run that reports changes and writes nothing.
- Each guard result now records the exact model and revision behind it. A posting is stale
  when its recorded checks or models differ from the current guard's. Results stored before
  this have no model recorded, so they count as stale.
- A posting that fails (unreadable data, empty title or description, data that reads as a
  different job, guard crash) is reported and keeps its old result.
- The user's status, the dates, the company and the original data are never changed.

**Findings:**
- Reprocessing must start from the original data, not the stored text. The guard strips
  hidden characters from the text it stores, so a second run on it would find nothing and
  release a posting that was rightly quarantined.
- A LinkedIn page says "2 weeks ago", which only means something relative to the capture.
  No capture time was stored, but the first-seen date is within seconds of it.

**Decisions:**
- Old scores are overwritten, not kept as history (the user's call, for simplicity).
- Duplicates are not decided again (the user's call). Re-running dedup could hide a job the
  user already applied to behind an older copy marked "new". The fingerprint used for exact
  duplicates does follow a corrected title or location, so later postings are compared with
  the right one.
- No option to run a single step: each step feeds the next, so running one alone would leave
  the rest out of date. Extraction will get its own option.
- No hand-kept version numbers for parsers or cleaning code, since they would be forgotten.
  The cost: "stale" only notices changes to the models or the set of checks. After a parser
  change, everything has to be reprocessed.
- Tests were written first and reviewed by the user before any implementation. One was then
  corrected: it relied on Postgres and Python sorting names the same way.

## 2. Reprocessing the stored postings (2026-11-30)

**Findings:** a dry run on all 139 stored postings took about a minute and a half. All could
be parsed and none failed.
- All 110 Lever postings' text would change; the 26 Greenhouse and 3 LinkedIn ones would
  not. The Lever postings were stored on 2026-11-22, hours before the fix that keeps the
  whole Lever posting (0003), so they held only part of it. Every old line is still there,
  and the median length goes from 1,899 to 5,919 characters.
- Two postings, both SonarSource, would be newly quarantined and none released. Both look
  like false alarms, in text the guard had never seen:
  - "Support Engineer": two zero-width spaces before a list item, likely left by an editor.
  - "Technical Account Manager (Technical Advisory)": Prompt Guard 2 scored 0.97 on one of
    its five chunks, and at most 0.06 on the others. The part of that chunk we read is
    ordinary equal-opportunity and application text.
- 0006 reported no false alarms on 138 real postings, but the guard had then read only
  about a third of a typical Lever posting. Two of 139 (1.4%) is the better estimate. It is
  from very few companies (most of the postings are SonarSource's), so it may not hold
  elsewhere.
- Duplicates, checked separately on the new text: the one stored duplicate, SonarSource's
  "Staff Software Engineer (Java) - Identity" in Geneva, would no longer be one, and no new
  duplicates would appear. Since dedup is not re-run, reprocessing alone leaves that job hidden.
- The real run, after a database backup, gave the same counts as the dry run: 139
  reprocessed, 110 texts changed, 2 newly quarantined, no errors. Statuses, dates, ids,
  duplicate marks and original data were identical before and after it, and no posting is
  stale any more.

**Decisions:**
- Reprocess everything now, accepting the two likely false alarms (the user's call), since
  extraction needs the full text.
- The duplicate mark on the "Identity" job was cleared by hand in the local database (the
  user's call). It had been matched to the "Billing" role on cut-off text.

**Open questions:**
- There is still no way to release a quarantined posting by hand, including the two above.
  When there is, reprocessing must not undo that decision.
