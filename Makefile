# Extraction accuracy of each model on the annotated validation split.
# The final number: make eval SPLIT=test
SPLIT ?= validation

.PHONY: eval
eval:
	uv run python -m jobfit.extract.evaluate --split $(SPLIT)
