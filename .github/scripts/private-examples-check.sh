#!/usr/bin/env bash
# Fails the release when the private examples file lacks an answer the code sends by id
# (services/glassbox/fewshot.py, RECENT_ROLE_ID). Prints the id, never the file's text.
set -euo pipefail

file=corpus/about-me-private/examples/approved-answers.yaml
id=rec-is-that-your-job-today

if [ -f "$file" ] && awk -v id="$id" '
  /^ *- id:/ { item = 0 }
  $0 ~ "^ *(- )?id: *" id " *$" { item = 1 }
  item && /^ *answer: *[^ ]/ { answer = 1 }
  item && /^ *draft: *true/ { draft = 1 }
  END { exit !(answer && !draft) }
' "$file"; then
  echo "The private examples have $id."
else
  echo "::error::The private examples have no approved answer for $id."
  exit 1
fi
