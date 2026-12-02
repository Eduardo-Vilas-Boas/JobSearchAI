# LLM extraction

Turns a stored posting's text into a `JobExtraction` with DSPy. No fallback between models:
if a provider is down, its postings fail and the next run tries them again.

- `schema.py`: the fields. Their descriptions are part of the prompt **and** the help text on
  the annotation page. Anthropic's structured outputs reject numeric limits and more than 16
  nullable fields, so use validators (not `ge=`) and avoid adding `| None` fields.
- `metric.py`: `extraction_metric`, the plain average over nine fields. Exact match for single
  values, F1 for lists. No skill aliases, by the user's decision: the model has to write a
  skill's common full name, and annotations must too.
- `dataset.py`: annotations in a Langfuse dataset (the source of truth). Split by a hash of the
  company's name, so a company is never in two splits and adding postings moves none. Freeze a
  set by its time: `load_examples(version=...)`. Must not import DSPy at module level: the UI
  image doesn't have it.
- `program.py`: the models, the DSPy signature, `prompt_version`.
- `run.py`, `evaluate.py`, `optimize.py`: the commands. `tracing.py`: loads `.env` and starts
  Langfuse tracing; called by commands only, never on import, so tests see no real keys.

```
uv run python -m jobfit.extract.run --model haiku --limit 3   # extract and store
make eval                                                     # validation split, both models
make eval SPLIT=test                                          # final number only
uv run python -m jobfit.extract.optimize --model haiku        # GEPA; many model calls
```

Optimized prompts go to `data/programs/<model>.json` and Langfuse prompts
(`job-extraction-<model>`), never to git. A command uses the local file if it exists, otherwise
the instructions in `program.py`.

Use DSPy's own `Predict`, `Evaluate`, `GEPA`, `Example` and `save`/`load`; don't rebuild them
or test them. No cost, token or budget tracking in the application, by the user's decision:
spending is limited in the providers' consoles. Annotation forms start from the latest stored
extraction, for the annotator to correct (the user's call).

Not sent anywhere: quarantined postings. Sent to the model's provider and Langfuse (EU): the
anonymized text of the others.
