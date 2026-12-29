#!/usr/bin/env python3
"""Turn USB drive recordings or microSD telemetry CSVs into the flat table the rule replay reads.

    export_rows.py <recording dir or sd csv> [...] [--swap-sides] > rows.csv

Supports:
- USB drive_logger directories containing `raw.jsonl` (several recordings of the same boot are
  merged by the unit's line counter "n", which also repairs recordings written by two readers).
- Firmware microSD CSV files (`telemetry_b*.csv` from s3_master v1/v1.1 and `telemetry_v2_b*.csv`
  from main_module_v2), or a microSD folder/drive root (auto-selects newest `telemetry_*.csv`).

Columns:
    tMs,wall,node,slot,side,flags,tL,tR,vL,vR,pkL,pkR,crL,crR,fL,fR,kL,kR,hfL,hfR,tonL,tonR,lowL,lowR
"""
import csv
import glob
import hashlib
import json
import os
import re
import sys

KEYS = ["tL", "tR", "vL", "vR", "pkL", "pkR", "crL", "crR", "fL", "fR", "kL", "kR",
        "hfL", "hfR", "tonL", "tonR", "lowL", "lowR"]
HEADER = "tMs,wall,node,slot,side,flags," + ",".join(KEYS)
SD_REQUIRED_COLUMNS = frozenset({"utc_iso", "uptime_ms", "vib_l_mms", "vib_r_mms"})
_BOOT_RE = re.compile(r"_b(\d+)\.csv$", re.IGNORECASE)


def _is_sd_csv(path):
    if not os.path.isfile(path):
        return False
    try:
        with open(path, newline="", encoding="utf-8", errors="replace") as f:
            hdr = next(csv.reader(f), None)
    except OSError:
        return False
    if not hdr:
        return False
    return SD_REQUIRED_COLUMNS.issubset({c.strip() for c in hdr if c})


def _boot_from_name(path):
    m = _BOOT_RE.search(os.path.basename(path))
    return int(m.group(1)) if m else -1


def find_latest_sd_csv(directory):
    directory = os.path.abspath(os.path.expanduser(directory))
    patterns = (
        os.path.join(directory, "telemetry*.csv"),
        os.path.join(directory, "log_*", "telemetry*.csv"),
        os.path.join(directory, "techbit", "telemetry*.csv"),
        os.path.join(directory, "techbit", "log_*", "telemetry*.csv"),
    )
    found = []
    seen = set()
    for pat in patterns:
        for p in glob.glob(pat):
            ap = os.path.abspath(p)
            if ap in seen:
                continue
            seen.add(ap)
            if _is_sd_csv(ap):
                try:
                    mt = os.path.getmtime(ap)
                except OSError:
                    mt = 0.0
                found.append((_boot_from_name(ap), mt, ap))
    if not found:
        return None
    found.sort(key=lambda x: (x[0], x[1], x[2]))
    return found[-1][2]


def _parse_int(val, default=0):
    if val is None or val == "":
        return default
    s = str(val).strip()
    try:
        if s.lower().startswith(("0x", "-0x")):
            return int(s, 16)
        return int(float(s))
    except ValueError:
        return default


def _parse_float(val, default=0.0):
    if val is None or val == "":
        return default
    try:
        return float(val)
    except ValueError:
        return default


def _node_hex(node_id, slot=None, split_by_slot=False):
    """Convert node_id (e.g. C3_9FA080 or M2_AABBCC) into a 6-digit hex ID for RuleEngine."""
    raw = str(node_id or "").strip()
    for prefix in ("C3_", "M2_", "S3_"):
        if raw.upper().startswith(prefix):
            raw = raw[len(prefix):]
            break
    if split_by_slot and slot is not None:
        # main_module_v2 writes 2 axles with the same board node_id: mix slot so both map cleanly
        try:
            base = int(raw, 16) & 0xFFFFFF
            return f"{((base & 0xFFFFF0) | (int(slot) & 0x0F)):06X}"
        except ValueError:
            pass
    try:
        return f"{(int(raw, 16) & 0xFFFFFF):06X}"
    except ValueError:
        key = f"{node_id}:{slot}" if split_by_slot else str(node_id)
        return hashlib.sha1(key.encode("utf-8")).hexdigest()[:6].upper()


def _fmt_wall(utc_iso, uptime_ms, min_uptime_ms):
    s = str(utc_iso or "").strip()
    if len(s) >= 19 and not s.startswith("1970-01-01"):
        return s[11:19]
    sec = max(0, int(round((uptime_ms - min_uptime_ms) / 1000.0)))
    h, rem = divmod(sec, 3600)
    m, ss = divmod(rem, 60)
    return f"+{h:02d}:{m:02d}:{ss:02d}"


def _read_usb_raw_jsonl(raw_path, swap, usb_rows):
    with open(raw_path, encoding="utf-8", errors="replace") as f:
        for text in f:
            try:
                rec = json.loads(text)
                obj = json.loads(rec["line"]) if rec.get("line", "").startswith("{") else None
            except (ValueError, KeyError):
                continue
            if not isinstance(obj, dict) or obj.get("type") != "techbit_axle":
                continue
            if not all(k in obj for k in KEYS + ["id", "slot", "side", "flags", "tMs", "boot", "n"]):
                continue  # A line torn between two readers
            usb_rows.setdefault((obj["boot"], obj["n"]), (rec["t"], obj))


def _read_sd_csv(csv_path, swap):
    raw_rows = []
    fieldnames = []
    with open(csv_path, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        for r in reader:
            # Skip power-loss truncated final row
            if r.get("reason") is None or r.get("slot") in (None, "") or r.get("vib_l_mms") in (None, ""):
                continue
            raw_rows.append(r)

    if not raw_rows:
        return []

    is_v2 = "vin_v" in fieldnames or os.path.basename(csv_path).lower().startswith("telemetry_v2_")
    # Check if any node_id appears on multiple slots (typical of main_module_v2)
    node_slots = {}
    for r in raw_rows:
        nid = (r.get("node_id") or "").strip()
        sl = _parse_int(r.get("slot"), 0)
        node_slots.setdefault(nid, set()).add(sl)

    min_up = min(_parse_int(r.get("uptime_ms"), 0) for r in raw_rows)
    out = []
    for idx, r in enumerate(raw_rows):
        up_ms = _parse_int(r.get("uptime_ms"), 0)
        wall = _fmt_wall(r.get("utc_iso"), up_ms, min_up)
        nid = (r.get("node_id") or "").strip() or ("M2_SD" if is_v2 else "C3_SD")
        slot = _parse_int(r.get("slot"), 0)
        split_slot = is_v2 or len(node_slots.get(nid, set())) > 1
        node_hex = _node_hex(nid, slot=slot, split_by_slot=split_slot)
        side = (r.get("side") or "B").strip().upper() or "B"
        flags = _parse_int(r.get("flags"), 0)

        tL, tR = _parse_float(r.get("temp_l_c")), _parse_float(r.get("temp_r_c"))
        vL, vR = _parse_float(r.get("vib_l_mms")), _parse_float(r.get("vib_r_mms"))
        crL, crR = _parse_float(r.get("crest_l")), _parse_float(r.get("crest_r"))
        pkL, pkR = round(vL * crL, 3), round(vR * crR, 3)
        fL, fR = _parse_int(r.get("freq_l_hz")), _parse_int(r.get("freq_r_hz"))
        kL, kR = _parse_float(r.get("kurt_l")), _parse_float(r.get("kurt_r"))
        hfL, hfR = _parse_float(r.get("hf_l")), _parse_float(r.get("hf_r"))
        tonL, tonR = 0.0, 0.0
        lowL, lowR = 0.0, 0.0

        if swap:
            if side in ("L", "R"):
                side = "R" if side == "L" else "L"
            else:
                tL, tR = tR, tL
                vL, vR = vR, vL
                pkL, pkR = pkR, pkL
                crL, crR = crR, crL
                fL, fR = fR, fL
                kL, kR = kR, kL
                hfL, hfR = hfR, hfL

        vals = [tL, tR, vL, vR, pkL, pkR, crL, crR, fL, fR, kL, kR, hfL, hfR, tonL, tonR, lowL, lowR]
        out.append((up_ms, idx, ",".join(
            [str(up_ms), wall, node_hex, str(slot), side, str(flags)] + [repr(v) for v in vals]
        )))

    out.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in out]


def export_rows(inputs, swap_sides=False):
    """Export flat replay CSV lines (without header) from USB drive_logger dirs or microSD CSVs."""
    usb_rows = {}
    sd_lines = []
    sources_used = []

    for raw_in in inputs:
        path = os.path.abspath(os.path.expanduser(raw_in))
        if os.path.isfile(path):
            if _is_sd_csv(path):
                sd_lines.extend(_read_sd_csv(path, swap_sides))
                sources_used.append(("sd", path))
            elif os.path.basename(path).lower() == "raw.jsonl":
                _read_usb_raw_jsonl(path, swap_sides, usb_rows)
                sources_used.append(("usb", path))
            else:
                raise ValueError(f"Невідомий формат файла: {path}")
        elif os.path.isdir(path):
            raw_jsonl = os.path.join(path, "raw.jsonl")
            if os.path.isfile(raw_jsonl):
                _read_usb_raw_jsonl(raw_jsonl, swap_sides, usb_rows)
                sources_used.append(("usb", raw_jsonl))
            else:
                sd_csv = find_latest_sd_csv(path)
                if sd_csv:
                    sd_lines.extend(_read_sd_csv(sd_csv, swap_sides))
                    sources_used.append(("sd", sd_csv))
                else:
                    raise FileNotFoundError(
                        f"У теці {path} немає ні raw.jsonl (USB-логер), ні telemetry_*.csv (microSD)"
                    )
        else:
            raise FileNotFoundError(f"Шлях не існує: {path}")

    out_lines = []
    for key in sorted(usb_rows):
        wall, o = usb_rows[key]
        side = o["side"]
        vals = {k: o[k] for k in KEYS}
        if swap_sides:
            if side in ("L", "R"):
                side = "R" if side == "L" else "L"
            else:
                for base in ("t", "v", "pk", "cr", "f", "k", "hf", "ton", "low"):
                    vals[base + "L"], vals[base + "R"] = vals[base + "R"], vals[base + "L"]
        node = _node_hex(o["id"])
        out_lines.append(",".join(
            [str(o["tMs"]), wall[11:19], node, str(o["slot"]), side, str(o["flags"])]
            + [repr(vals[k]) for k in KEYS]
        ))

    out_lines.extend(sd_lines)
    return out_lines, sources_used


def main(argv):
    swap = "--swap-sides" in argv
    inputs = [a for a in argv if not a.startswith("--")]
    if not inputs:
        sys.stderr.write("usage: export_rows.py <recording dir or sd csv> [...] [--swap-sides]\n")
        return 2
    try:
        lines, _ = export_rows(inputs, swap_sides=swap)
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1
    print(HEADER)
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
