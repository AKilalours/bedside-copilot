.PHONY: setup data test eval report sandbox codes synthea

setup:   ## install dependencies
	uv sync
data:    ## build the 80 sample admissions (about a second, no download)
	uv run python -m datagen.generate
test:    ## lint and test
	uv run ruff check . && uv run pytest -q
eval:    ## score the dev set
	uv run python -m evals.integration dev
report:  ## refresh the results table in the README
	uv run python -m evals.report
sandbox: ## sign in to the public test sandbox and read one sample patient (needs internet)
	uv run python -m bedside.sandbox --auto
codes:   ## check every medical code against its official source (needs internet)
	uv run python -m datagen.verify_codes
synthea: ## rebuild data/source/shells.json from Synthea (needs Java 17, 200 MB download, about 2 minutes)
	uv run python -m datagen.shells
