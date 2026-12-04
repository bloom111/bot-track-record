#!/usr/bin/env bash
# Called by each bot's workflow right after its orders are placed (before they fill).
# Usage: bash TR_DIR/ci/publish.sh TR_DIR SLUG:STATE_DIR [SLUG:STATE_DIR ...]
# Copies each bot's book into TR_DIR/bots/SLUG, timestamps the fingerprint with OpenTimestamps
# (best effort), commits and pushes. Never fails the bot's run.
set -u
TR=$1; shift
pip install -q opentimestamps-client >/dev/null 2>&1 || echo "OpenTimestamps client not installed; proofs stay unstamped"
for pair in "$@"; do
  slug=${pair%%:*}; dir=${pair#*:}
  if [ ! -f "$dir/state.json" ]; then echo "$slug: no book in $dir yet, skipped"; continue; fi
  out=$(python "$TR/publish.py" ingest "$slug" "$dir" --repo "$TR") || { echo "$slug: ingest failed"; continue; }
  echo "$out"
  proof=$(echo "$out" | tail -1)
  if [[ "$proof" == *.sha256 && -f "$proof" ]] && command -v ots >/dev/null; then
    timeout 90 ots stamp "$proof" >/dev/null 2>&1 && echo "$slug: timestamp requested" || echo "$slug: timestamp skipped"
  fi
done
# SPY dividends for the benchmark: paper-trader keeps them in data/dividends.csv (that repository is private).
if [ -f data/dividends.csv ]; then
  mkdir -p "$TR/benchmark"
  awk -F, 'NR==1 || $1=="SPY"' data/dividends.csv > "$TR/benchmark/spy_dividends.csv"
fi
cd "$TR" || exit 0
git config user.name "track-record"
git config user.email "track-record@users.noreply.github.com"
git add -A bots proofs benchmark
if git diff --cached --quiet; then echo "Nothing new to publish"; exit 0; fi
git commit -q -m "Publish $(date -u +%FT%TZ)"
for i in 1 2 3 4; do
  git pull --rebase -q && git push -q && { echo "Published"; exit 0; }
  sleep $((i * 5))
done
echo "::warning::Could not push to the track record"
exit 0
