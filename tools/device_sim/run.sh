#!/bin/sh
# Builds what changed and opens the sandbox at http://127.0.0.1:8790
cd "$(dirname "$0")" || exit 1
PY="$HOME/.platformio/penv/bin/python"
[ -x "$PY" ] || PY=python3
exec "$PY" server.py "$@"
