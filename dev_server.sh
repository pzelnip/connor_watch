#!/bin/sh
# Serve docs/ locally (the page fetches games.json, so it can't be opened from disk).
# Listens on 127.0.0.1 only, so the server isn't reachable from the network.

cd "$(dirname "$0")/docs" || exit 1
URL=http://localhost:9297/
python3 -m http.server 9297 --bind 127.0.0.1 &
SERVER_PID=$!
# shellcheck disable=SC2064 # expand $SERVER_PID now, on purpose
trap "kill $SERVER_PID" EXIT
sleep 1
# macOS has open, most Linux desktops xdg-open; otherwise just say where it is.
if command -v open >/dev/null 2>&1; then
    open "$URL"
elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL"
else
    echo "Serving docs/ on $URL"
fi
wait $SERVER_PID
