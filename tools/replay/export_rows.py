#!/usr/bin/env python3
"""Turn drive recordings into the flat table the rule replay reads.

    export_rows.py <recording dir> [<recording dir> ...] [--swap-sides] > rows.csv

Several recordings of the same boot are merged by the unit's line counter "n", which also repairs
recordings that two programs wrote at once. Columns:
    tMs,wall,node,slot,side,flags,tL,tR,vL,vR,pkL,pkR,crL,crR,fL,fR,kL,kR,hfL,hfR,tonL,tonR,lowL,lowR
"""
import json
import os
import sys

KEYS = ["tL", "tR", "vL", "vR", "pkL", "pkR", "crL", "crR", "fL", "fR", "kL", "kR",
        "hfL", "hfR", "tonL", "tonR", "lowL", "lowR"]


def main(argv):
    swap = "--swap-sides" in argv
    dirs = [a for a in argv if not a.startswith("--")]
    rows = {}
    for d in dirs:
        with open(os.path.join(os.path.expanduser(d), "raw.jsonl"), encoding="utf-8") as f:
            for text in f:
                try:
                    rec = json.loads(text)
                    obj = json.loads(rec["line"]) if rec.get("line", "").startswith("{") else None
                except (ValueError, KeyError):
                    continue
                if not isinstance(obj, dict) or obj.get("type") != "techbit_axle":
                    continue
                if not all(k in obj for k in KEYS + ["id", "slot", "side", "flags", "tMs", "boot", "n"]):
                    continue          # A line torn between two readers
                rows.setdefault((obj["boot"], obj["n"]), (rec["t"], obj))
    print("tMs,wall,node,slot,side,flags," + ",".join(KEYS))
    for key in sorted(rows):
        wall, o = rows[key]
        side = o["side"]
        if swap and side in ("L", "R"):
            side = "R" if side == "L" else "L"
        node = o["id"].replace("C3_", "")
        print(",".join([str(o["tMs"]), wall[11:19], node, str(o["slot"]), side, str(o["flags"])] +
                       [repr(o[k]) for k in KEYS]))


if __name__ == "__main__":
    main(sys.argv[1:])
