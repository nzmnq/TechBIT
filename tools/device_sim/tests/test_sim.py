#!/usr/bin/env python3
"""Whole-system checks: real firmware on the simulated truck. Takes about a minute.

    python3 build.py && python3 tests/test_sim.py
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import io
from itertools import groupby
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
EPOCH = 1790000000  # the trip starts at this second
RUN = "0 warm 15\n0 drive on\n"


def flapping(start: int) -> str:
    """Four minutes with a loose thermocouple. It stays cut."""
    return "".join(f"{t} wheel 1 tccut {t % 2}\n" for t in range(start, start + 240))


HUM = "180 wheel 1 bearing 0.95\n200 wheel 1 pos 0.05\n200 cruise 50\n"  # red from 186, the module is calm from 267


SCENARIOS = {  # name: (seconds, script)
    "loose_later": (3980, RUN + "0 hitch none\n" + flapping(3660)),  # after a quiet hour. The longest one starts first
    "normal": (1500, RUN),
    "same_a": (150, RUN),
    "same_b": (150, RUN),
    "brake_caliper": (1300, RUN + "60 wheel 7 stuck 0.5\n60 wheel 7 pos 0.05\n60 wheel 6 pos 0.05\n"),
    "brake_beam": (1300, RUN + "60 wheel 7 stuck 0.5\n60 wheel 7 pos 0.95\n60 wheel 6 pos 0.95\n"),
    "axle_drag": (800, RUN + "60 wheel 6 stuck 0.5\n60 wheel 6 pos 0.05\n60 wheel 7 stuck 0.5\n60 wheel 7 pos 0.05\n"),
    "descent": (1300, RUN + "0 param retarder_kw 0\n60 road descent\n61 road descent\n62 road descent\n"),
    "open_wire": (500, RUN + "135 wheel 1 tccut 1\n200 wheel 7 tccut 1\n400 wheel 1 tccut 0\n"),
    "loose_wire": (380, RUN + flapping(60)),
    "late_trailer": (450, RUN + "0 ble cut 1\n135 wheel 1 knockcut 1\n300 ble cut 0\n"),
    "deaf_axle": (640, RUN + "135 wheel 0 knockcut 1\n135 wheel 1 knockcut 1\n420 road cobble\n"),
    "strangers": (320, RUN + "65 cli cab set tractor A10F01\n65 cli cab set trailer B20200\n"  # the cab has never heard these two
                  "130 cli cab set tractor A10F00\n195 cli cab set trailer B20100\n"),
    "no_sky": (250, RUN + "0 gnss off\n90 gnss on\n150 gnss off\n"),
    "norm_kept": (660, RUN + "600 bat cut 1\n610 bat cut 0\n"),
    "lte_gap": (900, RUN + "90 lte off\n480 lte on\n"),
    "ble_cut": (420, RUN + "120 ble cut 1\n240 ble cut 0\n"),
    "ble_jam": (420, RUN + "120 ble jam 55\n240 ble jam 0\n"),
    "foreign": (400, RUN + "60 foreign on\n"),
    "rehitch": (420, RUN + "120 drive off\n190 hitch none\n220 hitch 2\n240 drive on\n"),
    "power_cut": (240, RUN + "100 bat cut 1\n110 bat cut 0\n"),
    "bearing_bad": (500, RUN + "0 watch 3\n300 wheel 3 bearing 0.9\n380 wheel 3 bearing 0\n455 cab press 120\n480 cli tractor relearn\n"),
    "held_red": (500, RUN + "180 wheel 1 bearing 0.95\n200 wheel 1 pos 0.05\n200 cruise 50\n340 cab press 120\n400 ign off\n"),
    "dark_held": (420, RUN + HUM + "300 cab plug 0\n310 cab plug 1\n390 cab press 120\n"),
    "dark_red": (420, RUN + HUM + "230 cab plug 0\n290 cab plug 1\n"),
    "bearing_early": (560, RUN + "0 watch 3\n300 wheel 3 bearing 0.3\n"),
    "cobble": (560, RUN + "150 road cobble\n"),
    "screen": (580, RUN + "100 cab button 120\n101 cab knob -1\n102 cab hold knob\n105.5 cab release knob\n130 cab button 120\n145 cab button 120\n"
               "150 drive off\n525 cab hold button\n525.3 cab release button\n545 cab button 120\n565 cab plug 0\n"),
    "power_sag": (240, RUN + "100 bat sag 16\n160 bat sag 0\n"),
}
VIBRATION = {"ML_BEARING_IMPULSE", "BASELINE_ZSCORE_DRIFT", "VIB_SPIKE"}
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

    def recs(self):
        """What the server got: (when, record), in the order the cab wrote the records."""
        return sorted(((t, r) for t, p in self.posts() for r in p["recs"]), key=lambda x: [int(n) for n in x[1]["id"].split("-")])

    def at(self, t: float):
        return min(self.hist, key=lambda h: abs(h["t"] - t))


def wheel(rec: dict, code: str) -> dict:
    return next(w for w in rec["wheels"] if w["w"] == code)


def written(rec: dict) -> float:
    """Second of the trip in which the cab wrote the record, by its own date."""
    return datetime.fromisoformat(rec["t"].replace("Z", "+00:00")).timestamp() - EPOCH


def run(name: str) -> Trip:
    until, script = SCENARIOS[name]
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
        f.write("".join(sorted(script.splitlines(True), key=lambda l: float(l.split()[0]))))
        f.flush()
        r = subprocess.run([str(HERE / "build" / "device_sim"), "--build", str(HERE / "build"), "--script", f.name, "--until", str(until),
                            "--epoch", str(EPOCH), "--state-every", "20"], capture_output=True, timeout=300)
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
        for axles, base in ((h["tr"]["axles"], {1: 0, 2: 2}), (h["tl"]["axles"], {4: 6, 5: 8})):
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
        self.assertEqual(OUT["brake_caliper"].at(near + 10)["cab"]["wheel"], "P2-R")

    def test_long_descent_is_not_a_fault(self):
        o = OUT["descent"]
        self.assertGreater(max(w[1] for h in o.hist for w in h["w"]), 100)  # brakes only, no retarder
        self.assertIsNone(o.sev(2))

    def test_dragging_axle_is_compared_with_the_other_one(self):
        o = OUT["axle_drag"]
        self.assertIsNotNone(o.sev(2))
        axle = next(a for a in o.hist[-1]["tl"]["axles"] if a["slot"] == 4)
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
        self.assertEqual(o.states[-1]["dev"]["cab"]["buzUs"], 0)  # not a sound in the whole trip
        self.assertEqual({r["type"] for _, r in o.recs()}, {"state"})
        axle = next(a for a in o.hist[-1]["tl"]["axles"] if a["slot"] == 4)
        self.assertEqual(axle["flags"] & 0x30, 0x20)  # FLAG_RIGHT_OPEN, not FLAG_LEFT_OPEN

    def test_cut_wire_and_its_repair_reach_the_server_at_once(self):
        for at, code, cut in ((135, "T1-R", True), (200, "P2-R", True), (400, "T1-R", False)):
            with self.subTest(at):
                told = min((t for t, r in OUT["open_wire"].recs() if t > at and ("open" in wheel(r, code)) == cut), default=math.inf)
                self.assertLess(told - at, 15)  # a module speaks every 5 s, the modem rests 5 s after an upload

    def test_loose_wire_does_not_flood_the_server(self):
        for name, start in (("loose_wire", 60), ("loose_later", 3660)):
            with self.subTest(name):
                recs = [r for _, r in OUT[name].recs() if written(r) >= start]
                # The cab hears about 40 changes in 4 minutes. Enough: a record a minute as always, 4 more at once, then one more a minute
                self.assertGreater(len(recs), 5)
                self.assertLessEqual(len(recs), 5 + 4 + 4)
                self.assertIn("open", wheel(recs[-1], "T1-R"))  # cut for good a minute before the last upload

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


class Records(unittest.TestCase):
    def pictures(self, name: str) -> list:
        """Tractor, trailer and number of wheels in the records, once for each change."""
        return [k for k, _ in groupby((r["tractor"], r["trailer"], len(r["wheels"])) for _, r in OUT[name].recs())]

    def test_records_have_names_and_wheels_from_the_first_one(self):
        self.assertEqual(self.pictures("normal"), [("TR_01", "TL_001", 8)])

    def test_silent_trailer_keeps_the_name_it_told_before(self):
        self.assertEqual(self.pictures("late_trailer"), [("TR_01", "TL_001", 4), ("TR_01", "TL_001", 8)])

    def test_module_that_never_spoke_has_no_name(self):
        ours = ("TR_01", "TL_001", 8)
        self.assertEqual(self.pictures("strangers"), [ours, ("", "?", 0), ("TR_01", "?", 4), ours])

    def test_no_name_is_made_up(self):
        known = {(tractor, trailer) for tractor in ("", "TR_01") for trailer in ("?", "TL_001")}
        got = {name: {(r["tractor"], r["trailer"]) for _, r in o.recs()} - known for name, o in OUT.items()}
        self.assertEqual({name: made_up for name, made_up in got.items() if made_up}, {})

    def test_first_record_has_the_date_and_the_speed(self):
        for name, first in (("normal", "2-1"), ("power_cut", "3-1")):  # the start, and the power is back on the road
            with self.subTest(name):
                o = OUT[name]
                got, rec = next(x for x in o.recs() if x[1]["id"] == first)
                self.assertTrue(0 < written(rec) < got, rec["t"])
                self.assertGreater(o.at(written(rec))["kmh"], 40)  # the truck drives, so 0 would be wrong
                self.assertAlmostEqual(rec["kmh"], o.at(written(rec))["kmh"], delta=5)

    def test_speed_without_satellites_is_unknown(self):
        o = OUT["no_sky"]
        recs = [r for _, r in o.recs()]
        self.assertEqual({r["kmh"] for r in recs if not 90 < written(r) < 160}, {-1})  # 0 would mean that the truck stands
        self.assertEqual([abs(r["kmh"] - o.at(written(r))["kmh"]) < 5 for r in recs if 100 < written(r) < 150], [True])

    def test_waiting_for_satellites_costs_the_server_no_time(self):
        for name in ("normal", "no_sky"):
            self.assertLess(OUT[name].recs()[0][0], 70, name)  # the cab uploads for the first time after a minute anyway


class Vibration(unittest.TestCase):
    def test_worn_bearing_reaches_the_driver(self):
        o = OUT["bearing_bad"]
        self.assertIsNotNone(o.sev(2))
        self.assertGreater(o.sev(2), 300)
        self.assertLess(o.sev(2), 380)
        self.assertEqual(o.at(o.sev(2) + 6)["cab"]["wheel"], "T2-R")

    def test_bearing_alarm_never_comes_with_normal_vibration(self):
        alarm = [(r["reason"], wheel(r, "T2-R")["vib"]) for _, r in OUT["bearing_bad"].recs() if r["wheels"] and wheel(r, "T2-R")["sev"] >= 2]
        self.assertGreaterEqual(len(alarm), 3)  # the last one is written after the repair, when the alarm is only held
        self.assertEqual({reason for reason, _ in alarm}, {"ML_BEARING_IMPULSE"})
        self.assertNotIn(0, [vib for _, vib in alarm])

    def test_cut_knock_sensor_is_reported_and_wakes_nobody(self):
        o = OUT["late_trailer"]
        found = next(h["t"] for h in o.hist if h["tr"] and h["tr"]["axles"][0]["w"][1]["mute"])
        silent = [(t, [w["w"] for w in r["wheels"] if w.get("silent")]) for t, r in o.recs()]
        n = sum(1 for _, codes in silent if not codes)
        self.assertEqual([codes for _, codes in silent[n:]], [["T1-R"]] * len(silent[n:]))
        self.assertLess(min((t for t, _ in silent[n:]), default=math.inf) - found, 15)
        self.assertEqual({w["sev"] for _, r in o.recs() for w in r["wheels"]}, {0})
        self.assertIsNone(o.sev(1))
        self.assertFalse([r["id"] for _, r in OUT["normal"].recs() for w in r["wheels"] if "silent" in w])

    def test_both_cut_knock_sensors_of_an_axle_are_reported(self):
        o = OUT["deaf_axle"]
        marks = [[w["mute"] for a in h["tr"]["axles"] for w in a["w"]] for h in o.hist if h["tr"]]
        self.assertEqual([m for m, _ in groupby(marks)], [[0, 0, 0, 0], [1, 1, 0, 0]])
        self.assertEqual([w["w"] for w in o.recs()[-1][1]["wheels"] if w.get("silent")], ["T1-L", "T1-R"])
        self.assertIsNone(o.sev(1))  # not even on cobbles, where the other axle has nobody to be compared with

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


class HeldAlarm(unittest.TestCase):
    """A bearing hums, then its sensor slides away and the driver slows down: the module is calm, the bearing is not."""
    def cab(self, start: float, end: float) -> set:
        cabs = [h["cab"] for h in OUT["held_red"].hist if start <= h["t"] < end]
        return {(c["sev"], c["wheel"], c["screen"], c.get("held")) for c in cabs}

    def sound(self, start: int, end: int) -> float:
        """Seconds with the buzzer on."""
        on = {round(s["t"]): s["dev"]["cab"]["buzUs"] for s in OUT["held_red"].states}
        return (on[end] - on[start]) * 1e-6

    def test_red_waits_for_the_driver_without_the_siren(self):
        o = OUT["held_red"]
        calm = next(e["t"] for e in o.events if e["kind"] == "sev" and e["src"] == "tractor" and e["text"][0] == "0")
        self.assertAlmostEqual(calm, 267, delta=1)  # the module lets go after 60 s of calm, whatever the cab does
        self.assertEqual(self.cab(275, 340), {(3, "T1-R", 2, 1)})
        self.assertGreater(self.sound(200, 260), 20)  # the siren sounds 250 ms of every 600
        self.assertLess(self.sound(280, 340), 1)  # one short reminder at most

    def test_yellow_follows_in_silence_until_the_ignition_goes_off(self):
        self.assertEqual(self.cab(345, 410), {(2, "T1-R", 1, 1)})  # off at 400, and 10 s more to be sure
        self.assertEqual(self.cab(425, 500), {(0, "OK", 1, 0)})
        self.assertEqual(self.sound(340, 500), 0)

    def test_relearn_ends_the_yellow_too(self):
        self.assertEqual([OUT["bearing_bad"].at(t)["cab"]["sev"] for t in (450, 475, 490)], [3, 2, 0])

    def test_server_sees_the_same_as_the_driver(self):
        recs = [(r, wheel(r, "T1-R")) for _, r in OUT["held_red"].recs() if r["wheels"]]
        self.assertEqual([sev for sev, _ in groupby(w["sev"] for _, w in recs)][:3], [0, 3, 2])
        alarm = {(r["wheel"], r["alarmId"], r["reason"] in VIBRATION, w["vib"] > 0) for r, w in recs if w["sev"]}
        self.assertEqual(alarm, {("T1-R", 1, True, True)})


class DarkScreen(unittest.TestCase):
    """The cab lives on a USB charger. When that goes off with the engine, an unanswered red alarm has to come back."""
    def test_red_comes_back_with_the_power(self):
        for name, on, end in (("dark_held", 310, 388), ("dark_red", 290, 420)):  # it was calm before the cut, or got calm in the dark
            with self.subTest(name):
                cabs = [h["cab"] for h in OUT[name].hist if on + 5 <= h["t"] < end]
                self.assertGreater(len(cabs), 10)
                self.assertEqual({(c["sev"], c["wheel"], c["screen"], c["held"]) for c in cabs}, {(3, "T1-R", 2, 1)})

    def test_server_never_hears_that_all_is_well(self):
        for name in ("dark_held", "dark_red"):
            with self.subTest(name):
                recs = [r for _, r in OUT[name].recs() if r["id"].startswith("3-")]
                self.assertIn("moving_with_red", {r["type"] for r in recs})  # the truck did not stop for it
                self.assertEqual({r["wheel"] for r in recs}, {"T1-R"})
                self.assertEqual(recs[0]["alarmSev"], 3)

    def test_answer_after_the_restart_leaves_check_the_bearing(self):
        c = OUT["dark_held"].hist[-1]["cab"]
        self.assertEqual((c["sev"], c["wheel"], c["screen"], c["held"]), (2, "T1-R", 1, 1))


class Countdown(unittest.TestCase):
    def test_seconds_until_the_module_ends_the_alarm_are_true(self):
        o = OUT["held_red"]
        red = [(h["t"], h["tr"]["cfg"]["calmMs"], a["rCalm"]) for h in o.hist if h["tr"] for a in h["tr"]["axles"] if a["slot"] == 1 and a["r"]]
        end = next(e["t"] for e in o.events if e["kind"] == "sev" and e["src"] == "tractor" and e["t"] > red[-1][0])
        told = [t + (calm - quiet) / 1000 for t, calm, quiet in red if quiet]
        self.assertGreater(len(told), 5)
        self.assertLess(max(abs(t - end) for t in told), 3)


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
