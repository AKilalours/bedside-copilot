.PHONY: setup data test codes synthea

setup:   ## install dependencies
	uv sync
data:    ## build the 80 sample admissions (about a second, no download)
	uv run python -m datagen.generate
test:    ## lint and test
	uv run ruff check . && uv run pytest -q
codes:   ## check every medical code against its official source (needs internet)
	uv run python -m datagen.verify_codes
synthea: ## rebuild data/source/shells.json from Synthea (needs Java 17, 200 MB download, about 2 minutes)
	uv run python -m datagen.shells
