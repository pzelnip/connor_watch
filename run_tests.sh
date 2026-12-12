#!/bin/sh
# Run the Python and JavaScript tests. Works from any directory.
# ALL_TZ=1 runs the JavaScript tests once per time zone in
# tests/js/timezones.txt, instead of only in the local one.
# REQUIRE_NODE=1 fails (exit 1) if Node isn't available, rather than skipping
# the JavaScript tests. CI runs `ALL_TZ=1 REQUIRE_NODE=1 ./run_tests.sh`.
# NODE is the node command to use (default: node).
set -e
cd "$(dirname "$0")"
NODE=${NODE:-node}
python3 -m unittest discover -s tests -t . -v
# Ask node for its version rather than only checking it's on PATH: an asdf
# shim is on PATH even when the pinned version isn't installed yet.
if ! "$NODE" --version >/dev/null 2>&1; then
    echo "node not available: skipping the JavaScript tests." >&2
    echo "Run 'asdf plugin add nodejs && asdf install' to set it up." >&2
    [ -z "$REQUIRE_NODE" ] || exit 1
elif [ -n "$ALL_TZ" ]; then
    while read -r tz; do
        echo "== TZ=$tz"
        TZ=$tz "$NODE" --test tests/js/*.test.js < /dev/null
    done < tests/js/timezones.txt
else
    "$NODE" --test tests/js/*.test.js
fi
