#!/usr/bin/env python3
"""Whole-system checks: real firmware on the simulated truck. Takes about a minute.

    python3 build.py && python3 tests/test_sim.py
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
RUN = "0 warm 15\n0 drive on\n"
SCENARIOS = {  # name: (seconds, script)
    "normal": (1500, RUN),
    "same_a": (150, RUN),
    "same_b": (150, RUN),
    "brake_caliper": (1300, RUN + "60 wheel 5 stuck 0.5\n60 wheel 5 pos 0.05\n60 wheel 4 pos 0.05\n"),
    "brake_beam": (1300, RUN + "60 wheel 5 stuck 0.5\n60 wheel 5 pos 0.95\n60 wheel 4 pos 0.95\n"),
    "axle_drag": (800, RUN + "60 wheel 4 stuck 0.5\n60 wheel 4 pos 0.05\n60 wheel 5 stuck 0.5\n60 wheel 5 pos 0.05\n"),
    "descent": (1300, RUN + "0 param retarder_kw 0\n60 road descent\n61 road descent\n62 road descent\n"),
    "open_wire": (420, RUN + "200 wheel 5 tccut 1\n"),
    "norm_kept": (660, RUN + "600 bat cut 1\n610 bat cut 0\n"),
    "lte_gap": (900, RUN + "90 lte off\n480 lte on\n"),
    "ble_cut": (420, RUN + "120 ble cut 1\n240 ble cut 0\n"),
    "ble_jam": (420, RUN + "120 ble jam 55\n240 ble jam 0\n"),
    "foreign": (400, RUN + "60 foreign on\n"),
    "rehitch": (420, RUN + "120 drive off\n190 hitch none\n220 hitch 2\n240 drive on\n"),
    "power_cut": (240, RUN + "100 bat cut 1\n110 bat cut 0\n"),
    "bearing_bad": (400, RUN + "0 watch 3\n300 wheel 3 bearing 0.9\n"),
    "bearing_early": (560, RUN + "0 watch 3\n300 wheel 3 bearing 0.3\n"),
    "cobble": (560, RUN + "150 road cobble\n"),
    "screen": (580, RUN + "100 cab button 120\n101 cab knob -1\n102 cab hold knob\n105.5 cab release knob\n130 cab button 120\n145 cab button 120\n"
               "150 drive off\n525 cab hold button\n525.3 cab release button\n545 cab button 120\n565 cab plug 0\n"),
    "power_sag": (240, RUN + "100 bat sag 16\n160 bat sag 0\n"),
}
OUT = {}


class Trip:
    def __init__(self, raw: bytes) -> None:
        self.digest = hashlib.sha1(raw).hexdigest()
        self.hist, self.events, self.states, self.screen = [], [], [], b""
        f = io.BytesIO(raw)
        while len(head := f.read(5)) == 5:
            size, kind = struct.unpack("<Ic", head)
            body = f.read(size)
            if kind == b"S":
                self.screen = body
            elif kind in b"HLJ":
                {b"H": self.hist, b"L": self.events, b"J": self.states}[kind].append(json.loads(body))

    def sev(self, level: int, src: str = "cab"):
        """When the driver (or a module) first saw this level, or None."""
        return next((e["t"] for e in self.events if e["kind"] == "sev" and e["src"] == src and int(e["text"][0]) >= level), None)

    def posts(self):
        return [(e["t"], json.loads(e["text"].split(" ", 1)[1])) for e in self.events if e["kind"] == "http" and e["text"].startswith("200")]

    def at(self, t: float):
        return min(self.hist, key=lambda h: abs(h["t"] - t))


def run(name: str) -> Trip:
    until, script = SCENARIOS[name]
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
        f.write("".join(sorted(script.splitlines(True), key=lambda l: float(l.split()[0]))))
        f.flush()
        r = subprocess.run([str(HERE / "build" / "device_sim"), "--build", str(HERE / "build"), "--script", f.name, "--until", str(until),
                            "--epoch", "1790000000", "--state-every", "20"], capture_output=True, timeout=300)
    if r.returncode or b"bad command" in r.stderr:
        raise RuntimeError(f"{name}: {r.stderr.decode()}")
    return Trip(r.stdout)


def setUpModule() -> None:
    with ThreadPoolExecutor(max(2, min(5, (os.cpu_count() or 4) - 3))) as ex:
        OUT.update(zip(SCENARIOS, ex.map(run, SCENARIOS)))


class Normal(unittest.TestCase):
    def test_no_false_alarm(self):
        self.assertIsNone(OUT["normal"].sev(2))

    def test_sensor_follows_the_metal(self):
        h = OUT["normal"].hist[-1]
        for axles, base in ((h["tr"]["axles"], {1: 0, 2: 2}), (h["tl"]["axles"], {3: 4, 5: 8})):
            for ax in axles:
                for side in (0, 1):
                    seat = h["w"][base[ax["slot"]] + side][1]
                    self.assertLess(abs(ax["w"][side]["t"] - seat), 4, ax["slot"])

    def test_cab_knows_speed_and_place(self):
        h = OUT["normal"].hist[-1]
        self.assertLess(abs(h["cab"]["kmh"] - h["kmh"]), 3)

    def test_server_gets_records(self):
        p = OUT["normal"].posts()
        self.assertGreater(len(p), 20)
        self.assertEqual(len(p[-1][1]["recs"][-1]["wheels"]), 8)

    def test_same_seed_same_trip(self):
        self.assertEqual(OUT["same_a"].digest, OUT["same_b"].digest)

    def test_cab_hears_both_modules(self):
        h = OUT["normal"].at(400)
        self.assertEqual((h["cab"]["tractor"]["link"], h["cab"]["trailer"]["link"]), (1, 1))


class Faults(unittest.TestCase):
    def test_dragging_brake_reaches_the_driver(self):
        near, far = OUT["brake_caliper"].sev(2), OUT["brake_beam"].sev(2)
        self.assertIsNotNone(near)
        self.assertTrue(far is None or far > near + 60, (near, far))
        self.assertEqual(OUT["brake_caliper"].at(near + 10)["cab"]["wheel"], "P1-R")

    def test_long_descent_is_not_a_fault(self):
        o = OUT["descent"]
        self.assertGreater(max(w[1] for h in o.hist for w in h["w"]), 100)  # brakes only, no retarder
        self.assertIsNone(o.sev(2))

    def test_dragging_axle_is_compared_with_the_other_one(self):
        o = OUT["axle_drag"]
        self.assertIsNotNone(o.sev(2))
        axle = next(a for a in o.hist[-1]["tl"]["axles"] if a["slot"] == 3)
        self.assertEqual(axle["reason"], "AXLE_TEMP_HIGH")
        self.assertEqual(o.hist[-1]["cab"]["trailer"]["link"], 1)

    def test_wheel_norm_survives_a_power_cut(self):
        def learned(t):
            s = next(s for s in reversed(OUT["norm_kept"].states) if s["t"] <= t)
            return [w["n"] for a in s["dev"]["trailer1"]["fw"]["axles"] for w in a["w"]]
        before, after = learned(600), learned(660)
        self.assertGreater(min(before), 300)
        self.assertTrue(all(b - a < 70 for b, a in zip(before, after)), (before, after))

    def test_open_thermocouple_is_not_an_alarm(self):
        o = OUT["open_wire"]
        self.assertIsNone(o.sev(2))
        axle = next(a for a in o.hist[-1]["tl"]["axles"] if a["slot"] == 3)
        self.assertEqual(axle["flags"] & 0x30, 0x20)  # FLAG_RIGHT_OPEN, not FLAG_LEFT_OPEN

    def test_queue_survives_an_lte_gap(self):
        ids = [r["id"] for _, p in OUT["lte_gap"].posts() for r in p["recs"]]
        n = sorted(int(i.split("-")[1]) for i in ids)
        self.assertEqual(n, list(range(1, n[-1] + 1)))
        self.assertGreater(OUT["lte_gap"].posts()[-1][0], 800)

    def test_silent_trailer_is_noticed_and_comes_back(self):
        for name in ("ble_cut", "ble_jam"):
            with self.subTest(name):
                o = OUT[name]
                self.assertGreaterEqual(o.at(235)["cab"]["trailer"]["link"], 2)
                self.assertEqual(o.hist[-1]["cab"]["trailer"]["link"], 1)

    def test_foreign_truck_changes_nothing(self):
        h = OUT["foreign"].hist[-1]["cab"]
        self.assertEqual((h["trailer"]["id"], h["trailer"]["link"], h["prompt"]), ("B20100", 1, 0))

    def test_new_trailer_is_offered(self):
        self.assertTrue(any(h["cab"]["prompt"] for h in OUT["rehitch"].hist if h["t"] > 240))

    def test_power_cut_restarts_everything(self):
        o = OUT["power_cut"]
        s = next(s for s in o.states if s["t"] > 101)
        end = o.states[-1]["dev"]
        self.assertEqual(end["tractor"]["boots"], 2)
        self.assertEqual(o.hist[-1]["cab"]["tractor"]["link"], 1)
        self.assertEqual(o.hist[-1]["cab"]["trailer"]["link"], 1)
        self.assertLess(s["t"], 130)

    def test_sag_is_survived(self):
        o = OUT["power_sag"]
        self.assertEqual(o.hist[-1]["cab"]["trailer"]["link"], 1)
        self.assertIsNone(o.sev(2))


class Vibration(unittest.TestCase):
    def test_worn_bearing_reaches_the_driver(self):
        o = OUT["bearing_bad"]
        self.assertIsNotNone(o.sev(2))
        self.assertGreater(o.sev(2), 300)
        self.assertLess(o.sev(2), 380)
        self.assertEqual(o.at(o.sev(2) + 6)["cab"]["wheel"], "T2-R")

    def test_first_pits_are_felt_but_wake_nobody(self):
        o = OUT["bearing_early"]
        self.assertIsNone(o.sev(2))
        kurt = [next(a for a in h["tr"]["axles"] if a["slot"] == 2)["w"] for h in o.hist if h["t"] > 320]
        self.assertGreater(sum(w[1]["kurt"] for w in kurt), 1.3 * sum(w[0]["kurt"] for w in kurt))

    def test_cobbles_shake_both_sides_and_wake_nobody(self):
        self.assertIsNone(OUT["cobble"].sev(2))

    def test_the_wave_on_the_page_is_alive(self):
        waves = [s["scope"]["mv"] for s in OUT["bearing_bad"].states if s["t"] > 60]
        self.assertTrue(all(max(map(abs, w)) > 1 for w in waves))
        self.assertEqual(len({str(w) for w in waves}), len(waves))


class Screen(unittest.TestCase):
    def cab(self, t: float) -> dict:
        return min(OUT["screen"].states, key=lambda s: abs(s["t"] - t))["dev"]["cab"]

    def test_three_second_hold_opens_the_service_menu(self):
        self.assertEqual(self.cab(120)["fw"]["screen"], 6)
        self.assertEqual(self.cab(140)["fw"]["screen"], 3)
        self.assertEqual(self.cab(160)["fw"]["screen"], 1)

    def test_parked_screen_goes_dark_and_the_first_touch_only_wakes_it(self):
        dark, woken, menu = self.cab(520), self.cab(540), self.cab(560)
        self.assertEqual((dark["fw"]["off"], dark["bl"]), (1, 0))
        self.assertEqual((woken["fw"]["off"], woken["fw"]["screen"]), (0, 1))
        self.assertGreater(woken["bl"], 0)
        self.assertEqual(menu["fw"]["screen"], 3)

    def test_unplugged_screen_is_black(self):
        self.assertEqual(self.cab(580)["bl"], 0)
        self.assertEqual(set(OUT["screen"].screen), {0})


if __name__ == "__main__":
    if not (HERE / "build" / "device_sim").is_file():
        sys.exit("Спершу зберіть: python3 build.py")
    unittest.main()
