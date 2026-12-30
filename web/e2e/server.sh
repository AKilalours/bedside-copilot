#!/bin/bash
# The local server for the browser tests, with two sample reviewers and an empty database.
set -euo pipefail
cd "$(dirname "$0")/../.."
db="$(mktemp -d)/test.db"
for who in "dana:Dana Lee" "omar:Omar Reyes"; do
  echo "sample-pass-phrase" | uv run python -m server --db "$db" add-user "${who%%:*}" "${who#*:}" --password-stdin
done
exec uv run python -m server --db "$db" run --port 4174
