# 0009 — Dataset size, splits, and extraction kept current automatically

## 1. How many postings to annotate

**Intention:** know how many postings to collect before annotating, so that comparisons of
models and prompts mean something.

**Findings:**
- Postings from one company share a template, so the number of companies limits the dataset
  more than the number of postings. 30 postings from one company tell about as much as a few.
- Rough targets, rules of thumb rather than exact calculations: about 30–45 validation
  postings from at least 10 companies (enough to tell two models apart by about 5 points on
  the average score; each field's own accuracy stays uncertain by about ±15 points), about
  30–40 training postings from at least 10 companies, and about 100 test postings, with at
  most 3 annotated postings per company.
- Keyword counts over 298 postings, not annotations: about 27 state a salary and about 14 ask
  for people management, so those fields will have few examples in each split. 6 postings
  are in German and 2 in French, too few to measure accuracy by language.

**Decisions:** collect companies through LinkedIn captures, one to three postings each.

## 2. Split ratio

**Spec changes:** companies are now assigned 1 in 4 to training, 1 in 4 to validation and the
rest to test (it was 1 in 8, 1 in 8, the rest).

**Findings:** with 1 in 8, 69 companies gave only 6 validation companies, and roughly 30–70
more companies were needed to reach 10. With 1 in 4, the 95 companies stored give 24
training, 21 validation and 50 test companies (28, 23 and 70 postings at most 3 per company).

**Decisions:** the user's call, made before any posting was annotated, so no annotation had to
move.

## 3. Job platforms on the blocklist

**Spec changes:** Jobgether, a platform that reposts other companies' jobs, is blocked like an
agency.

**Decisions:** the user's call. Its postings don't share one company's template and hide the
real employer. The one posting already stored is kept (the blocklist applies to new postings)
but won't be annotated.

## 4. Extraction shown on the job page, kept current automatically

**Intention:** see each posting's extracted fields, and the words behind each one, without
running a command.

**Spec changes:**
- The job page shows the extracted fields and the posting's text, with each field's evidence
  highlighted in that field's colour; a toggle puts them side by side. Pointing at a
  highlight names the field (every field, where quotes overlap). A quote not found in the text
  is listed under its field instead.
- Postings are extracted with Haiku automatically: by a background worker every 5 minutes,
  and by the job page when a posting that needs it is opened.
- One rule decides whether a posting goes to the model, the same for the page, the worker and
  the extraction command: not if it's annotated (its annotation is shown instead),
  quarantined or a duplicate; yes if it has no extraction by the current model and prompt of
  its current text. A new prompt (after optimizing) makes every posting not annotated due
  again. Prompt versions aren't ordered: any other version simply isn't current.
- If the annotations can't be read (no Langfuse keys, Langfuse down), nothing is extracted:
  the page warns, and the worker and the command print why and extract nothing.
- Evidence is now a list of quotes per field, one per place in the text, since a field can
  be supported by several far-apart sentences. Annotations save their evidence too, one quote
  per line in the form; scoring still ignores it.
- The page and the annotation form only read the current model and prompt's extraction.
  Extractions in the earlier format (one quote per field) are treated as an old version, not
  converted, and are never read again.
- If saving an annotation fails, the form says it wasn't saved and keeps the corrections.
- The worker and the command send up to 4 postings at a time.

**Findings:**
- The first real extractions worked: Anthropic accepted the schema.
- With one quote per field, the model often joined several quotes with ";" or ran one across
  bullet points. Before matching handled that, about 1 in 5 quotes wasn't found in the text;
  after, 28 of 361 (8%), places where the model changed the words.
- With lists, the first 8 extractions had 61 quotes, all found, and 11 fields had more than
  one quote. A small sample; the rate over all postings wasn't measured.
- The schema change made a new prompt version, so about 330 postings were extracted again.
  The old rows stay in the database unused.
- DSPy's model setting doesn't reach new threads ("No LM is loaded"), so each parallel
  extraction sets its model itself. How much faster 4 at a time is wasn't measured.

**Decisions:**
- Haiku for automatic extraction (the user's call, until an evaluation says otherwise).
- Background worker and extraction on page load both (the user's call, for a more interactive
  page). This reverses 0008, topic 2: the job page now calls a model.
- One rule everywhere (the user's call). The command used to extract annotated postings too;
  it now skips them, so no calls are spent on postings already labelled. Evaluation calls the
  model directly and doesn't need them stored.
- Better to wait than to extract an annotated posting again: unreadable annotations stop
  extraction rather than being treated as "none".
- No backward compatibility for the old evidence format (the user's call): it's a new version
  like any other.
- Annotation forms start from the current model and prompt's extraction, not the latest of
  either model as in 0008, topic 2.
- The page checks the API key of the current model's provider (Anthropic or Gemini) before
  extracting, and says which key is missing.

**Open questions:**
- About 8% of quotes weren't found in the one-quote format; whether lists lower that over all
  postings is to be checked once the worker has caught up.
