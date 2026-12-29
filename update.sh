#!/bin/sh
# Refresh docs/games.json and push it if it changed (the push redeploys the
# site). Meant to run from cron in a clean clone, e.g. hourly:
#   17 * * * * PATH=/path/to/uv/dir:/path/to/mise/dir:/usr/bin:/bin /path/to/connor_watch/update.sh >> /path/to/update.log 2>&1
# It runs Python with uv, using the Python mise installed for .tool-versions.
# Arguments are passed to scrape.py: after checking the reasons it gave for
# refusing an update, run `./update.sh --force` by hand to write it anyway.
#
# Any failure (mise, pull, scrape, commit, push, or a hung earlier run) exits
# non-zero. If SLACK_WEBHOOK_URL is set (in the cron environment, never in the
# repo), it also posts one alert per outage, naming the step that failed, and
# another when updates resume. .update-failing remembers that an alert went
# out. "Updates resumed" is only sent once the pull, scrape and every push
# have succeeded, and is best-effort: the marker is removed even if that post
# fails, so the next real failure still alerts.
#
# Only one run works at a time: a run takes the .update.lock directory and
# removes it when it exits. A run that finds the lock held by a live process
# logs that and exits 0. A lock left by a process that's no longer running
# (killed, or a reboot) is reclaimed. A live process holding the lock for
# STALE_AFTER seconds or more has probably hung: that alerts and exits 1, and
# the lock is left for a person to check (kill the process, or remove the
# lock if it's gone).
set -e
cd "$(dirname "$0")"

NOW=$(date '+%Y-%m-%d %H:%M')
echo "== $NOW"

MARKER=.update-failing
LOCK=.update.lock
STALE_AFTER=7200  # 2 hours
STEP=lock         # the step in progress, named in the failure alert
OUT=              # the output of the step in progress
HAVE_LOCK=

# Print $1 as a JSON string literal: backslashes and quotes escaped, newlines
# as \n, and other control characters (including tabs) dropped.
json_string() {
    printf '"'
    printf '%s' "$1" | tr -d '\000-\011\013-\037' |
        sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' |
        awk 'NR > 1 { printf "\\n" } { printf "%s", $0 }'
    printf '"'
}

# Post to Slack if SLACK_WEBHOOK_URL is set. Returns non-zero if it isn't set
# or the post fails; callers decide what that means. Needs no Python, so it
# works even when mise or uv is what's broken.
alert() {
    [ -n "$SLACK_WEBHOOK_URL" ] || return 1
    if ! command -v curl >/dev/null 2>&1; then
        echo "can't alert: curl not found" >&2
        return 1
    fi
    curl -fsS -m 20 -X POST -H 'Content-type: application/json' \
        --data "{\"text\": $(json_string "$1")}" "$SLACK_WEBHOOK_URL" >/dev/null
}

# Log the failed step's output and alert, once per outage: the marker is only
# created once an alert has gone out, so a failed post is retried next run.
fail() {
    [ -z "$OUT" ] || printf '%s\n' "$OUT" >&2
    echo "Failed at $STEP" >&2
    if [ ! -e "$MARKER" ] &&
        alert "connor_watch: update failed at $STEP
$(printf '%s\n' "$OUT" | tail -n 20)"; then
        touch "$MARKER"
    fi
}

on_exit() {
    status=$?
    [ "$status" -eq 0 ] || fail
    [ -z "$HAVE_LOCK" ] || rm -rf "$LOCK"
    exit "$status"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

# Run a step's command ($2...), capturing its output. A failure exits (set -e)
# and the EXIT trap logs the output and alerts.
run() {
    STEP=$1
    shift
    OUT=
    OUT=$("$@" 2>&1)
    [ -z "$OUT" ] || printf '%s\n' "$OUT"
}

# Called just before each successful exit. Removes the marker whatever
# happens to the post (see the header).
resumed() {
    if [ -e "$MARKER" ]; then
        alert "connor_watch: updates resumed" || true
        rm -f "$MARKER"
    fi
}

take_lock() {
    mkdir "$LOCK" 2>/dev/null || return 1
    HAVE_LOCK=1
    echo "$$ $(date +%s)" > "$LOCK/pid"
}

if ! take_lock; then
    pid='' started=''
    if [ -f "$LOCK/pid" ]; then
        read -r pid started < "$LOCK/pid" || true
    fi
    if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
        echo "reclaimed stale lock from PID ${pid:-unknown}"
        rm -rf "$LOCK"
        if ! take_lock; then
            echo "another run is in progress (it took the lock first); exiting"
            exit 0
        fi
    elif [ $(( $(date +%s) - ${started:-0} )) -lt "$STALE_AFTER" ]; then
        echo "another run is in progress (PID $pid); exiting"
        exit 0
    else
        OUT="PID $pid has held $LOCK since $(date -r "$started" 2>/dev/null || date -d "@$started" 2>/dev/null || echo "epoch $started"), over $((STALE_AFTER / 3600)) hours; it has probably hung. Check it, kill it if so, and remove $LOCK if it's gone."
        exit 1
    fi
fi

# Point uv at mise's Python for .tool-versions. mise fails if that version
# isn't installed; pyproject.toml stops uv from downloading its own instead.
STEP=mise
if ! OUT=$(mise which python 2>&1); then
    OUT=$(printf '%s\n%s' "$OUT" \
        "No mise Python for .tool-versions: run 'mise install python' here")
    exit 1
fi
UV_PYTHON=$OUT
OUT=
export UV_PYTHON
echo "uv: $(uv --version 2>&1 || echo 'not found'), mise: $(mise --version 2>&1), python: $(uv run --quiet python --version 2>&1 || true) ($UV_PYTHON)"

run pull git pull -q --rebase
run scrape uv run --quiet scrape.py "$@"

# A commit an earlier run couldn't push: push it now, or it's stranded (this
# run would see no change in games.json, since it's already committed).
STEP=push
OUT=
AHEAD=$(git rev-list --count '@{u}..HEAD')
if [ "$AHEAD" -gt 0 ]; then
    run push git push -q
    echo "Pushed $AHEAD earlier unpushed commit(s)"
fi

if git diff --quiet docs/games.json; then
    echo "No new data"
    resumed
    exit 0
fi

# A message naming the games that changed. It's only a description, so if it
# can't be written, commit the data with a generic one instead.
MESSAGE=$(git show HEAD:docs/games.json |
    uv run --quiet commit_message.py docs/games.json) || MESSAGE=
if [ -z "$MESSAGE" ]; then
    echo "Couldn't describe the update; using a generic commit message"
    MESSAGE="Update game data ($NOW)"
fi

run commit git add docs/games.json
run commit git commit -q -m "$MESSAGE"
run push git push -q
echo "Pushed update"
resumed
