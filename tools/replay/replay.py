#!/usr/bin/env python3
"""Cross-platform rule replay runner for TechBIT (Windows, macOS, Linux).

Compiles `replay.cpp` + `firmware/lib/TechBitRules/RuleEngine.cpp` natively with C++17,
exports rows from either USB drive_logger sessions (`raw.jsonl`) or microSD CSV files
(`telemetry_b*.csv` / `telemetry_v2_b*.csv` or SD drive root), and replays them through
the exact firmware RuleEngine.

Examples:
    python tools/replay/replay.py ~/TechBIT-drives/2026-12-30_10-15-00_boot0014 --truck
    python tools/replay/replay.py E:\\ --truck --sweep-truck
    python tools/replay/replay.py telemetry_b00042.csv --cfg '{"vehicle_class":"truck","vib_warn_ratio":2.2}'
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FW_DIR = os.path.abspath(os.path.join(HERE, "..", "..", "firmware"))
BUILD_DIR = os.path.join(HERE, "build")
IS_WINDOWS = sys.platform == "win32"

try:
    from . import export_rows as export_mod
except ImportError:
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import export_rows as export_mod


TRUCK_SWEEP_PRESETS = [
    (
        "Чутливий",
        {"vehicle_class": "truck", "vib_warn_ratio": 1.6, "z_score_warn": 3.0, "kurtosis_warn": 4.8, "yellow_confirm_sec": 45},
    ),
    (
        "Базовий (фура)",
        {"vehicle_class": "truck", "vib_warn_ratio": 2.0, "z_score_warn": 3.5, "kurtosis_warn": 5.5, "yellow_confirm_sec": 60},
    ),
    (
        "Помірний",
        {"vehicle_class": "truck", "vib_warn_ratio": 2.2, "z_score_warn": 4.0, "kurtosis_warn": 6.0, "yellow_confirm_sec": 60},
    ),
    (
        "Спокійний (погані дороги)",
        {"vehicle_class": "truck", "vib_warn_ratio": 2.5, "z_score_warn": 4.5, "kurtosis_warn": 6.5, "yellow_confirm_sec": 75},
    ),
    (
        "Консервативний",
        {"vehicle_class": "truck", "vib_warn_ratio": 2.8, "z_score_warn": 5.0, "kurtosis_warn": 7.5, "yellow_confirm_sec": 90},
    ),
]

_SUMMARY_RE = re.compile(r"^events:\s*(\d+)\s*\|\s*seconds by driver state:(.*)$")


def find_cxx():
    """Locate a C++17 compiler (CXX env var, PATH, or common Windows MinGW/MSYS2 locations)."""
    candidates = []
    env_cxx = os.environ.get("CXX")
    if env_cxx:
        candidates.append(env_cxx)
    candidates.extend(["c++", "g++", "clang++"])
    for cand in candidates:
        found = shutil.which(cand)
        if found:
            return found
    if IS_WINDOWS:
        win_fallbacks = (
            r"C:\MinGW\bin\g++.exe",
            r"C:\MinGW\bin\c++.exe",
            r"C:\msys64\ucrt64\bin\g++.exe",
            r"C:\msys64\mingw64\bin\g++.exe",
        )
        for p in win_fallbacks:
            if os.path.isfile(p):
                return p
    return None


def _compiler_deps():
    return [
        os.path.join(HERE, "replay.cpp"),
        os.path.join(FW_DIR, "lib", "TechBitRules", "RuleEngine.cpp"),
        os.path.join(FW_DIR, "lib", "TechBitRules", "RuleEngine.h"),
        os.path.join(FW_DIR, "lib", "TechBitRules", "RuleConfig.h"),
        os.path.join(FW_DIR, "include", "techbit_config.h"),
        os.path.join(FW_DIR, "include", "can_protocol_v2.h"),
    ]


def build_binary(force=False, cxx=None):
    """Build tools/replay/build/replay[.exe] if missing or older than firmware/replay sources."""
    bin_name = "replay.exe" if IS_WINDOWS else "replay"
    out_bin = os.path.join(BUILD_DIR, bin_name)
    deps = _compiler_deps()

    if not force and os.path.isfile(out_bin):
        bin_mtime = os.path.getmtime(out_bin)
        if all((not os.path.isfile(d)) or os.path.getmtime(d) <= bin_mtime for d in deps):
            return out_bin

    compiler = cxx or find_cxx()
    if not compiler:
        raise RuntimeError(
            "Не знайдено C++17 компілятор (c++ / g++ / clang++). "
            "Встанови MinGW/g++ або задай змінну середовища CXX."
        )

    os.makedirs(BUILD_DIR, exist_ok=True)
    cmd = [
        compiler,
        "-std=c++17",
        "-O2",
        "-Wall",
        f"-I{os.path.join(FW_DIR, 'include')}",
        f"-I{os.path.join(FW_DIR, 'lib', 'TechBitRules')}",
        os.path.join(HERE, "replay.cpp"),
        os.path.join(FW_DIR, "lib", "TechBitRules", "RuleEngine.cpp"),
        "-o",
        out_bin,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Помилка компіляції replay:\n{res.stderr or res.stdout}")
    return out_bin


_UNQUOTED_KEY_RE = re.compile(r'([{\s,])([A-Za-z_][A-Za-z0-9_]*)\s*:')
_UNQUOTED_STR_VAL_RE = re.compile(r':\s*(?!(?:true|false|null)\b)([A-Za-z_][A-Za-z0-9_.-]*)\s*(?=[,}\s])')


def _parse_cfg_text(cfg_text):
    """Parse JSON config string, file path, or PowerShell 5.1 quote-stripped `{key:val}`."""
    s = cfg_text.strip()
    if os.path.isfile(os.path.expanduser(s)):
        with open(os.path.expanduser(s), encoding="utf-8") as f:
            loaded = json.load(f)
        if not isinstance(loaded, dict):
            raise ValueError("Файл --cfg має містити JSON-об'єкт {...}")
        return loaded
    try:
        loaded = json.loads(s)
        if isinstance(loaded, dict):
            return loaded
    except ValueError:
        pass
    # Windows PowerShell 5.1 strips double quotes when forwarding single-quoted JSON to native binaries:
    # '{"vehicle_class":"truck","vib_warn_ratio":1.8}' arrives as '{vehicle_class:truck,vib_warn_ratio:1.8}'
    repaired = _UNQUOTED_KEY_RE.sub(r'\1"\2":', s)
    repaired = _UNQUOTED_STR_VAL_RE.sub(r':"\1"', repaired)
    loaded = json.loads(repaired)
    if not isinstance(loaded, dict):
        raise ValueError("JSON для --cfg має бути об'єктом {...}")
    return loaded


def merge_cfg_json(cfg_text, truck=False):
    """Merge optional `--truck` shorthand into a strict JSON cfg string cleanly."""
    if not cfg_text and not truck:
        return None
    obj = {}
    if cfg_text:
        obj.update(_parse_cfg_text(cfg_text))
    if truck and "vehicle_class" not in obj:
        obj["vehicle_class"] = "truck"
    return json.dumps(obj, separators=(",", ":"))


def parse_replay_output(stdout_text):
    """Parse replay stdout into structured events, driver transitions, and state counts."""
    events_list = []
    driver_list = []
    total_events = 0
    states = {"GREEN": 0, "YELLOW": 0, "RED": 0}

    for raw_line in stdout_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = _SUMMARY_RE.match(line)
        if m:
            total_events = int(m.group(1))
            for tok in m.group(2).strip().split():
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    try:
                        states[k] = int(v)
                    except ValueError:
                        pass
            continue
        parts = line.split()
        if len(parts) >= 4 and parts[1] == "event":
            events_list.append({"wall": parts[0], "severity": parts[2], "wheel": parts[3], "reason": " ".join(parts[4:])})
        elif len(parts) >= 4 and parts[1] == "driver":
            driver_list.append({"wall": parts[0], "severity": parts[2], "wheel": parts[3]})

    return {
        "events_count": total_events,
        "events": events_list,
        "driver_transitions": driver_list,
        "seconds_by_state": states,
        "raw": stdout_text,
    }


def run_single_replay(bin_path, rows_csv_path, cfg_json=None):
    cmd = [bin_path, rows_csv_path]
    if cfg_json:
        cmd.append(cfg_json)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"replay завершився з кодом {res.returncode}: {res.stderr or res.stdout}")
    parsed = parse_replay_output(res.stdout)
    parsed["stderr"] = res.stderr
    return parsed


def load_sweep_configs(sweep_arg, truck=False):
    """Load sweep configs from either a JSON file path or an inline JSON list of objects."""
    if os.path.isfile(os.path.expanduser(sweep_arg)):
        with open(os.path.expanduser(sweep_arg), encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = json.loads(sweep_arg)
    if not isinstance(data, list) or not data:
        raise ValueError("--sweep очікує непорожній JSON-список конфігів [...]")
    out = []
    for idx, item in enumerate(data, start=1):
        if isinstance(item, dict) and "cfg" in item and isinstance(item["cfg"], dict):
            label = str(item.get("name") or f"Варіант {idx}")
            cfg_dict = dict(item["cfg"])
        elif isinstance(item, dict):
            label = f"Варіант {idx}"
            cfg_dict = dict(item)
        else:
            raise ValueError(f"Елемент #{idx} у --sweep має бути JSON-об'єктом")
        if truck and "vehicle_class" not in cfg_dict:
            cfg_dict["vehicle_class"] = "truck"
        out.append((label, cfg_dict))
    return out


def format_sweep_table(results):
    lines = []
    lines.append(
        f"{'Набір порогів':<26} | {'SHDW':>4} | {'Y/R':>4} | {'GREEN':>6} | {'YELLOW':>6} | {'RED':>5} | Команда cfg"
    )
    lines.append("-" * 110)
    for label, cfg_str, parsed in results:
        st = parsed["seconds_by_state"]
        shdw = sum(1 for ev in parsed["events"] if ev.get("severity") == "SHADOW")
        yr = sum(1 for ev in parsed["events"] if ev.get("severity") in ("YELLOW", "RED"))
        lines.append(
            f"{label:<26} | {shdw:>4} | {yr:>4} | {st.get('GREEN', 0):>6} | "
            f"{st.get('YELLOW', 0):>6} | {st.get('RED', 0):>5} | cfg {cfg_str}"
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="TechBIT: повтор записаної поїздки (USB або microSD) через справжній RuleEngine на ПК"
    )
    parser.add_argument("inputs", nargs="+", help="тека USB-логера, файл microSD telemetry_*.csv або диск SD-картки")
    parser.add_argument("--cfg", default=None, help="JSON із порогами у форматі команди блока `cfg <json>`")
    parser.add_argument("--truck", action="store_true", help="використати клас порогів фури (`vehicle_class: truck`)")
    parser.add_argument("--swap-sides", action="store_true", help="поміняти місцями ліве та праве колесо")
    parser.add_argument("--sweep", default=None, help="шлях до JSON-файлу або JSON-список конфігів для порівняння")
    parser.add_argument("--sweep-truck", action="store_true", help="прогнати 5 готових наборів порогів для калібрування фури")
    parser.add_argument("--rebuild", action="store_true", help="примусово перекомпілювати бінарник replay")
    args = parser.parse_args(argv)

    try:
        bin_path = build_binary(force=args.rebuild)
        lines, sources = export_mod.export_rows(args.inputs, swap_sides=args.swap_sides)
    except (OSError, ValueError, RuntimeError) as exc:
        sys.stderr.write(f"Помилка: {exc}\n")
        return 1

    if not lines:
        sys.stderr.write("Помилка: у записі не знайдено жодного рядка телеметрії.\n")
        return 1

    for kind, src_path in sources:
        label = "microSD" if kind == "sd" else "USB-логер"
        sys.stderr.write(f"Джерело ({label}): {src_path}\n")

    os.makedirs(BUILD_DIR, exist_ok=True)
    fd, rows_path = tempfile.mkstemp(prefix="rows_", suffix=".csv", dir=BUILD_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(export_mod.HEADER + "\n")
            for row_line in lines:
                f.write(row_line + "\n")

        if args.sweep or args.sweep_truck:
            sweep_list = (
                load_sweep_configs(args.sweep, truck=args.truck)
                if args.sweep
                else list(TRUCK_SWEEP_PRESETS)
            )
            results = []
            for label, cfg_dict in sweep_list:
                cfg_str = json.dumps(cfg_dict, separators=(",", ":"))
                parsed = run_single_replay(bin_path, rows_path, cfg_json=cfg_str)
                results.append((label, cfg_str, parsed))
            print(format_sweep_table(results))
            return 0

        cfg_str = merge_cfg_json(args.cfg, truck=args.truck)
        parsed = run_single_replay(bin_path, rows_path, cfg_json=cfg_str)
        if parsed["stderr"]:
            sys.stderr.write(parsed["stderr"])
        sys.stdout.write(parsed["raw"])
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        sys.stderr.write(f"Помилка: {exc}\n")
        return 1
    finally:
        try:
            os.remove(rows_path)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
