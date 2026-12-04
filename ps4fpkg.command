#!/bin/sh
# macOS: double-click this file in Finder to open the app window.
# Linux/macOS terminal: ./ps4fpkg.command [command ...]  (e.g. ./ps4fpkg.command limbo --copy)
cd "$(dirname "$0")" || exit 1

PY=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        PY="$candidate"
        break
    fi
done
if [ -z "$PY" ]; then
    echo "Python 3.9 or newer is required: https://www.python.org/downloads/"
    printf "Press Enter to close..."
    read -r _
    exit 1
fi

if [ "$#" -eq 0 ]; then
    set -- gui
fi
exec "$PY" ps4fpkg.py "$@"
