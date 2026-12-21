"""Tests for the drive logger logic on a synthetic stream (no serial port, no sounds).

Run:  python3 -m unittest discover -s tools/drive_logger -v
"""
import csv
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import drive_logger as dl


def master(n, boot, severity="GREEN", wheel="OK", time_set=True):
    return json.dumps({"type": "techbit_s3_master", "n": n, "boot": boot, "tMs": n * 500, "utc": 1,
                       "timeSet": time_set, "fw": "2.0.0-mvp", "deviceId": "S3_5BCA80",
                       "severity": severity, "wheelCode": wheel, "activeNodes": 2, "nodes": []})


def axle(n, boot, node, side, online=True, temp=30.0, vib=1.0, lost=0, slot=1, flags=0x21, paired=True):
    return json.dumps({"type": "techbit_axle", "n": n, "boot": boot, "tMs": n * 500, "id": node,
                       "slot": slot, "side": side, "paired": paired, "online": online, "seq": n % 256,
                       "flags": flags, "up": 100,
                       "tL": temp, "tR": temp, "vL": vib, "vR": vib, "pkL": 2.0, "pkR": 2.0,
                       "crL": 2.5, "crR": 2.5, "fL": 120, "fR": 120, "kL": 3.1, "kR": 3.1,
                       "hfL": 0.2, "hfR": 0.2, "tonL": 4.0, "tonR": 4.0, "lowL": 0.8, "lowR": 0.8,
                       "zL": 0.5, "zR": 0.0, "bL": True, "bR": False, "yMs": 0, "rMs": 0,
                       "yLatch": False, "rLatch": False, "hotR": False, "reason": "NORMAL",
                       "rx": n * 3, "lost": lost, "resync": 0})


class Harness:
    def __init__(self, share=False):
        self.tmp = tempfile.mkdtemp(prefix="techbit_logger_test_")
        self.out = os.path.join(self.tmp, "out")
        self.share = os.path.join(self.tmp, "share") if share else None
        os.makedirs(self.out)
        self.sent = []
        self.said = []
        self.sounds = dl.Sounds(enabled=False)
        self.logger = dl.DriveLogger(self.out, self.share, self.sounds, self.sent.append, self.said.append)
        self.wall = datetime(2026, 12, 6, 14, 0, 0, tzinfo=timezone(timedelta(hours=2)))
        self.mono = 1000.0
        self.logger.on_connect(self.mono)

    def advance(self, seconds):
        self.wall += timedelta(seconds=seconds)
        self.mono += seconds
        self.logger.tick(self.mono)

    def feed(self, line):
        self.logger.feed_line(line, self.wall, self.mono)

    def second(self, n, boot=7, **kw):
        """One second of a healthy two-module stream; n is the first line counter used."""
        self.feed(master(n, boot, **{k: v for k, v in kw.items() if k in ("severity", "wheel", "time_set")}))
        self.feed(axle(n + 1, boot, "C3_9FA080", "L", **{k: v for k, v in kw.items() if k in ("temp", "lost")}))
        self.feed(axle(n + 2, boot, "C3_9F6FE8", "R", online=kw.get("right_online", True)))
        self.advance(1.0)

    def sessions(self):
        return sorted(os.listdir(self.out))

    def read_csv(self, name):
        with open(os.path.join(self.out, name, "wheels.csv"), newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def read_session(self, name):
        with open(os.path.join(self.out, name, "session.json"), encoding="utf-8") as f:
            return json.load(f)

    def cleanup(self):
        self.logger.close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class DriveLoggerTest(unittest.TestCase):
    def setUp(self):
        self.h = Harness(share=True)
        self.addCleanup(self.h.cleanup)

    def test_records_raw_and_one_csv_row_per_single_sensor_wheel(self):
        h = self.h
        for i in range(5):
            h.second(1 + i * 3)
        h.logger.close()

        self.assertEqual(len(h.sessions()), 1)
        name = h.sessions()[0]
        self.assertTrue(name.endswith("_boot0007"), name)

        with open(os.path.join(h.out, name, "raw.jsonl"), encoding="utf-8") as f:
            raw = [json.loads(x) for x in f]
        self.assertEqual(len(raw), 15)
        self.assertEqual(json.loads(raw[0]["line"])["type"], "techbit_s3_master")
        self.assertTrue(raw[0]["t"].startswith("2026-12-06T14:00:00"))

        rows = h.read_csv(name)
        self.assertEqual(len(rows), 10)                      # 2 modules x 5 s, one row each
        self.assertEqual({r["wheel"] for r in rows}, {"T1-L", "T1-R"})
        self.assertEqual(rows[0]["temp_c"], "30.0")
        self.assertEqual(rows[0]["z_score"], "0.5")           # module's own (left) channel

        summary = h.read_session(name)
        self.assertEqual(summary["usb_lost_lines"], 0)
        self.assertEqual(summary["device"]["deviceId"], "S3_5BCA80")
        self.assertEqual(summary["nodes"]["C3_9FA080"]["seconds_online"], 5)
        # Closed recording is copied to the shared folder
        self.assertTrue(os.path.isfile(os.path.join(h.share, name, "wheels.csv")))

    def test_two_channel_node_gives_left_and_right_rows(self):
        h = self.h
        h.feed(master(1, 3))
        h.feed(axle(2, 3, "C3_AAAAAA", "B", flags=0x03, paired=False))
        h.logger.close()
        rows = h.read_csv(h.sessions()[0])
        self.assertEqual([r["wheel"] for r in rows], ["T1-L", "T1-R"])
        self.assertEqual(rows[1]["z_score"], "0.0")

    def test_counter_gap_is_counted_as_usb_loss(self):
        h = self.h
        h.second(1)
        h.second(10)            # lines 4..9 never arrived
        h.logger.close()
        self.assertEqual(h.read_session(h.sessions()[0])["usb_lost_lines"], 6)

    def test_new_boot_starts_a_new_recording(self):
        h = self.h
        h.second(1, boot=7)
        h.second(4, boot=7)
        h.feed("ESP-ROM:esp32s3-20210327")
        h.feed("rst:0x1 (POWERON),boot:0xa (SPI_FAST_FLASH_BOOT)")
        h.advance(1.0)
        h.second(1, boot=8)
        h.logger.close()
        names = h.sessions()
        self.assertEqual(len(names), 2)
        self.assertTrue(names[0].endswith("_boot0007"))
        self.assertTrue(names[1].endswith("_boot0008"))
        # Boot loader text belongs to the new recording, nothing is dropped
        with open(os.path.join(h.out, names[1], "raw.jsonl"), encoding="utf-8") as f:
            self.assertIn("ESP-ROM", f.readline())

    def test_boot_change_without_boot_banner_also_splits(self):
        h = self.h
        h.second(1, boot=7)
        h.second(1, boot=9)
        h.logger.close()
        self.assertEqual(len(h.sessions()), 2)

    def test_sets_device_clock_and_asks_status_once(self):
        h = self.h
        h.second(1, time_set=False)
        self.assertEqual(h.sent[0], "json")
        self.assertTrue(h.sent[1].startswith("time "))
        self.assertGreater(int(h.sent[1].split()[1]), 1700000000)
        h.feed(json.dumps({"type": "techbit_time", "n": 4, "boot": 7, "utc": 1796565600,
                           "iso": "2026-12-06T12:00:00Z"}))
        h.second(5, time_set=True)
        h.second(8, time_set=True)
        self.assertEqual(h.sent.count("status"), 1)
        self.assertEqual(sum(1 for c in h.sent if c.startswith("time ")), 1)
        h.logger.close()
        self.assertEqual(h.read_session(h.sessions()[0])["device_clock_set"]["iso"], "2026-12-06T12:00:00Z")

    def test_silent_stream_plays_fail_then_recover(self):
        h = self.h
        h.second(1)
        self.assertEqual(h.sounds.played, [])
        h.advance(2.0)
        self.assertEqual(h.sounds.played, [])                 # 3 s since the last line: not yet stale
        h.advance(2.0)
        self.assertEqual(h.sounds.played, [("fail", 1)])
        h.advance(10.0)
        self.assertEqual(h.sounds.played, [("fail", 1)])      # no repeat before 30 s
        h.advance(25.0)
        self.assertEqual(h.sounds.played, [("fail", 1), ("fail", 1)])
        h.second(4)
        self.assertEqual(h.sounds.played[-1], ("recover", 1))

    def test_lost_node_plays_fail_and_names_the_node(self):
        h = self.h
        h.second(1)
        h.second(4, right_online=False)
        self.assertEqual(h.sounds.played, [("fail", 1)])
        self.assertTrue(any("C3_9F6FE8" in text for text in h.said))
        h.second(7, right_online=True)
        self.assertEqual(h.sounds.played[-1], ("recover", 1))

    def test_node_that_was_never_online_is_not_a_failure(self):
        h = self.h
        h.second(1, right_online=False)
        h.second(4, right_online=False)
        self.assertEqual(h.sounds.played, [])

    def test_alarm_sounds_once_per_escalation(self):
        h = self.h
        h.second(1)
        h.second(4, severity="YELLOW", wheel="T1-R")
        h.second(7, severity="YELLOW", wheel="T1-R")
        self.assertEqual(h.sounds.played, [("alarm", 1)])
        h.second(10, severity="RED", wheel="T1-R")
        self.assertEqual(h.sounds.played, [("alarm", 1), ("alarm", 2)])
        h.second(13, severity="GREEN")
        self.assertEqual(len(h.sounds.played), 2)
        h.logger.close()
        alarms = h.read_session(h.sessions()[0])["alarms"]
        self.assertEqual([a["severity"] for a in alarms], ["YELLOW", "RED", "GREEN"])

    def test_no_recording_is_created_without_data(self):
        h = self.h
        h.advance(30.0)
        h.logger.close()
        self.assertEqual(h.sessions(), [])
        self.assertEqual(h.sounds.played, [])

    def test_old_firmware_without_boot_field_still_records(self):
        h = self.h
        h.feed('{"type":"techbit_s3_master","severity":"GREEN","wheelCode":"OK","nodes":[]}')
        h.advance(dl.BOOT_WAIT_S + 1)
        h.feed('{"type":"techbit_s3_master","severity":"GREEN","wheelCode":"OK","nodes":[]}')
        h.logger.close()
        self.assertEqual(len(h.sessions()), 1)
        self.assertTrue(h.sessions()[0].endswith("_bootUNK"))

    def test_rebuild_recreates_tables_from_raw(self):
        h = self.h
        for i in range(3):
            h.second(1 + i * 3)
        h.logger.close()
        name = h.sessions()[0]
        out = os.path.join(h.tmp, "rebuilt")

        class Args:
            session = os.path.join(h.out, name)

        Args.out = out
        self.assertEqual(dl.rebuild(Args), 0)
        with open(os.path.join(out, name, "wheels.csv"), newline="", encoding="utf-8") as f:
            self.assertEqual(len(list(csv.DictReader(f))), 6)

    def test_records_main_module_v2_four_wheels_and_alarms(self):
        h = self.h
        pkt1 = json.dumps({
            "type": "techbit_main_v2", "n": 1, "boot": 12, "tMs": 5000, "fw": "2.4.0-mvp",
            "deviceId": "M2_112233", "role": "trailer", "asset": "TL_042",
            "axleTotal": 3, "ax1": 1, "ax2": 3, "severity": "GREEN", "wheelCode": "OK",
            "axles": [
                {"slot": 3, "tL": 41.2, "tR": 42.0, "vL": 1.1, "vR": 1.2,
                 "kL": 3.0, "kR": 3.1, "hfL": 0.22, "hfR": 0.24, "zL": 0.4, "zR": 0.5,
                 "flags": 3, "reason": "NORMAL"},
                {"slot": 5, "tL": 43.0, "tR": 43.5, "vL": 1.0, "vR": 1.1,
                 "kL": 2.9, "kR": 3.0, "hfL": 0.20, "hfR": 0.21, "zL": 0.2, "zR": 0.3,
                 "flags": 3, "reason": "NORMAL"},
            ],
        })
        pkt2 = json.dumps({
            "type": "techbit_main_v2", "n": 2, "boot": 12, "tMs": 6000, "fw": "2.4.0-mvp",
            "deviceId": "M2_112233", "role": "trailer", "asset": "TL_042",
            "axleTotal": 3, "ax1": 1, "ax2": 3, "severity": "RED", "wheelCode": "P3-L",
            "axles": [
                {"slot": 3, "tL": 41.2, "tR": 42.0, "vL": 1.1, "vR": 1.2,
                 "kL": 3.0, "kR": 3.1, "hfL": 0.22, "hfR": 0.24, "zL": 0.4, "zR": 0.5,
                 "flags": 3, "reason": "NORMAL"},
                {"slot": 5, "tL": 104.5, "tR": 44.0, "vL": 7.1, "vR": 1.1,
                 "kL": 6.4, "kR": 3.0, "hfL": 0.85, "hfR": 0.21, "zL": 8.2, "zR": 0.3,
                 "flags": 3, "reason": "TEMP_CRITICAL_BRAKE"},
            ],
        })
        h.feed(pkt1)
        h.advance(1.0)
        h.feed(pkt2)
        h.advance(1.0)
        h.logger.close()

        name = h.sessions()[0]
        self.assertTrue(name.endswith("_boot0012"))
        rows = h.read_csv(name)
        self.assertEqual(len(rows), 8)  # 4 wheels x 2 seconds
        self.assertEqual({r["wheel"] for r in rows}, {"P1-L", "P1-R", "P3-L", "P3-R"})
        self.assertEqual(rows[6]["wheel"], "P3-L")
        self.assertEqual(rows[6]["temp_c"], "104.5")
        self.assertEqual(rows[6]["severity"], "RED")
        self.assertEqual(h.sounds.played, [("alarm", 2)])
        self.assertTrue(any(c.startswith("time ") for c in h.sent))

    def test_records_direct_c3_node_single_and_dual_sensor(self):
        h = self.h
        single = json.dumps({
            "type": "techbit_c3_node", "mcu": "ESP32-C3", "nodeId": "C3_9FA080", "slot": 1,
            "logMode": "fft", "sampleRateHz": 10000, "tsMs": 12000,
            "left": {"rmsMv": 24.5, "rmsMmS": 1.10, "peakMmS": 3.1, "crest": 2.8,
                     "kurtosis": 3.2, "hfEnergy": 0.64, "bandLow": 0.25, "tonality": 2.1,
                     "dcOffsetMv": 1650.0, "fDomHz": 220, "clip": False, "tempC": 0.0, "rh": 0.0, "shtOk": False},
            "right": {"rmsMv": 24.5, "rmsMmS": 1.10, "peakMmS": 3.1, "crest": 2.8,
                      "kurtosis": 3.2, "hfEnergy": 0.64, "bandLow": 0.25, "tonality": 2.1,
                      "dcOffsetMv": 1650.0, "fDomHz": 220, "clip": False, "tempC": 0.0, "rh": 0.0, "shtOk": False},
        })
        h.feed(single)
        h.advance(1.0)
        h.logger.close()

        self.assertEqual(len(h.sessions()), 1)
        name = h.sessions()[0]
        self.assertTrue(name.endswith("_bootUNK"))
        rows = h.read_csv(name)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["wheel"], "T1-L")
        self.assertEqual(rows[0]["vib_rms"], "1.1")
        self.assertEqual(rows[0]["kurtosis"], "3.2")
        self.assertEqual(h.read_session(name)["device"]["nodeId"], "C3_9FA080")

    def test_windows_port_lookup_and_busy_error_detection(self):
        from types import SimpleNamespace
        from unittest import mock

        fake_port = SimpleNamespace(device="COM5", vid=dl.ESPRESSIF_VID)
        fake_other = SimpleNamespace(device="COM3", vid=0x1234)
        fake_lp = SimpleNamespace(comports=lambda: [fake_other, fake_port])

        with mock.patch.object(dl, "IS_WINDOWS", True), \
             mock.patch.dict("sys.modules", {"serial": mock.MagicMock(), "serial.tools": mock.MagicMock(list_ports=fake_lp), "serial.tools.list_ports": fake_lp}):
            self.assertEqual(dl.find_port(), "COM5")
            self.assertEqual(dl.find_port(explicit="com5"), "COM5")
            self.assertIsNone(dl.find_port(explicit="COM9"))
            self.assertTrue(dl.port_is_present("com5"))
            self.assertFalse(dl.port_is_present("COM9"))

        self.assertTrue(dl._is_busy_port_error(PermissionError("could not open port 'COM5': PermissionError(13, 'Access is denied.')")))
        self.assertTrue(dl._is_busy_port_error(OSError("Resource temporarily unavailable / lock")))
        self.assertFalse(dl._is_busy_port_error(OSError("FileNotFoundError")))


if __name__ == "__main__":
    unittest.main()
