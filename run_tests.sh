#!/bin/sh
# Run the Python and JavaScript tests. Works from any directory.
set -e
cd "$(dirname "$0")"
python3 -m unittest discover -s tests -t . -v
# Ask node for its version rather than only checking it's on PATH: an asdf
# shim is on PATH even when the pinned version isn't installed yet.
if node --version >/dev/null 2>&1; then
    node --test tests/js/*.test.js
else
    echo "node not available: skipping the JavaScript tests." >&2
    echo "Run 'asdf plugin add nodejs && asdf install' to set it up." >&2
fi
