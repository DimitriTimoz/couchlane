#!/bin/bash
# Launch scripts replace themselves with the game. Do it often, to catch the session in between.
if [ "$1" -gt 0 ]; then
    exec "$0" $(($1 - 1))
fi
exec "${0%/*}/window.py" wrapped
