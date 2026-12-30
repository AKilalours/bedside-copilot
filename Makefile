.PHONY: server server-build ui ui-test setup data test eval report sandbox codes synthea

setup:   ## install dependencies
	uv sync
data:    ## build the 80 sample admissions (about a second, no download)
	uv run python -m datagen.generate
	uv run python -m datagen.dialect
test:    ## lint and test
	uv run ruff check . && uv run pytest -q
eval:    ## score the dev set
	uv run python -m evals.integration dev
	uv run python -m evals.gaps dev
ui:      ## build the clinician screen from the dev admissions and serve it at http://127.0.0.1:4173
	cd web && npm ci --no-fund --no-audit && npm run data && npm run build && npm run serve
server-build: ## build the screen for the local server
	cd web && npm ci --no-fund --no-audit && npm run data && npm run build:server
server:  ## run the local server at http://127.0.0.1:8000 (add a person first, see docs/server.md)
	uv run python -m server run
ui-test: ## browser tests for the screen (needs Chrome; run make ui and make server-build once first)
	cd web && npm run typecheck && npm test
report:  ## refresh the results table in the README
	uv run python -m evals.report
sandbox: ## sign in to the public test sandbox and read one sample patient (needs internet)
	uv run python -m bedside.sandbox --auto
codes:   ## check every medical code against its official source (needs internet)
	uv run python -m datagen.verify_codes
synthea: ## rebuild data/source/shells.json from Synthea (needs Java 17, 200 MB download, about 2 minutes)
	uv run python -m datagen.shells
