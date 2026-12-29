"""Post-drive statistics and Markdown report generator for TechBIT drive_logger.

Spec: .plans/drive-data-logging-spec.md (Section 4.5).
Pure Python standard library (zero external dependencies).
"""

from collections import Counter, defaultdict
import csv
from datetime import datetime
import glob
import json
import math
import os
import re


# Floor on the quieter side when computing axle L/R vibration ratio.
# Matches firmware/include/techbit_config.h (kCrossoverSideVibFloorMmS / kTruckSideVibFloorMmS).
SIDE_VIB_FLOOR_CROSSOVER = 0.25
SIDE_VIB_FLOOR_TRUCK = 0.60

SLOT_CODES = {1: "T1", 2: "T2", 3: "P1", 4: "P2", 5: "P3"}
FLAG_RIGHT_MIRROR = 1 << 7  # Matches firmware can2::FLAG_RIGHT_MIRROR (0x80)
SD_REQUIRED_COLUMNS = frozenset({"utc_iso", "uptime_ms", "vib_l_mms", "vib_r_mms"})
_BOOT_RE = re.compile(r"_b(\d+)\.csv$", re.IGNORECASE)

WHEEL_SORT_PREFIX = {"T1": 1, "T2": 2, "P1": 3, "P2": 4, "P3": 5}
SIDE_SORT_ORDER = {"L": 0, "R": 1, "?": 2}


def _parse_float(val):
    if val is None or val == "":
        return None
    try:
        x = float(val)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _parse_int(val):
    if val is None or val == "":
        return None
    s = str(val).strip()
    if s.lower().startswith(("0x", "-0x")):
        try:
            return int(s, 16)
        except ValueError:
            return None
    try:
        x = float(s)
        if not math.isfinite(x):
            return None
        return int(x)
    except (TypeError, ValueError, OverflowError):
        return None


def _is_valid_wall_iso(iso_str):
    if not iso_str:
        return False
    s = str(iso_str).strip()
    if not s or s.startswith("1970-01-01"):
        return False
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.year >= 2020
    except (ValueError, TypeError):
        return False


def _is_sd_csv_file(path):
    """Return True if path is a firmware microSD telemetry CSV (s3_master or main_module_v2)."""
    if not os.path.isfile(path):
        return False
    try:
        with open(path, newline="", encoding="utf-8", errors="replace") as f:
            header = next(csv.reader(f), None)
    except OSError:
        return False
    if not header:
        return False
    cols = {c.strip() for c in header if c}
    return SD_REQUIRED_COLUMNS.issubset(cols)


def _boot_from_sd_filename(path):
    m = _BOOT_RE.search(os.path.basename(path))
    return int(m.group(1)) if m else None


def find_latest_sd_csv(directory):
    """Find the newest firmware microSD telemetry_*.csv inside an SD root, /techbit, or log_NNN dir."""
    directory = os.path.abspath(os.path.expanduser(directory))
    patterns = (
        os.path.join(directory, "telemetry*.csv"),
        os.path.join(directory, "log_*", "telemetry*.csv"),
        os.path.join(directory, "techbit", "telemetry*.csv"),
        os.path.join(directory, "techbit", "log_*", "telemetry*.csv"),
    )
    candidates = []
    seen = set()
    for pat in patterns:
        for p in glob.glob(pat):
            ap = os.path.abspath(p)
            if ap in seen:
                continue
            seen.add(ap)
            if _is_sd_csv_file(ap):
                boot = _boot_from_sd_filename(ap)
                try:
                    mtime = os.path.getmtime(ap)
                except OSError:
                    mtime = 0.0
                candidates.append((boot if boot is not None else -1, mtime, ap))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    return candidates[-1][2]


def resolve_input_source(path):
    """Auto-detect whether path is a USB drive_logger session dir or a microSD CSV / SD folder.

    Returns dict: {"kind": "usb" | "sd", "path": <resolved dir or csv file>, "base_dir": <dir>, "stem": <prefix or None>}.
    Returns None if path does not contain recognizable TechBIT data.
    """
    target = os.path.abspath(os.path.expanduser(path))
    if os.path.isfile(target):
        if _is_sd_csv_file(target):
            return {
                "kind": "sd",
                "path": target,
                "base_dir": os.path.dirname(target),
                "stem": os.path.splitext(os.path.basename(target))[0],
            }
        # Also allow pointing directly to wheels.csv inside a USB drive_logger folder
        if os.path.basename(target).lower() == "wheels.csv":
            parent = os.path.dirname(target)
            return {"kind": "usb", "path": parent, "base_dir": parent, "stem": None}
        return None

    if os.path.isdir(target):
        if os.path.isfile(os.path.join(target, "wheels.csv")) or os.path.isfile(os.path.join(target, "session.json")):
            return {"kind": "usb", "path": target, "base_dir": target, "stem": None}
        sd_csv = find_latest_sd_csv(target)
        if sd_csv:
            return {
                "kind": "sd",
                "path": sd_csv,
                "base_dir": os.path.dirname(sd_csv),
                "stem": os.path.splitext(os.path.basename(sd_csv))[0],
            }
    return None


def _fmt_relative_uptime(uptime_ms, base_ms):
    if uptime_ms is None or base_ms is None:
        return ""
    sec = max(0, int(round((uptime_ms - base_ms) / 1000.0)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"+{h}:{m:02d}:{s:02d}"
    return f"+{m:02d}:{s:02d}"


def _load_sd_csv_as_session(csv_path):
    """Read s3_master or main_module_v2 microSD CSV and normalize into (session_dict, wheel_rows)."""
    boot = _boot_from_sd_filename(csv_path)
    stem = os.path.splitext(os.path.basename(csv_path))[0]
    raw_rows = []
    fieldnames = []
    with open(csv_path, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        for r in reader:
            raw_rows.append(r)

    is_v2 = "vin_v" in fieldnames or stem.lower().startswith("telemetry_v2_")
    source = "sd_main_v2" if is_v2 else "sd_s3_master"
    device_id = "main_module_v2 (SD)" if is_v2 else "s3_master (SD)"

    wheel_rows = []
    alarms = []
    sev_rank = {"GREEN": 0, "SHADOW": 0, "YELLOW": 1, "RED": 2}
    cur_sev = "GREEN"
    seen_shadow = False
    first_wall = None
    last_wall = None
    min_up = None
    max_up = None
    has_trailer = False

    # Filter out any truncated final row from sudden ignition power-off (missing last column `reason`)
    complete_rows = [
        r for r in raw_rows
        if r.get("reason") is not None and r.get("slot") not in (None, "") and r.get("vib_l_mms") not in (None, "")
    ]

    # Group uptime pass for clean alarm transitions and duration
    for r in complete_rows:
        up_ms = _parse_int(r.get("uptime_ms"))
        if up_ms is not None:
            if min_up is None or up_ms < min_up:
                min_up = up_ms
            if max_up is None or up_ms > max_up:
                max_up = up_ms

    for r in complete_rows:
        utc_raw = (r.get("utc_iso") or "").strip()
        valid_wall = _is_valid_wall_iso(utc_raw)
        t_wall = utc_raw if valid_wall else ""
        if valid_wall:
            if first_wall is None:
                first_wall = t_wall
            last_wall = t_wall

        up_ms = _parse_int(r.get("uptime_ms"))
        raw_sev = (r.get("severity") or "GREEN").strip().upper()
        if raw_sev == "SHADOW":
            seen_shadow = True
        norm_sev = raw_sev if raw_sev in ("GREEN", "YELLOW", "RED") else "GREEN"
        wheel_code = (r.get("wheel_code") or "OK").strip()

        if norm_sev != cur_sev:
            if sev_rank[norm_sev] > sev_rank[cur_sev] or cur_sev in ("YELLOW", "RED"):
                al_t = t_wall if valid_wall else _fmt_relative_uptime(up_ms, min_up)
                alarms.append({"t": al_t, "severity": norm_sev, "wheel": wheel_code})
            cur_sev = norm_sev

        node_id = (r.get("node_id") or "").strip() or ("M2_SD" if is_v2 else "C3_SD")
        slot = _parse_int(r.get("slot"))
        if slot is None:
            slot = 0
        if slot >= 3 or _parse_bool(r.get("from_trailer")):
            has_trailer = True
        slot_code = SLOT_CODES.get(slot, "U")
        flags = _parse_int(r.get("flags"))
        if flags is None:
            flags = 0
        side = (r.get("side") or "").strip().upper()
        reason = (r.get("reason") or "NORMAL").strip()

        # Channel selection matches firmware SdCardLogger.cpp / RuleEngine.cpp:
        # - Single-sensor s3_master node (side L/R or FLAG_RIGHT_MIRROR) stores its sensor in *_l columns.
        # - Dual-channel node (v1.1 side=B or main_module_v2) stores left in *_l and right in *_r.
        if side in ("L", "R"):
            channels = [(side, "l")]
        elif not is_v2 and (flags & FLAG_RIGHT_MIRROR):
            channels = [("L", "l")]
        else:
            channels = [("L", "l"), ("R", "r")]

        for letter, sfx in channels:
            wheel_rows.append({
                "t_laptop": t_wall,
                "t_device_ms": str(up_ms) if up_ms is not None else "",
                "boot": str(boot) if boot is not None else "",
                "n": "",
                "node_id": node_id,
                "slot": str(slot),
                "wheel": f"{slot_code}-{letter}",
                "side": side or "B",
                "paired": "True" if side in ("L", "R") else "False",
                "online": "True",
                "seq": "",
                "flags": str(flags),
                "node_uptime_s": "",
                "temp_c": r.get(f"temp_{sfx}_c", ""),
                "vib_rms": r.get(f"vib_{sfx}_mms", ""),
                "vib_peak": "",
                "crest": r.get(f"crest_{sfx}", ""),
                "dom_freq_hz": r.get(f"freq_{sfx}_hz", ""),
                "kurtosis": r.get(f"kurt_{sfx}", ""),
                "hf_energy": r.get(f"hf_{sfx}", ""),
                "tonality": "",
                "band_low": "",
                "z_score": r.get(f"z_{sfx}", ""),
                "baseline_ready": "",
                "moving": r.get(f"moving_{sfx}", ""),
                "sensor_silent": r.get(f"silent_{sfx}", ""),
                "yellow_ms": "",
                "red_ms": "",
                "yellow_latched": "",
                "red_latched": "",
                "reason": reason,
                "can_rx": "",
                "can_lost": "",
                "node_resyncs": "",
                "severity": norm_sev,
                "alarm_wheel": wheel_code,
            })

    duration_s = None
    if min_up is not None and max_up is not None and max_up >= min_up:
        duration_s = (max_up - min_up) / 1000.0

    # Fallback date from file mtime ONLY as metadata hint (keep started=None if device clock was unset)
    file_date = None
    try:
        file_date = datetime.fromtimestamp(os.path.getmtime(csv_path)).strftime("%Y-%m-%d")
    except OSError:
        file_date = None

    session = {
        "name": stem,
        "boot": boot,
        "started": first_wall,
        "ended": last_wall,
        "duration_s_override": duration_s,
        "source": source,
        "source_path": csv_path,
        "file_date": file_date,
        "device": {
            "deviceId": device_id,
            "fw": "v2 (SD)" if is_v2 else "v1 / v1.1 (SD)",
            "vehicleClass": "truck",
        },
        "device_clock_set": {"iso": first_wall} if first_wall else None,
        "lines": len(complete_rows),
        "usb_lost_lines": 0,
        "alarms": alarms,
        "commands_sent": [],
        "status_at_start": ["shadow=1"] if seen_shadow else [],
    }
    return session, wheel_rows


def _parse_bool(val):
    if isinstance(val, bool):
        return val
    if val is None or val == "":
        return None
    s = str(val).strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    return None


def percentile(values, p):
    """Linear-interpolated percentile (0..100) matching numpy/R type-7. Returns None on empty input."""
    if not values:
        return None
    p = max(0.0, min(100.0, float(p)))
    xs = sorted(values)
    n = len(xs)
    if n == 1:
        return xs[0]
    k = (n - 1) * (p / 100.0)
    lo = int(math.floor(k))
    hi = int(math.ceil(k))
    if lo == hi:
        return xs[lo]
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def summarize_dist(values):
    """Return dict with count, min, p50, p95, p99, max for a numeric list."""
    if not values:
        return {"count": 0, "min": None, "p50": None, "p95": None, "p99": None, "max": None}
    xs = sorted(values)
    n = len(xs)

    def _p(pct):
        if n == 1:
            return xs[0]
        k = (n - 1) * (pct / 100.0)
        lo = int(math.floor(k))
        hi = int(math.ceil(k))
        if lo == hi:
            return xs[lo]
        return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)

    return {
        "count": n,
        "min": xs[0],
        "p50": _p(50.0),
        "p95": _p(95.0),
        "p99": _p(99.0),
        "max": xs[-1],
    }


def _fmt(val, digits=2, fallback="—"):
    if val is None:
        return fallback
    return f"{val:.{digits}f}"


def _fmt_duration(seconds):
    if seconds is None or seconds < 0:
        return "—"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h} год {m:02d} хв {s:02d} с ({total} с)"
    if m > 0:
        return f"{m} хв {s:02d} с ({total} с)"
    return f"{s} с"


def _wheel_sort_key(wheel):
    parts = str(wheel).split("-", 1)
    prefix = parts[0]
    side = parts[1] if len(parts) > 1 else "?"
    return (WHEEL_SORT_PREFIX.get(prefix, 99), prefix, SIDE_SORT_ORDER.get(side, 9), side)


def _axle_sort_key(axle_code):
    return (WHEEL_SORT_PREFIX.get(axle_code, 99), axle_code)


def _duration_from_iso(start_iso, end_iso):
    if not start_iso or not end_iso:
        return None
    try:
        t0 = datetime.fromisoformat(str(start_iso).replace("Z", "+00:00"))
        t1 = datetime.fromisoformat(str(end_iso).replace("Z", "+00:00"))
        dt = (t1 - t0).total_seconds()
        return max(0.0, dt)
    except (ValueError, TypeError):
        return None


def _parse_iso_epoch(iso_str):
    if not iso_str:
        return None
    try:
        return datetime.fromisoformat(str(iso_str).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return None


def analyze_session(session_dir):
    """Load a USB drive_logger directory OR a microSD telemetry CSV (s3_master / main_module_v2).

    Auto-detects the source format from files and CSV headers so callers never need to choose
    between USB and microSD manually.
    """
    session_dir = os.path.abspath(os.path.expanduser(session_dir))
    resolved = resolve_input_source(session_dir)

    session = {}
    rows = []
    source = "usb"
    source_path = session_dir

    if resolved and resolved["kind"] == "sd":
        session, rows = _load_sd_csv_as_session(resolved["path"])
        source = session.get("source", "sd_s3_master")
        source_path = resolved["path"]
    else:
        usb_dir = resolved["path"] if resolved else session_dir
        session_path = os.path.join(usb_dir, "session.json")
        csv_path = os.path.join(usb_dir, "wheels.csv")
        source_path = usb_dir

        if os.path.isfile(session_path):
            try:
                with open(session_path, encoding="utf-8") as f:
                    loaded = json.load(f)
                    if isinstance(loaded, dict):
                        session = loaded
            except (OSError, ValueError):
                session = {}

        if os.path.isfile(csv_path):
            with open(csv_path, newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for r in reader:
                    rows.append(r)

    device = session.get("device") if isinstance(session.get("device"), dict) else {}
    vehicle_class = str(device.get("vehicleClass") or "crossover").lower()
    vib_floor = SIDE_VIB_FLOOR_TRUCK if vehicle_class == "truck" else SIDE_VIB_FLOOR_CROSSOVER

    # Per-wheel accumulators
    wheel_buckets = defaultdict(lambda: {
        "rows_total": 0,
        "rows_online": 0,
        "rows_moving": 0,
        "has_moving_flag": False,
        "baseline_ready_rows": 0,
        "silent_rows": 0,
        "rms": [],
        "rms_moving": [],
        "kurt": [],
        "kurt_moving": [],
        "hf": [],
        "hf_moving": [],
        "temp": [],
        "z": [],
        "crest": [],
    })

    # Per-axle pairing:
    # - When t_device_ms is present: group by (axle_code, int(t_device_ms))
    # - When t_device_ms is absent: collect (epoch_s, side, data) per axle and match within <= 0.5 s
    axle_frames = defaultdict(dict)
    axle_unkeyed = defaultdict(list)
    reason_counts = Counter()
    pothole_ts = set()
    wheel_reasons = defaultdict(Counter)
    sev_rank = {"GREEN": 0, "YELLOW": 1, "RED": 2}
    wheel_worst_sev = defaultdict(lambda: "GREEN")
    csv_node_stats = defaultdict(lambda: {
        "slot": None, "side": None, "seen_ts": set(), "online_ts": set(),
        "can_rx": 0, "can_lost": 0, "resyncs": 0, "offline_sec": None,
    })

    def _note_wheel_sev(target_wheel, sev_str):
        sv = str(sev_str or "GREEN").strip().upper()
        if sev_rank.get(sv, 0) > sev_rank.get(wheel_worst_sev[target_wheel], 0):
            wheel_worst_sev[target_wheel] = sv

    first_row_t = None
    last_row_t = None

    for row_idx, r in enumerate(rows):
        t_lap = r.get("t_laptop") or ""
        if t_lap:
            if first_row_t is None:
                first_row_t = t_lap
            last_row_t = t_lap

        t_dev_int = _parse_int(r.get("t_device_ms"))
        row_t_key = ("dev", t_dev_int) if t_dev_int is not None else ("lap", t_lap[:19] or str(row_idx))

        wheel = (r.get("wheel") or "").strip() or "U-?"
        wb = wheel_buckets[wheel]
        wb["rows_total"] += 1

        online_val = _parse_bool(r.get("online"))
        online = True if online_val is None else online_val

        # Track fallback per-node stats from CSV (deduplicated per timestamp so 2-wheel nodes aren't 2x)
        nid = (r.get("node_id") or "").strip()
        if nid:
            ns = csv_node_stats[nid]
            sl = _parse_int(r.get("slot"))
            if sl is not None:
                ns["slot"] = sl
            if r.get("side"):
                ns["side"] = r.get("side")
            ns["seen_ts"].add(row_t_key)
            if online:
                ns["online_ts"].add(row_t_key)
            for col, dst in (("can_rx", "can_rx"), ("can_lost", "can_lost"), ("node_resyncs", "resyncs")):
                iv = _parse_int(r.get(col))
                if iv is not None:
                    ns[dst] = max(ns[dst], iv)

        if not online:
            continue

        # Count rule reasons only on online rows (firmware keeps emitting lastReason while offline)
        reason = (r.get("reason") or "").strip()
        if reason and reason not in ("NORMAL", "DIRECT_NODE"):
            reason_counts[reason] += 1
            wheel_reasons[wheel][reason] += 1
            if reason in ("POTHOLE_GUARD", "COBBLESTONE_FILTER"):
                pothole_ts.add(row_t_key)

        row_sev = (r.get("severity") or "").strip().upper()
        alarm_wh = (r.get("alarm_wheel") or "").strip()
        if row_sev in ("YELLOW", "RED") and alarm_wh:
            axle_prefix = wheel.rsplit("-", 1)[0] if "-" in wheel else wheel
            if alarm_wh == wheel or alarm_wh == axle_prefix or alarm_wh.upper() in ("ALL", "ALL_HOT", "ALL_WHEELS"):
                _note_wheel_sev(wheel, row_sev)

        wb["rows_online"] += 1
        moving = _parse_bool(r.get("moving"))
        if moving is not None:
            wb["has_moving_flag"] = True
            if moving:
                wb["rows_moving"] += 1
        if _parse_bool(r.get("baseline_ready")):
            wb["baseline_ready_rows"] += 1
        silent = bool(_parse_bool(r.get("sensor_silent")))
        if silent:
            wb["silent_rows"] += 1

        rms = _parse_float(r.get("vib_rms"))
        if rms is not None and rms < 0.0:
            rms = None
        kurt = _parse_float(r.get("kurtosis"))
        hf = _parse_float(r.get("hf_energy"))
        temp = _parse_float(r.get("temp_c"))
        z_sc = _parse_float(r.get("z_score"))
        crest = _parse_float(r.get("crest"))

        if rms is not None:
            wb["rms"].append(rms)
            if moving:
                wb["rms_moving"].append(rms)
        if kurt is not None:
            wb["kurt"].append(kurt)
            if moving:
                wb["kurt_moving"].append(kurt)
        if hf is not None:
            wb["hf"].append(hf)
            if moving:
                wb["hf_moving"].append(hf)
        if temp is not None:
            wb["temp"].append(temp)
        if z_sc is not None:
            wb["z"].append(z_sc)
        if crest is not None:
            wb["crest"].append(crest)

        # Pair L and R wheels on the same mapped axle (exclude unmapped slot 0 "U")
        if "-" in wheel:
            axle_code, side_letter = wheel.rsplit("-", 1)
            if side_letter in ("L", "R") and axle_code != "U":
                sample_info = {"rms": rms, "temp": temp, "moving": moving, "silent": silent}
                if t_dev_int is not None:
                    axle_frames[(axle_code, t_dev_int)][side_letter] = sample_info
                else:
                    ep = _parse_iso_epoch(t_lap)
                    if ep is not None:
                        axle_unkeyed[axle_code].append((ep, side_letter, sample_info))

    # Summarize wheels
    wheels_summary = {}
    for wheel in sorted(wheel_buckets.keys(), key=_wheel_sort_key):
        wb = wheel_buckets[wheel]
        pct_online = (100.0 * wb["rows_online"] / wb["rows_total"]) if wb["rows_total"] > 0 else 0.0
        wheels_summary[wheel] = {
            "rows_total": wb["rows_total"],
            "rows_online": wb["rows_online"],
            "pct_online": pct_online,
            "has_moving_flag": wb["has_moving_flag"],
            "rows_moving": wb["rows_moving"],
            "baseline_ready_rows": wb["baseline_ready_rows"],
            "silent_rows": wb["silent_rows"],
            "rms": summarize_dist(wb["rms"]),
            "rms_moving": summarize_dist(wb["rms_moving"]),
            "kurtosis": summarize_dist(wb["kurt"]),
            "kurtosis_moving": summarize_dist(wb["kurt_moving"]),
            "hf_energy": summarize_dist(wb["hf"]),
            "hf_energy_moving": summarize_dist(wb["hf_moving"]),
            "temp_c": summarize_dist(wb["temp"]),
            "z_score": summarize_dist(wb["z"]),
            "crest": summarize_dist(wb["crest"]),
        }

    # Summarize per-axle L-vs-R distributions
    axle_ratios = defaultdict(list)
    axle_ratios_moving = defaultdict(list)
    axle_dtemp = defaultdict(list)
    axle_pair_counts = Counter()
    axle_louder_counts = defaultdict(Counter)
    axle_hotter_counts = defaultdict(Counter)

    def _record_pair(axle_code, left, right):
        axle_pair_counts[axle_code] += 1
        if left["rms"] is not None and right["rms"] is not None:
            if left.get("silent") or right.get("silent"):
                # Matches firmware RuleEngine.cpp: uncoupled/silent sensor neutralizes L/R ratio
                ratio = 1.0
            else:
                lo = max(vib_floor, min(left["rms"], right["rms"]))
                hi = max(left["rms"], right["rms"])
                ratio = max(1.0, hi / lo) if lo > 0 else 1.0
                if ratio >= 1.15:
                    axle_louder_counts[axle_code]["L" if left["rms"] > right["rms"] else "R"] += 1
            axle_ratios[axle_code].append(ratio)
            if left["moving"] and right["moving"]:
                axle_ratios_moving[axle_code].append(ratio)
        if left["temp"] is not None and right["temp"] is not None:
            dt_val = abs(left["temp"] - right["temp"])
            axle_dtemp[axle_code].append(dt_val)
            if dt_val >= 3.0:
                axle_hotter_counts[axle_code]["L" if left["temp"] > right["temp"] else "R"] += 1

    for (axle_code, _t_key), pair in axle_frames.items():
        if "L" in pair and "R" in pair:
            _record_pair(axle_code, pair["L"], pair["R"])

    # Fallback pairing when t_device_ms was absent: match nearest L & R within <= 0.5 s
    for axle_code, items in axle_unkeyed.items():
        items.sort(key=lambda x: x[0])
        pending = {}
        for ep, side_letter, info in items:
            other = "R" if side_letter == "L" else "L"
            if other in pending and abs(ep - pending[other][0]) <= 0.5:
                other_info = pending.pop(other)[1]
                left_info = info if side_letter == "L" else other_info
                right_info = info if side_letter == "R" else other_info
                _record_pair(axle_code, left_info, right_info)
            else:
                pending[side_letter] = (ep, info)

    axles_summary = {}
    for axle_code in sorted(axle_pair_counts.keys(), key=_axle_sort_key):
        lc = axle_louder_counts[axle_code]
        if lc["L"] > lc["R"] and lc["L"] > 0:
            louder_side = "L"
        elif lc["R"] > lc["L"] and lc["R"] > 0:
            louder_side = "R"
        else:
            louder_side = "balanced"
        hc = axle_hotter_counts[axle_code]
        if hc["L"] > hc["R"] and hc["L"] > 0:
            hotter_side = "L"
        elif hc["R"] > hc["L"] and hc["R"] > 0:
            hotter_side = "R"
        else:
            hotter_side = "balanced"
        axles_summary[axle_code] = {
            "paired_seconds": axle_pair_counts[axle_code],
            "vib_ratio": summarize_dist(axle_ratios[axle_code]),
            "vib_ratio_moving": summarize_dist(axle_ratios_moving[axle_code]),
            "delta_temp_c": summarize_dist(axle_dtemp[axle_code]),
            "louder_side": louder_side,
            "hotter_side": hotter_side,
        }

    # Merge node info from session.json, health.nodes, and deduplicated CSV fallback.
    # Avoid duplicating main_module_v2 synthetic CSV tags (<deviceId>_A1/_A2) when <deviceId> is in session.json.
    nodes_summary = {}
    sess_nodes = session.get("nodes") if isinstance(session.get("nodes"), dict) else {}
    health = session.get("health") if isinstance(session.get("health"), dict) else None
    health_nodes = health.get("nodes") if (health and isinstance(health.get("nodes"), dict)) else {}

    filtered_csv_nodes = {}
    for nid, cn in csv_node_stats.items():
        if ("_A1" in nid or "_A2" in nid) and nid.rsplit("_A", 1)[0] in sess_nodes:
            continue
        filtered_csv_nodes[nid] = {
            "slot": cn["slot"],
            "side": cn["side"],
            "seconds": len(cn["seen_ts"]),
            "seconds_online": len(cn["online_ts"]),
            "can_rx": cn["can_rx"],
            "can_lost": cn["can_lost"],
            "resyncs": cn["resyncs"],
            "offline_sec": cn["offline_sec"],
        }

    all_node_ids = sorted(set(sess_nodes.keys()) | set(health_nodes.keys()) | set(filtered_csv_nodes.keys()))
    for nid in all_node_ids:
        sn = sess_nodes.get(nid) if isinstance(sess_nodes.get(nid), dict) else {}
        hn = health_nodes.get(nid) if isinstance(health_nodes.get(nid), dict) else {}
        cn = filtered_csv_nodes.get(nid) or {}
        sec_tot = sn.get("seconds", cn.get("seconds", 0))
        sec_on = sn.get("seconds_online", cn.get("seconds_online", 0))
        pct_on = (100.0 * sec_on / sec_tot) if sec_tot > 0 else None
        offline_sec = hn.get("offlineSec")
        if offline_sec is None:
            offline_sec = sn.get("offline_sec")
        nodes_summary[nid] = {
            "slot": sn.get("slot") if sn.get("slot") is not None else cn.get("slot"),
            "side": sn.get("side") or cn.get("side"),
            "seconds": sec_tot,
            "seconds_online": sec_on,
            "pct_online": pct_on,
            "can_rx": hn.get("rx", sn.get("can_rx", cn.get("can_rx", 0))),
            "can_lost": hn.get("lost", sn.get("can_lost", cn.get("can_lost", 0))),
            "resyncs": hn.get("resync", sn.get("resyncs", cn.get("resyncs", 0))),
            "offline_sec": offline_sec,
        }

    started = session.get("started") or first_row_t
    ended = session.get("ended") or last_row_t
    duration_s = _duration_from_iso(started, ended)
    if duration_s is None and session.get("duration_s_override") is not None:
        duration_s = session.get("duration_s_override")

    alarms = session.get("alarms") if isinstance(session.get("alarms"), list) else []
    for al in alarms:
        if not isinstance(al, dict):
            continue
        sv = str(al.get("severity") or "").strip().upper()
        aw = str(al.get("wheel") or "").strip()
        if sv in ("YELLOW", "RED") and aw:
            for wh in wheels_summary:
                axle_prefix = wh.rsplit("-", 1)[0] if "-" in wh else wh
                if aw == wh or aw == axle_prefix or aw.upper() in ("ALL", "ALL_HOT", "ALL_WHEELS"):
                    _note_wheel_sev(wh, sv)

    all_temp_dists = [w["temp_c"] for w in wheels_summary.values() if w["temp_c"]["count"] > 0]
    temp_active = bool(all_temp_dists) and any(
        (t["min"] != 0.0 or t["max"] != 0.0) for t in all_temp_dists
    )

    commands_sent = session.get("commands_sent") if isinstance(session.get("commands_sent"), list) else []
    silent_mode = False
    status_lines = session.get("status_at_start") if isinstance(session.get("status_at_start"), list) else []
    for line in status_lines:
        low_line = str(line).lower()
        if "silent=on" in low_line or "silent: on" in low_line or "shadow=1" in low_line or "silent=1" in low_line:
            silent_mode = True
    for cmd_item in commands_sent:
        cmd_text = str(cmd_item.get("cmd") if isinstance(cmd_item, dict) else cmd_item).strip().lower()
        if "pilot silent on" in cmd_text or "silent on" == cmd_text:
            silent_mode = True
        elif "pilot silent off" in cmd_text or "silent off" == cmd_text:
            silent_mode = False

    pothole_events = len(pothole_ts)

    return {
        "session_dir": session_dir,
        "source": source,
        "source_path": source_path,
        "file_date": session.get("file_date"),
        "name": session.get("name") or os.path.basename(session_dir),
        "boot": session.get("boot"),
        "started": started,
        "ended": ended,
        "duration_s": duration_s,
        "device": device,
        "vehicle_class": vehicle_class,
        "vib_floor": vib_floor,
        "device_clock_set": session.get("device_clock_set"),
        "lines": session.get("lines", len(rows)),
        "json_lines": session.get("json_lines"),
        "usb_lost_lines": session.get("usb_lost_lines", 0),
        "health": health,
        "nodes": nodes_summary,
        "wheels": wheels_summary,
        "axles": axles_summary,
        "alarms": alarms,
        "reason_counts": dict(reason_counts.most_common()),
        "wheel_reasons": {w: dict(c.most_common()) for w, c in wheel_reasons.items()},
        "wheel_worst_severity": {w: wheel_worst_sev.get(w, "GREEN") for w in wheels_summary},
        "temp_active": temp_active,
        "silent_mode": silent_mode,
        "pothole_events": pothole_events,
        "total_csv_rows": len(rows),
    }


def generate_report_markdown(session_dir):
    """Build a human-readable Ukrainian Markdown report (report.md) for a recorded session."""
    data = analyze_session(session_dir)
    dev = data["device"]
    health = data["health"]
    out = []

    out.append(f"# Звіт поїздки TechBIT: `{data['name']}`")
    out.append("")

    # 1. General summary
    out.append("## 1. Загальний підсумок")
    out.append("")
    dev_id = dev.get("deviceId") or dev.get("nodeId") or "—"
    fw = dev.get("fw") or "—"
    veh = dev.get("vehicleClass") or "—"
    tractor = dev.get("tractorId") or dev.get("asset") or "—"
    boot_str = str(data["boot"]) if data["boot"] is not None else "—"
    total_can_lost = sum(int(n.get("can_lost") or 0) for n in data["nodes"].values())
    total_resyncs = sum(int(n.get("resyncs") or 0) for n in data["nodes"].values())
    clock_info = data["device_clock_set"]
    clock_str = f"так ({clock_info.get('iso')})" if isinstance(clock_info, dict) and clock_info.get("iso") else "ні / невідомо"

    source_labels = {
        "usb": "USB-логер (ноутбук)",
        "sd_s3_master": "microSD (s3_master)",
        "sd_main_v2": "microSD (main_module_v2)",
    }
    source_str = source_labels.get(data.get("source"), str(data.get("source") or "USB"))

    out.append("| Параметр | Значення |")
    out.append("|---|---|")
    out.append(f"| Джерело запису | {source_str} |")
    out.append(f"| Пристрій / прошивка | `{dev_id}` · `{fw}` |")
    out.append(f"| Авто / клас | `{tractor}` · `{veh}` |")
    out.append(f"| Завантаження (`boot`) | `{boot_str}` |")
    out.append(f"| Початок / кінець | `{data['started'] or '—'}` → `{data['ended'] or '—'}` |")
    out.append(f"| Тривалість | {_fmt_duration(data['duration_s'])} |")
    out.append(f"| Рядків у `raw.jsonl` / `wheels.csv` | {data['lines']} / {data['total_csv_rows']} |")
    out.append(f"| Годинник блока виставлено | {clock_str} |")
    out.append(f"| Втрати USB (розриви `n`) | **{data['usb_lost_lines']}** |")
    out.append(f"| Втрати CAN (сумарно за `seq`) | **{total_can_lost}** (рестартів вузлів: {total_resyncs}) |")
    out.append(f"| Тривог / переходів рівня | {len(data['alarms'])} |")
    out.append("")

    # 2. Hardware health (Stage 2)
    out.append("## 2. Здоров'я блока та шини (`health`)")
    out.append("")
    if isinstance(health, dict):
        can = health.get("can") if isinstance(health.get("can"), dict) else {}
        out.append("| Метрика | Значення |")
        out.append("|---|---|")
        out.append(f"| CAN кадрів прийнято (`can.rx`) | {can.get('rx', '—')} |")
        out.append(f"| CAN відкинуто чергою (`can.dropped`) | **{can.get('dropped', 0)}** |")
        out.append(f"| CAN відновлень після bus-off (`can.busOff`) | **{can.get('busOff', 0)}** |")
        out.append(f"| TWAI пропущено / overrun (`rxMissed` / `rxOverrun`) | {can.get('rxMissed', 0)} / {can.get('rxOverrun', 0)} |")
        out.append(f"| Пік затримки головного циклу (`maxLoopMs`) | **{health.get('max_loop_ms_peak', '—')} мс** (останнє: {health.get('max_loop_ms_last', '—')} мс) |")
        min_heap = health.get("min_free_heap")
        heap_str = f"{min_heap:,} Б".replace(",", " ") if isinstance(min_heap, int) else "—"
        out.append(f"| Мін. вільна пам'ять (`freeHeap`) | {heap_str} |")
        out.append(f"| Стан microSD (`sd`) | `{health.get('sd', '—')}` |")
    else:
        out.append("_Дані `health` відсутні у `session.json` (запис зі старішої прошивки до Етапу 2 або без зведених кадрів `techbit_s3_master`)._")
    out.append("")

    # 3. Per-wheel statistics
    out.append("## 3. Статистика по кожному колесу")
    out.append("")
    if not data["wheels"]:
        out.append("_У `wheels.csv` немає рядків коліс._")
        out.append("")
    else:
        all_temps = [w["temp_c"] for w in data["wheels"].values() if w["temp_c"]["count"] > 0]
        temp_looks_disabled = bool(all_temps) and all(
            t["min"] == 0.0 and t["max"] == 0.0 for t in all_temps
        )
        out.append(
            "| Колесо | Онлайн | У русі | RMS p50 / p95 / p99 / max (мм/с) | "
            "Kurtosis p50 / p95 / p99 / max | ВЧ p50 / p95 / p99 / max | "
            "Темп. min / p50 / max (°C) | Z p95 / max |"
        )
        out.append("|---|---:|---:|---:|---:|---:|---:|---:|")
        for wheel, w in data["wheels"].items():
            online_str = f"{w['rows_online']}/{w['rows_total']} ({w['pct_online']:.0f}%)"
            moving_str = f"{w['rows_moving']} с" if w["has_moving_flag"] else "—"
            rms = w["rms"]
            kurt = w["kurtosis"]
            hf = w["hf_energy"]
            tmp = w["temp_c"]
            zs = w["z_score"]
            rms_s = f"{_fmt(rms['p50'])} / {_fmt(rms['p95'])} / {_fmt(rms['p99'])} / {_fmt(rms['max'])}"
            kurt_s = f"{_fmt(kurt['p50'])} / {_fmt(kurt['p95'])} / {_fmt(kurt['p99'])} / {_fmt(kurt['max'])}"
            hf_s = f"{_fmt(hf['p50'])} / {_fmt(hf['p95'])} / {_fmt(hf['p99'])} / {_fmt(hf['max'])}"
            tmp_s = f"{_fmt(tmp['min'], 1)} / {_fmt(tmp['p50'], 1)} / {_fmt(tmp['max'], 1)}"
            z_s = f"{_fmt(zs['p95'])} / {_fmt(zs['max'])}"
            out.append(f"| `{wheel}` | {online_str} | {moving_str} | {rms_s} | {kurt_s} | {hf_s} | {tmp_s} | {z_s} |")
        out.append("")
        if temp_looks_disabled:
            out.append("_Примітка: усі температури дорівнюють `0.0 °C` — запис зроблено у вібраційному режимі MVP без термодатчиків (`TECHBIT_ENABLE_TEMP=0`)._")
            out.append("")

        # Optional moving-only breakdown when moving flags are present and non-empty
        moving_wheels = [(wheel, w) for wheel, w in data["wheels"].items() if w["rms_moving"]["count"] > 0]
        if moving_wheels:
            out.append("### 3.1. Лише в русі (`moving=true`, без зупинок на світлофорах)")
            out.append("")
            out.append("| Колесо | Секунд у русі | RMS p50 / p95 / p99 / max | Kurtosis p50 / p95 / p99 / max | ВЧ p50 / p95 / p99 / max |")
            out.append("|---|---:|---:|---:|---:|")
            for wheel, w in moving_wheels:
                rm = w["rms_moving"]
                km = w["kurtosis_moving"]
                hm = w["hf_energy_moving"]
                out.append(
                    f"| `{wheel}` | {rm['count']} | "
                    f"{_fmt(rm['p50'])} / {_fmt(rm['p95'])} / {_fmt(rm['p99'])} / {_fmt(rm['max'])} | "
                    f"{_fmt(km['p50'])} / {_fmt(km['p95'])} / {_fmt(km['p99'])} / {_fmt(km['max'])} | "
                    f"{_fmt(hm['p50'])} / {_fmt(hm['p95'])} / {_fmt(hm['p99'])} / {_fmt(hm['max'])} |"
                )
            out.append("")

    # 4. Per-axle L-vs-R comparison
    out.append("## 4. Порівняння по осях (Ліве vs Праве)")
    out.append("")
    if not data["axles"]:
        out.append("_Немає синхронних пар `L` + `R` на одній осі для обчислення перекосу._")
        out.append("")
    else:
        out.append(
            f"_Перекіс вібрації `max/min` рахується з тією самою підлогою тихого колеса, що й у прошивці (`{data['vib_floor']:.2f} мм/с` для `{data['vehicle_class']}`)._"
        )
        out.append("")
        out.append("| Вісь | Синхронних с | Перекіс вібрації p50 / p95 / p99 / max (×) | Перекіс у русі p50 / p95 / max (×) | ΔT `|L-R|` p50 / p95 / max (°C) |")
        out.append("|---|---:|---:|---:|---:|")
        for axle_code, ax in data["axles"].items():
            vr = ax["vib_ratio"]
            vrm = ax["vib_ratio_moving"]
            dt = ax["delta_temp_c"]
            vr_s = f"{_fmt(vr['p50'])} / {_fmt(vr['p95'])} / {_fmt(vr['p99'])} / {_fmt(vr['max'])}"
            vrm_s = (
                f"{_fmt(vrm['p50'])} / {_fmt(vrm['p95'])} / {_fmt(vrm['max'])}"
                if vrm["count"] > 0
                else "—"
            )
            dt_s = f"{_fmt(dt['p50'], 1)} / {_fmt(dt['p95'], 1)} / {_fmt(dt['max'], 1)}"
            out.append(f"| `{axle_code}` | {ax['paired_seconds']} | {vr_s} | {vrm_s} | {dt_s} |")
        out.append("")

    # 5. Per-node link health
    out.append("## 5. Зв'язок і стан вузлів")
    out.append("")
    if not data["nodes"]:
        out.append("_Вузлів у записі не виявлено._")
        out.append("")
    else:
        out.append("| Вузол | Вісь | Бік | Онлайн | CAN RX | Втрати CAN | Рестартів | Офлайн (с) |")
        out.append("|---|---:|---|---:|---:|---:|---:|---:|")
        for nid, n in data["nodes"].items():
            pct = f"{n['pct_online']:.1f}% ({n['seconds_online']}/{n['seconds']})" if n["pct_online"] is not None else "—"
            off_s = str(n["offline_sec"]) if n["offline_sec"] is not None else "—"
            out.append(
                f"| `{nid}` | {n['slot'] if n['slot'] is not None else '—'} | {n['side'] or '—'} | "
                f"{pct} | {n['can_rx']} | {n['can_lost']} | {n['resyncs']} | {off_s} |"
            )
        out.append("")

    # 6. Alarms & road events
    out.append("## 6. Тривоги та дорожні події")
    out.append("")
    if data["alarms"]:
        out.append("### Переходи рівня тривоги")
        out.append("")
        out.append("| Час | Рівень | Колесо |")
        out.append("|---|---|---|")
        for al in data["alarms"]:
            out.append(f"| `{al.get('t', '—')}` | **{al.get('severity', '—')}** | `{al.get('wheel', '—')}` |")
        out.append("")
    else:
        out.append("Тривог (`YELLOW` / `RED`) під час поїздки не було.")
        out.append("")

    if data["reason_counts"]:
        out.append("### Події правил (`reason != NORMAL`)")
        out.append("")
        out.append("| Причина | Кількість рядків |")
        out.append("|---|---:|")
        for reason, cnt in data["reason_counts"].items():
            out.append(f"| `{reason}` | {cnt} |")
        out.append("")

    # 7. Short engineering notes for threshold calibration
    out.append("## 7. Короткі висновки для перевірки заліза й порогів")
    out.append("")
    notes = []
    if data["usb_lost_lines"] == 0 and total_can_lost == 0:
        notes.append("Втрат на USB і CAN не зафіксовано (0 / 0).")
    else:
        notes.append(f"Виявлено втрати зв'язку: USB = {data['usb_lost_lines']}, CAN = {total_can_lost} — перевір кабель/термінатор перед калібруванням.")

    if isinstance(health, dict):
        can = health.get("can") or {}
        if int(can.get("dropped") or 0) > 0 or int(can.get("busOff") or 0) > 0:
            notes.append(
                f"Увага по шині CAN: dropped={can.get('dropped', 0)}, busOff={can.get('busOff', 0)}."
            )
        peak_loop = health.get("max_loop_ms_peak")
        if isinstance(peak_loop, int):
            if peak_loop <= 50:
                notes.append(f"Головний цикл `s3_master` стабільний: пік {peak_loop} мс (≤ 50 мс).")
            else:
                notes.append(f"Пік затримки `loop()` склав {peak_loop} мс (> 50 мс) — перевір запис SD або SPI TFT.")

    silent_wheels = [w_code for w_code, w in data["wheels"].items() if w["silent_rows"] > 0]
    if silent_wheels:
        notes.append(f"Прапор слабкого/відклеєного датчика (`sensor_silent`) спрацьовував на: {', '.join(silent_wheels)}.")

    max_kurt = max((w["kurtosis"]["p99"] for w in data["wheels"].values() if w["kurtosis"]["p99"] is not None), default=None)
    max_hf = max((w["hf_energy"]["p95"] for w in data["wheels"].values() if w["hf_energy"]["p95"] is not None), default=None)
    if max_kurt is not None and max_hf is not None:
        notes.append(
            f"Робочий діапазон ознак підшипника: kurtosis p99 ≤ {max_kurt:.2f} (поріг прошивки 5.50), "
            f"ВЧ-енергія p95 ≤ {max_hf:.2f} (поріг 0.80)."
        )

    for note in notes:
        out.append(f"- {note}")
    out.append("")

    return "\n".join(out)


def write_report(session_dir, out_path=None):
    """Generate and save report.md for a USB session dir or microSD CSV. Returns path written."""
    md = generate_report_markdown(session_dir)
    if out_path:
        target = os.path.abspath(os.path.expanduser(out_path))
    else:
        resolved = resolve_input_source(session_dir)
        if resolved and resolved["kind"] == "sd" and resolved.get("stem"):
            target = os.path.join(resolved["base_dir"], f"{resolved['stem']}_report.md")
        else:
            base = resolved["base_dir"] if resolved else os.path.abspath(os.path.expanduser(session_dir))
            target = os.path.join(base, "report.md")
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(md)
    return target
