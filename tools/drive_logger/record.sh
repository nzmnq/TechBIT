#!/bin/sh
# Starts the TechBIT drive logger with a Python that has pyserial.
# Usage: tools/drive_logger/record.sh [--out DIR] [--share-dir DIR] [--no-share] [--quiet]
DIR="$(cd "$(dirname "$0")" && pwd)"
for PY in "$HOME/.platformio/penv/bin/python" python3; do
    if command -v "$PY" >/dev/null 2>&1 && "$PY" -c "import serial" >/dev/null 2>&1; then
        exec "$PY" "$DIR/drive_logger.py" "$@"
    fi
done
echo "Не знайдено Python з pyserial. Встанови: python3 -m pip install pyserial" >&2
exit 1
