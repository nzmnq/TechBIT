"""Realistic Ukrainian truck-fleet payload generator for TechBIT cab_ingest.

Generates payloads matching the EXACT JSON contract emitted by
`firmware/lib/TechBitCabLogic/QueueCodec.cpp` (Spec Section 9.3).
Can be used both programmatically by server demo controls and as a standalone
CLI script (`python tools/cab_ingest/demo_feed.py --url http://127.0.0.1:8787`).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
import threading
import time
from typing import Any, Dict, List, Tuple
import urllib.error
import urllib.request

from .config import DEMO_DEVICE_KEYS


DEMO_TRUCKS: List[Dict[str, Any]] = [
    {
        "dev": "CAB_A1B2C3",
        "key": DEMO_DEVICE_KEYS["CAB_A1B2C3"]["key"],
        "tractor": "TR_001",
        "trailer": "TL_042",
        "route": "Львів → Краковець (М10)",
        "lat": 49.8412,
        "lon": 23.8124,
        "kmh": 81,
        "vbus": 5.04,
        "base_temps": [41.2, 42.1, 44.6, 43.8, 43.5, 44.0, 45.4, 44.8],
    },
    {
        "dev": "CAB_D4E5F6",
        "key": DEMO_DEVICE_KEYS["CAB_D4E5F6"]["key"],
        "tractor": "TR_002",
        "trailer": "TL_019",
        "route": "Рівне → Житомир (М06)",
        "lat": 50.5844,
        "lon": 27.1945,
        "kmh": 76,
        "vbus": 5.02,
        "base_temps": [39.8, 40.4, 42.1, 41.7, 42.0, 42.5, 43.2, 43.0],
    },
    {
        "dev": "CAB_789ABC",
        "key": DEMO_DEVICE_KEYS["CAB_789ABC"]["key"],
        "tractor": "TR_003",
        "trailer": "TL_055",
        "route": "Тернопіль → Стрий (М30)",
        "lat": 49.3812,
        "lon": 24.6421,
        "kmh": 68,
        "vbus": 4.98,
        "base_temps": [38.5, 39.2, 40.9, 41.2, 41.8, 41.1, 42.4, 42.9],
    },
    {
        "dev": "CAB_DEF012",
        "key": DEMO_DEVICE_KEYS["CAB_DEF012"]["key"],
        "tractor": "TR_004",
        "trailer": "TL_088",
        "route": "Київ → Одеса (М05)",
        "lat": 48.7420,
        "lon": 30.2215,
        "kmh": 0,
        "vbus": 5.06,
        "base_temps": [29.4, 29.8, 31.1, 30.8, 30.5, 30.9, 31.4, 31.0],
    },
]

WHEEL_CODES = ("T1-L", "T1-R", "T2-L", "T2-R", "P2-L", "P2-R", "P3-L", "P3-R")

_seq_lock = threading.Lock()
_seq_counter = (int(time.time()) % 90000) + 1000


def _next_rec_id(boot: int = 17) -> str:
    global _seq_counter
    with _seq_lock:
        _seq_counter += 1
        return f"{boot}-{_seq_counter}"


def _build_wheels(
    temps: List[float],
    vibs: List[int] | None = None,
    sevs: List[int] | None = None,
) -> List[Dict[str, Any]]:
    v = vibs or [0] * 8
    s = sevs or [0] * 8
    return [
        {"w": WHEEL_CODES[i], "c": round(temps[i], 1), "vib": v[i], "sev": s[i]}
        for i in range(8)
    ]


def add_heating(payload: Dict[str, Any], before: Dict[str, Any], minutes: int = 10) -> bool:
    """Puts the last minutes before an alarm into the payload, one record a minute as the cab sends them.

    `before` is the truck as the server knows it. The chart then shows how the wheel heated up, not a sudden jump.
    """
    alarm = payload["recs"][-1]
    if len(payload["recs"]) > 1 or not alarm["alarmId"] or not before["last_rec_utc"] or before["severity"] >= 2:
        return False
    end = datetime.strptime(alarm["t"], "%Y-%m-%dT%H:%M:%SZ")
    old = {w["w"]: w["c"] for w in before["wheels"]}
    for left in range(1, minutes):
        share = (1 - left / minutes) ** 2.5
        payload["recs"].insert(0, {
            **alarm,
            "id": _next_rec_id(17),
            "t": (end - timedelta(minutes=left)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "type": "state",
            "alarmId": 0,
            "wheel": "",
            "reason": "NORMAL",
            "wheels": _build_wheels([(old.get(w["w"]) or w["c"]) * (1 - share) + w["c"] * share for w in alarm["wheels"]]),
        })
    return True


def build_seed_batches() -> List[Tuple[str, str, Dict[str, Any]]]:
    """Builds 12 historical telemetry points per truck + one realistic warning on TR_002."""
    now = datetime.now(timezone.utc)
    batches: List[Tuple[str, str, Dict[str, Any]]] = []

    for t_idx, truck in enumerate(DEMO_TRUCKS):
        recs: List[Dict[str, Any]] = []
        base = truck["base_temps"]
        quiet = 10 if t_idx == 0 else 0  # The first truck gets the alarms of the demo: leave time for its wheel to heat up
        for step in range(12):
            ts = (now - timedelta(minutes=(11 - step) * 10 + quiet)).strftime("%Y-%m-%dT%H:%M:%SZ")
            wave = math.sin((step + t_idx) * 0.65) * 1.4
            temps = [round(b + wave + (step * 0.15 if truck["kmh"] > 0 else -step * 0.1), 1) for b in base]
            vibs = [0] * 8
            sevs = [0] * 8
            rec_type = "state"
            wheel = ""
            reason = "NORMAL"
            alarm_id = 0

            # TR_002 gradually builds bearing friction on P2-R in the last 3 points -> realistic YELLOW
            if truck["dev"] == "CAB_D4E5F6" and step >= 9:
                boost = (step - 8) * 10.5  # 52.5 -> 63.0 -> 73.5 C
                temps[5] = round(base[5] + boost, 1)
                vibs[5] = 1 if step < 11 else 2
                if step == 11:
                    sevs[5] = 2
                    rec_type = "alarm"
                    wheel = "P2-R"
                    reason = "TEMP_DELTA_HIGH"
                    alarm_id = 41

            recs.append(
                {
                    "id": _next_rec_id(17 + t_idx),
                    "t": ts,
                    "type": rec_type,
                    "lat": round(truck["lat"] + step * 0.004 * (1 if truck["kmh"] > 0 else 0), 5),
                    "lon": round(truck["lon"] + step * 0.006 * (1 if truck["kmh"] > 0 else 0), 5),
                    "kmh": truck["kmh"],
                    "vbus": truck["vbus"],
                    "tractor": truck["tractor"],
                    "trailer": truck["trailer"],
                    "unbound": False,
                    "alarmId": alarm_id,
                    "wheel": wheel,
                    "reason": reason,
                    "wheels": _build_wheels(temps, vibs, sevs),
                }
            )

        payload = {"v": 1, "dev": truck["dev"], "fw": "3.0.0", "recs": recs}
        batches.append((truck["dev"], truck["key"], payload))

    return batches


def build_scenario_batch(scenario: str) -> List[Tuple[str, str, Dict[str, Any]]]:
    """Generates one or more Spec 9.3 batches for interactive demo controls."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t1 = DEMO_TRUCKS[0]  # TR_001 / TL_042
    t3 = DEMO_TRUCKS[2]  # TR_003 / TL_055

    if scenario == "seed_fleet":
        return build_seed_batches()

    if scenario == "yellow_bearing":
        temps = [41.5, 42.3, 44.8, 44.1, 44.2, 45.0, 74.6, 45.8]
        vibs = [0, 0, 0, 0, 0, 0, 1, 0]
        sevs = [0, 0, 0, 0, 0, 0, 2, 0]
        rec = {
            "id": _next_rec_id(17),
            "t": now,
            "type": "alarm",
            "lat": 49.88210,
            "lon": 23.62140,
            "kmh": 79,
            "vbus": 5.04,
            "tractor": t1["tractor"],
            "trailer": t1["trailer"],
            "unbound": False,
            "alarmId": 51,
            "wheel": "P3-L",
            "reason": "ML_BEARING_IMPULSE",
            "wheels": _build_wheels(temps, vibs, sevs),
        }
        return [(t1["dev"], t1["key"], {"v": 1, "dev": t1["dev"], "fw": "3.0.0", "recs": [rec]})]

    if scenario == "red_brake_lock":
        temps = [41.8, 42.5, 45.1, 44.6, 44.5, 45.2, 106.4, 46.1]
        vibs = [0, 0, 0, 0, 0, 0, 2, 0]
        sevs = [0, 0, 0, 0, 0, 0, 3, 0]
        rec = {
            "id": _next_rec_id(17),
            "t": now,
            "type": "alarm",
            "lat": 49.90340,
            "lon": 23.48920,
            "kmh": 82,
            "vbus": 5.03,
            "tractor": t1["tractor"],
            "trailer": t1["trailer"],
            "unbound": False,
            "alarmId": 52,
            "wheel": "P3-L",
            "reason": "TEMP_CRITICAL_BRAKE",
            "wheels": _build_wheels(temps, vibs, sevs),
        }
        return [(t1["dev"], t1["key"], {"v": 1, "dev": t1["dev"], "fw": "3.0.0", "recs": [rec]})]

    if scenario == "moving_with_red":
        temps = [42.0, 42.7, 45.4, 44.8, 45.0, 45.5, 114.2, 46.8]
        vibs = [0, 0, 0, 0, 0, 0, 2, 0]
        sevs = [0, 0, 0, 0, 0, 0, 3, 0]
        rec = {
            "id": _next_rec_id(17),
            "t": now,
            "type": "moving_with_red",
            "lat": 49.91880,
            "lon": 23.41050,
            "kmh": 54,
            "vbus": 5.02,
            "tractor": t1["tractor"],
            "trailer": t1["trailer"],
            "unbound": False,
            "alarmId": 52,
            "wheel": "P3-L",
            "reason": "TEMP_CRITICAL_BRAKE",
            "wheels": _build_wheels(temps, vibs, sevs),
        }
        return [(t1["dev"], t1["key"], {"v": 1, "dev": t1["dev"], "fw": "3.0.0", "recs": [rec]})]

    if scenario == "rehook_trailer":
        temps = [40.2, 40.9, 43.1, 42.8, 38.4, 38.9, 39.2, 39.0]
        rec = {
            "id": _next_rec_id(19),
            "t": now,
            "type": "trailer_changed",
            "lat": 49.40100,
            "lon": 24.69500,
            "kmh": 12,
            "vbus": 5.01,
            "tractor": t3["tractor"],
            "trailer": "TL_099",
            "unbound": False,
            "alarmId": 0,
            "wheel": "",
            "reason": "NORMAL",
            "wheels": _build_wheels(temps),
        }
        return [(t3["dev"], t3["key"], {"v": 1, "dev": t3["dev"], "fw": "3.0.0", "recs": [rec]})]

    if scenario == "low_vbus":
        temps = [39.1, 39.6, 41.4, 41.0, 41.5, 41.9, 42.6, 42.3]
        rec = {
            "id": _next_rec_id(19),
            "t": now,
            "type": "state",
            "lat": 49.41250,
            "lon": 24.72400,
            "kmh": 71,
            "vbus": 4.42,
            "tractor": t3["tractor"],
            "trailer": t3["trailer"],
            "unbound": False,
            "alarmId": 0,
            "wheel": "",
            "reason": "NORMAL",
            "wheels": _build_wheels(temps),
        }
        return [(t3["dev"], t3["key"], {"v": 1, "dev": t3["dev"], "fw": "3.0.0", "recs": [rec]})]

    if scenario == "recover_all":
        batches: List[Tuple[str, str, Dict[str, Any]]] = []
        for idx, truck in enumerate(DEMO_TRUCKS):
            rec = {
                "id": _next_rec_id(17 + idx),
                "t": now,
                "type": "state",
                "lat": truck["lat"],
                "lon": truck["lon"],
                "kmh": truck["kmh"],
                "vbus": truck["vbus"],
                "tractor": truck["tractor"],
                "trailer": truck["trailer"],
                "unbound": False,
                "alarmId": 0,
                "wheel": "",
                "reason": "NORMAL",
                "wheels": _build_wheels(truck["base_temps"]),
            }
            batches.append((truck["dev"], truck["key"], {"v": 1, "dev": truck["dev"], "fw": "3.0.0", "recs": [rec]}))
        return batches

    raise ValueError(f"Unknown demo scenario: {scenario!r}")


def post_batch(base_url: str, device_key: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/api/ingest"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "X-Device-Key": device_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Send realistic Spec 9.3 fleet telemetry to cab_ingest")
    parser.add_argument("--url", default="http://127.0.0.1:8787", help="Base URL of cab_ingest server")
    parser.add_argument(
        "--scenario",
        default="seed_fleet",
        choices=[
            "seed_fleet",
            "yellow_bearing",
            "red_brake_lock",
            "moving_with_red",
            "rehook_trailer",
            "low_vbus",
            "recover_all",
        ],
        help="Scenario batch to inject",
    )
    parser.add_argument("--loop", type=float, default=0.0, help="If >0, send live heartbeats every N seconds")
    args = parser.parse_args()

    for dev_id, dev_key, payload in build_scenario_batch(args.scenario):
        resp = post_batch(args.url, dev_key, payload)
        print(f"[demo_feed] {dev_id} -> ack={len(resp.get('ack', []))} cfg={resp.get('cfg')}")

    if args.loop > 0:
        print(f"[demo_feed] Streaming live updates every {args.loop:.1f}s (Ctrl+C to stop)...")
        step = 0
        try:
            while True:
                time.sleep(args.loop)
                step += 1
                now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                for idx, truck in enumerate(DEMO_TRUCKS):
                    wave = math.sin((step + idx) * 0.5) * 1.1
                    temps = [round(t + wave, 1) for t in truck["base_temps"]]
                    payload = {
                        "v": 1,
                        "dev": truck["dev"],
                        "fw": "3.0.0",
                        "recs": [
                            {
                                "id": _next_rec_id(17 + idx),
                                "t": now,
                                "type": "state",
                                "lat": round(truck["lat"] + step * 0.001, 5),
                                "lon": round(truck["lon"] + step * 0.0015, 5),
                                "kmh": truck["kmh"],
                                "vbus": truck["vbus"],
                                "tractor": truck["tractor"],
                                "trailer": truck["trailer"],
                                "unbound": False,
                                "alarmId": 0,
                                "wheel": "",
                                "reason": "NORMAL",
                                "wheels": _build_wheels(temps),
                            }
                        ],
                    }
                    resp = post_batch(args.url, truck["key"], payload)
                    print(f"[demo_feed] tick={step} {truck['dev']} ack={resp.get('ack')}")
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
