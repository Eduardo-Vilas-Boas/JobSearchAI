# 0008 — Extracting job details with an LLM

## 1. What is extracted, and by what

**Intention:** turn each posting's text into fields that can be filtered and compared, using
an LLM, and be able to say how accurate the result is.

**Spec changes:**
- Nine fields: leadership (technical lead, team manager, both, or neither for an individual
  contributor), minimum years of experience,
  employment types, required skills, nice-to-have skills, spoken languages (required or a
  plus), remote policy, locations, and salary. The model must also quote, for each field, the
  words that support it.
- Two models are compared, Claude Haiku 5.5 and Gemini 3.5 Flash-Lite, each with its own prompt.
  DSPy builds the prompts and can rewrite them automatically to do better on annotated
  postings.
- Each result is stored with the model, the prompt version and a fingerprint of the text, so
  a posting is extracted again only when one of these changes. Quarantined and duplicate
  postings are never sent.
- A posting that fails is reported and tried again by the next run.

**Findings:**
- Anthropic's schema enforcement rejects numeric limits and allows at most 16 fields that can
  be empty. A first version of the schema, with "no quote" as null, came to 24. Treating "no
  quote" as empty text brings it to 6.
- The stored text already starts with the title (all 139 postings), so the title isn't sent
  separately.
- Nothing has been run against the real models yet. The requests were checked against a fake
  server, so accuracy and whether the providers accept the schema are still unknown.

**Decisions:**
- Leadership instead of seniority (the user's call): seniority words are ambiguous across
  companies. Technical lead and team manager can combine, so it is a list; an individual
  contributor is the empty list, which makes "both contributor and manager" impossible to
  answer. A role that asks for leadership of people is a team manager.
- The schema rejects field names it doesn't know. Before that, a test with a misspelt field
  name passed without checking anything.
- Haiku and Gemini only (the user's call). A local Qwen model was planned, but the volume is too
  low to justify the setup. No Instructor, no AWS, no fallback between models.
- Claude Opus 5.5 rewrites the prompts of both models (the user's call). Each rewrite is used on
  every posting, so its quality matters more than its cost, and sharing the writer keeps the
  comparison of the two models fair.
- No instruction telling the model to distrust the posting (the user's call): the injection
  scanner is the protection. A posting that gets past it could produce wrong fields for itself.
- No automatic check of the quotes (the user's call). One was built and removed: it only proved
  that a quoted sentence is in the posting, not that it supports the answer. The user reviews
  extractions instead. An LLM judge was considered and left until the first evaluation.
- No cost, token or budget tracking (the user's call): a thousand postings should cost a few
  dollars, and the providers' consoles can limit spending.
- DSPy's own parts (evaluation, optimizer, saving) are used as they are and not tested. An
  earlier design rebuilt several of them.

## 2. Measuring it

**Intention:** an accuracy figure per field, from postings annotated by hand.

**Spec changes:**
- Annotations are made on a page of the app and kept in Langfuse. The form starts from the
  latest stored extraction of the posting (either model), for the annotator to correct, or
  blank if it hasn't been extracted; an annotated posting opens with its annotation.
- The score of an extraction is the plain average over the nine fields. Single values must
  match exactly; lists get partial credit (F1). A posting the model fails on scores zero.
- Postings are split into training, validation and test by company, so no company's template is
  in two of them. Prompts and models are chosen on validation; test is for the final number.

**Findings:**
- None of DSPy's built-in metrics fits: they compare free text. One of them treats "C++" and
  "C#" as the same answer, because it drops punctuation.
- With the six companies stored now, 108 of the 137 usable postings belong to one company,
  which falls in the test split, and no company falls in validation. More companies are needed
  before optimizing or comparing models.

**Decisions:**
- No list of skill spellings treated as the same (the user's call): it would only fix the score
  and leave the stored data mixed. The model has to write each skill's common full name, and
  anything else counts as wrong. The annotations have to follow the same convention.
- Plain average, no weights (the user's call).
- No accuracy per language yet (the user's call): all postings stored so far are in English.
- Langfuse's dataset versions freeze the test set, instead of a checksum of our own.
- Annotation forms are pre-filled from the stored extraction (the user's call), to annotate
  faster. Accepted risks: a model mistake the annotator misses becomes the expected answer,
  which raises the scores and is learned by the optimizer; and if one model fills most forms,
  the comparison favours it. The posting page never calls a model itself, so extraction has to
  run first.

**Open questions:**
- "Both empty" counts as right, so a field few postings state (salary, leadership) will look better
  than it is. Accuracy on only the postings that state it may be needed.
- Some skills have no obvious standard name ("LLMs" or "large language models"), so annotating
  consistently may need written conventions.
