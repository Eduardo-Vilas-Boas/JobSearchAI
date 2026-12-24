# LLM extraction

Turns a stored posting's text into a `JobExtraction` with DSPy. Rules marked (user) are the
user's decisions: ask before changing them.

```
uv run python -m jobfit.extract.run --model haiku --limit 3   # extract and store (4 at a time)
uv run python -m jobfit.extract.auto --once                   # one worker round, then exit
make eval                                                     # validation split, both models
make eval SPLIT=test                                          # final number only
uv run python -m jobfit.extract.optimize --model haiku        # GEPA; many model calls
```

- `schema.py`: field descriptions are part of the prompt **and** the annotation page's help
  text. Anthropic's structured outputs reject numeric limits and more than 16 nullable fields:
  use validators (not `ge=`) and avoid `| None` fields. Skills are listed most important first;
  no evidence quotes (user).
- `metric.py`: plain average over the fields; exact match for single values, F1 for lists. No
  skill aliases (user).
- `dataset.py`: the annotations live in a Langfuse dataset. Splits hash the company's name, so
  a company is never in two. Freeze a set with `load_examples(version=...)`. Must not import
  DSPy at module level: the app's pages load it.
- `run.is_due` is the one rule for whether a posting goes to the model; don't add another.
  Quarantined postings never go. If the annotations can't be read, nothing is due.
- Extract through `AutoExtractor.extract`, which sets DSPy's model inside its own thread: a
  model set in one thread doesn't reach others ("No LM is loaded").
- `run.extract_posting` must stay an upsert: the job page and the worker can extract the same
  posting at once.
- No fallback between models: a failed posting is tried again on the next run.
- `tracing.py` loads `.env`: call it from entry points, never on import, so tests see no real keys.
- Optimized prompts go to `data/programs/<model>.json` and Langfuse, never to git. The local
  file wins over the instructions in `program.py`. A new prompt or schema description makes
  the worker extract every posting that isn't annotated again (paid calls).
- Use DSPy's own `Predict`, `Evaluate`, `GEPA`, `Example` and `save`/`load`; don't rebuild or
  test them.
- No cost, token or budget tracking (user): spending is limited in the providers' consoles.
