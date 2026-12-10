#!/bin/sh
# Run the Python and JavaScript tests. Works from any directory.
# ALL_TZ=1 runs the JavaScript tests once per time zone in
# tests/js/timezones.txt, as CI does, instead of only in the local one.
set -e
cd "$(dirname "$0")"
python3 -m unittest discover -s tests -t . -v
# Ask node for its version rather than only checking it's on PATH: an asdf
# shim is on PATH even when the pinned version isn't installed yet.
if ! node --version >/dev/null 2>&1; then
    echo "node not available: skipping the JavaScript tests." >&2
    echo "Run 'asdf plugin add nodejs && asdf install' to set it up." >&2
elif [ -n "$ALL_TZ" ]; then
    while read -r tz; do
        echo "== TZ=$tz"
        TZ=$tz node --test tests/js/*.test.js < /dev/null
    done < tests/js/timezones.txt
else
    node --test tests/js/*.test.js
fi
