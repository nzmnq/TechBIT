#!/bin/sh
# Replays recorded drives through the firmware rules on this computer.
#   tools/replay/replay.sh [--swap-sides] [--cfg '<json>'] <recording dir> [<recording dir> ...]
DIR="$(cd "$(dirname "$0")" && pwd)"
FW="$DIR/../../firmware"
CFG=""; SWAP=""; SESS=""
while [ $# -gt 0 ]; do
    case "$1" in
        --cfg) CFG="$2"; shift 2 ;;
        --swap-sides) SWAP="--swap-sides"; shift ;;
        *) SESS="$SESS $1"; shift ;;
    esac
done
mkdir -p "$DIR/build"
c++ -std=c++17 -O2 -I"$FW/include" -I"$FW/lib/TechBitRules" \
    "$DIR/replay.cpp" "$FW/lib/TechBitRules/RuleEngine.cpp" -o "$DIR/build/replay" || exit 1
# shellcheck disable=SC2086
python3 "$DIR/export_rows.py" $SWAP $SESS > "$DIR/build/rows.csv" || exit 1
if [ -n "$CFG" ]; then "$DIR/build/replay" "$DIR/build/rows.csv" "$CFG"; else "$DIR/build/replay" "$DIR/build/rows.csv"; fi
