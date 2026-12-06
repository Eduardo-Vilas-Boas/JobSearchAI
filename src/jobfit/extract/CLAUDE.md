# LLM extraction

Turns a stored posting's text into a `JobExtraction` with DSPy. No fallback between models:
if a provider is down, its postings fail and the next run tries them again.

- `schema.py`: the fields. Their descriptions are part of the prompt **and** the help text on
  the annotation page. Anthropic's structured outputs reject numeric limits and more than 16
  nullable fields, so use validators (not `ge=`) and avoid adding `| None` fields. Hard and
  soft skills are listed most important first (`_IMPORTANCE`, in both descriptions); no
  evidence quotes, by the user's decision.
- `metric.py`: `extraction_metric`, the plain average over the seven fields. Exact match for
  single values, F1 for lists (so the skills' order isn't scored). No skill aliases, by the user's decision: the model has to write a
  skill's common full name, and annotations must too.
- `dataset.py`: annotations in a Langfuse dataset (the source of truth). Split by a hash of the company's name, 1 in 4 train, 1 in 4
  validation, the rest test, so a company is never in two splits and adding postings moves
  none. Freeze a set by its time: `load_examples(version=...)`. Must not import DSPy at module
  level, so the app's pages that only read or save annotations load without it.
- `program.py`: the models, the DSPy signature, `prompt_version`.
- `run.is_due`: the one rule for whether a posting goes to the model, shared by the job page,
  the worker and the `run` command. Not due if annotated, quarantined, a duplicate, or already
  extracted by this model and prompt from its current text. Versions aren't ordered: any other
  prompt fingerprint just isn't current. The worker and the command read the annotations with
  `run.read_annotated`, which returns None if it can't (the reason printed); then
  (`annotated=None`) nothing is due.
- `auto.py`: automatic extraction with Haiku (`AUTO_MODEL`), used by the job page and by the
  worker (`python -m jobfit.extract.auto`, the `extractor` Compose service, every 5 minutes).
  It reloads the prompt each round. `run.extract_posting` upserts, since the page and the
  worker can extract the same posting at once.
- `run.run_extraction(extractor, threads=N)` sends due postings N at a time (standard thread
  pool; the worker and the `run` command default to 4, `--threads`). It calls
  `extractor.extract` per posting, which sets DSPy's model inside its own thread: a model set
  in one thread doesn't reach others ("No LM is loaded"). The command, the worker and the job
  page all extract through `AutoExtractor.extract`.
- `run.py`, `evaluate.py`, `optimize.py`: the commands. `tracing.py`: loads `.env` and starts
  Langfuse tracing; called by the commands, the worker and the job page, never on import, so
  tests see no real keys.

```
uv run python -m jobfit.extract.run --model haiku --limit 3   # extract and store (4 at a time)
uv run python -m jobfit.extract.auto --once                   # one worker round, then exit
make eval                                                     # validation split, both models
make eval SPLIT=test                                          # final number only
uv run python -m jobfit.extract.optimize --model haiku        # GEPA; many model calls
```

Optimized prompts go to `data/programs/<model>.json` and Langfuse prompts
(`job-extraction-<model>`), never to git. A command uses the local file if it exists, otherwise
the instructions in `program.py`.

Use DSPy's own `Predict`, `Evaluate`, `GEPA`, `Example` and `save`/`load`; don't rebuild them
or test them. No cost, token or budget tracking in the application, by the user's decision:
spending is limited in the providers' consoles. Annotation forms start from the current
version's stored extraction, for the annotator to correct (the user's call).

After `optimize.py` writes a new prompt, every posting not annotated is extracted again by the
worker (a new `prompt_version`).

Not sent anywhere: quarantined postings. Sent to the model's provider and Langfuse (EU): the
anonymized text of the others.
