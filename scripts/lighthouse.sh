#!/bin/sh
# Run a pinned Lighthouse against a URL and save the reports.
#
#   scripts/lighthouse.sh URL NAME [desktop]
#
# Writes lighthouse-reports/NAME.json and NAME.html (git-ignored). Uses the
# mobile preset by default, or --preset=desktop when the third argument is
# "desktop". Lighthouse is installed into a temporary directory (never
# globally) and removed on exit, even after a failure.
set -eu

if [ $# -lt 2 ] || [ $# -gt 3 ] || { [ $# -eq 3 ] && [ "$3" != desktop ]; }; then
    echo "usage: $0 URL NAME [desktop]" >&2
    exit 2
fi
URL=$1
NAME=$2
MODE=${3:-mobile}
LIGHTHOUSE_VERSION=13.7.0

ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT="$ROOT/lighthouse-reports"
mkdir -p "$OUT"

# asdf picks the Node version from .tool-versions in the current directory,
# and the temp directory has none, so pass the repo's pin explicitly.
ASDF_NODEJS_VERSION=$(awk '$1 == "nodejs" { print $2 }' "$ROOT/.tool-versions")
export ASDF_NODEJS_VERSION

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT INT TERM

cd "$TMP"
npm install --silent --no-audit --no-fund --cache "$TMP/npm-cache" \
    --prefix "$TMP" "lighthouse@$LIGHTHOUSE_VERSION" >/dev/null

set -- "$URL" --quiet --chrome-flags="--headless=new" \
    --output=json --output=html --output-path="$OUT/$NAME"
if [ "$MODE" = desktop ]; then
    set -- "$@" --preset=desktop
fi
"$TMP/node_modules/.bin/lighthouse" "$@"

# Lighthouse names multi-output files NAME.report.json / NAME.report.html.
mv "$OUT/$NAME.report.json" "$OUT/$NAME.json"
mv "$OUT/$NAME.report.html" "$OUT/$NAME.html"
echo "Wrote $OUT/$NAME.json and $OUT/$NAME.html"
