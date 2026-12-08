#!/bin/sh
# Apply the deploy-time transforms to a copy of the site, in place.
#
#   scripts/build.sh DIR
#
# DIR is a directory laid out like docs/ (deploy runs it on docs/ itself;
# `make preview` runs it on a temporary copy). It:
#   1. replaces __GIT_SHA__ in DIR/*.html with a link to the current commit;
#   2. replaces __BUILD__ (the core.js URL version) with the commit's short
#      SHA, so browsers don't pair this page with a cached core.js from an
#      earlier deploy;
#   3. runs prerender.py to bake the projection into DIR/index.html.
# deploy.yml calls this script, so the deploy and the preview can't drift apart.
set -eu

if [ $# -ne 1 ] || [ ! -f "$1/index.html" ]; then
    echo "usage: $0 DIR   (DIR must contain index.html and games.json)" >&2
    exit 2
fi
DIR=$1
ROOT=$(cd "$(dirname "$0")/.." && pwd)

SHA=$(git -C "$ROOT" rev-parse --short HEAD)
LINK="<a href=\"https://github.com/pzelnip/connor_watch/commit/${SHA}\" target=\"_blank\" rel=\"noopener noreferrer\">${SHA}</a>"

for f in "$DIR"/*.html; do
    # Write to a temp file rather than use sed -i, whose syntax differs
    # between GNU (Linux, CI) and BSD (macOS) sed.
    sed -e "s|__GIT_SHA__|${LINK}|g" -e "s|__BUILD__|${SHA}|g" "$f" > "$f.tmp"
    mv "$f.tmp" "$f"
done

python3 "$ROOT/prerender.py" --html "$DIR/index.html" --games "$DIR/games.json"
