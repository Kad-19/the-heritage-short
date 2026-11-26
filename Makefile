PY ?= python

.PHONY: setup film radio offline test smoke validate

setup:      ## install dependencies
	$(PY) -m pip install -r requirements.txt

film:       ## the whole film, both aspect ratios (uses cached outputs where inputs are unchanged)
	$(PY) -m pipeline run

radio:      ## radio cut: narration + score on black with subtitles
	$(PY) -m pipeline run --radio

offline:    ## full pipeline with placeholders, no keys needed
	$(PY) -m pipeline run --offline

test:
	$(PY) -m pytest -q

smoke:
	$(PY) -m pipeline smoke

validate:
	$(PY) -m pipeline validate
