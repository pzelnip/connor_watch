#!/bin/sh
# Refresh docs/games.json and push it if it changed (the push redeploys the
# site). Meant to run from cron in a clean clone, e.g. hourly:
#   17 * * * * PATH=/path/to/uv/dir:/path/to/asdf/dir:/usr/bin:/bin /path/to/connor_watch/update.sh >> /path/to/update.log 2>&1
# It runs Python with uv, using the Python asdf installed for .tool-versions.
# Arguments are passed to scrape.py: after checking the reasons it gave for
# refusing an update, run `./update.sh --force` by hand to write it anyway.
# If SLACK_WEBHOOK_URL is set (in the cron environment, never in the repo),
# a refused or failed scrape posts one alert per outage, and another when
# updates resume.
set -e
cd "$(dirname "$0")"

NOW=$(date '+%Y-%m-%d %H:%M')
echo "== $NOW"
# Point uv at asdf's Python for .tool-versions. asdf fails if that version
# isn't installed; pyproject.toml stops uv from downloading its own instead.
if ! UV_PYTHON=$(asdf which python); then
    echo "No asdf Python for .tool-versions: run 'asdf install python' here" >&2
    exit 1
fi
export UV_PYTHON
echo "uv: $(uv --version 2>&1 || echo 'not found'), asdf: $(asdf --version 2>&1), python: $(uv run --quiet python --version 2>&1 || true) ($UV_PYTHON)"
git pull -q --rebase

MARKER=.update-failing

# Post to Slack if SLACK_WEBHOOK_URL is set. Returns non-zero if it isn't set
# or the post fails; callers decide what that means.
alert() {
    [ -n "$SLACK_WEBHOOK_URL" ] || return 1
    payload=$(uv run --quiet python -c 'import json, sys; print(json.dumps({"text": sys.argv[1]}))' "$1")
    curl -fsS -m 20 -X POST -H 'Content-type: application/json' \
        --data "$payload" "$SLACK_WEBHOOK_URL" >/dev/null
}

# Run as an `if` condition so `set -e` doesn't stop the script before it can
# alert.
if ! OUT=$(uv run --quiet scrape.py "$@" 2>&1); then
    echo "$OUT"
    if [ ! -e "$MARKER" ] &&
        alert "connor_watch: update refused or failed:
$(printf '%s\n' "$OUT" | tail -n 20)"; then
        touch "$MARKER"
    fi
    exit 1
fi
echo "$OUT"

if [ -e "$MARKER" ]; then
    alert "connor_watch: updates resumed" || true
    rm -f "$MARKER"
fi

if git diff --quiet docs/games.json; then
    echo "No new data"
    exit 0
fi

git add docs/games.json
git commit -q -m "Update game data ($NOW)"
git push -q
echo "Pushed update"
