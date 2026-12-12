#!/usr/bin/env bash
set -uo pipefail

duration="${1:-20700}"
timeout --signal=TERM --kill-after=30 "$duration" python -m hunter.bot.main
code=$?

if [ "$code" -eq 0 ] || [ "$code" -eq 124 ]; then
    echo "Bot window finished after ${duration}s"
    exit 0
fi

exit "$code"
