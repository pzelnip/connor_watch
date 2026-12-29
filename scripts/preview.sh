#!/bin/sh
# Serve a deploy-like build of the site on http://localhost:9298/.
#
# Copies docs/ to a temporary directory, runs scripts/build.sh on the copy
# (SHA stamping, prerender and minify, as deploy does), and serves it on 127.0.0.1
# only. docs/ is never changed. Runs alongside `make run` (port 9297). The
# temp copy is deleted when the server stops; its path is printed so you can
# edit it (for example games.json) while it runs.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT INT TERM
cp -R "$ROOT/docs/." "$TMP/"
"$ROOT/scripts/build.sh" "$TMP"
echo "Serving the built preview from $TMP on http://localhost:9298/"
cd "$TMP"
python3 -m http.server 9298 --bind 127.0.0.1
