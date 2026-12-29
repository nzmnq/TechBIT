"""Tests for the drive logger logic on a synthetic stream (no serial port, no sounds).

Run:  python3 -m unittest discover -s tools/drive_logger -v
"""
import base64
import csv
import hashlib
import json
import os
import shutil
import socket
import struct
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone

import client_report as crep
import drive_logger as dl
import live_server as ls
import report as rep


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

    def test_stage2_health_capture_and_auto_report_md_with_exact_stats(self):
        h = self.h
        # 10 seconds with Stage 2 health block, paired L/R single-sensor nodes, moving flags,
        # varied RMS/kurtosis/HF/temp, one pothole event, and one YELLOW alarm escalation
        for i in range(10):
            n = 1 + i * 3
            t_ms = (i + 1) * 1000
            m_obj = {
                "type": "techbit_s3_master", "n": n, "boot": 21, "tMs": t_ms, "utc": 1796565600 + i,
                "timeSet": True, "fw": "2.4.0-mvp", "deviceId": "S3_5BCA80",
                "vehicleClass": "crossover", "tractorId": "SANTA_FE_MVP",
                "severity": "YELLOW" if i >= 8 else "GREEN",
                "wheelCode": "T1-R" if i >= 8 else "OK",
                "activeNodes": 2, "nodes": [],
                "health": {
                    "can": {"rx": (i + 1) * 20, "dropped": 1 if i >= 5 else 0, "busOff": 0, "rxMissed": 0, "rxOverrun": 0},
                    "maxLoopMs": 12 + (i if i < 7 else 25),
                    "freeHeap": 220000 - i * 1000,
                    "sd": "OK",
                    "nodes": {
                        "C3_9FA080": {"rx": (i + 1) * 10, "lost": 0, "resync": 0, "offlineSec": 0},
                        "C3_9F6FE8": {"rx": (i + 1) * 10, "lost": 1, "resync": 0, "offlineSec": 2},
                    },
                },
            }
            v_l = 0.50 + i * 0.10         # 0.50 .. 1.40
            v_r = 1.00 + i * 0.20         # 1.00 .. 2.80 -> exact 2.00x ratio on every second!
            t_l = 30.0 + i * 0.5          # 30.0 .. 34.5
            t_r = 35.0 + i * 1.0          # 35.0 .. 44.0 -> delta_T = 5.0 .. 9.5
            a_l = {
                "type": "techbit_axle", "n": n + 1, "boot": 21, "tMs": t_ms, "id": "C3_9FA080",
                "slot": 1, "side": "L", "paired": True, "online": True, "seq": i + 1,
                "flags": 0x21, "up": 100 + i,
                "tL": t_l, "tR": t_l, "vL": v_l, "vR": v_l, "pkL": 2.0, "pkR": 2.0,
                "crL": 3.0, "crR": 3.0, "fL": 180, "fR": 180, "kL": 2.8 + i * 0.2, "kR": 2.8,
                "hfL": 0.60 + i * 0.02, "hfR": 0.60, "tonL": 2.0, "tonR": 2.0, "lowL": 0.4, "lowR": 0.4,
                "zL": 0.4, "zR": 0.0, "bL": True, "bR": False, "mvL": i >= 2, "mvR": False,
                "silL": False, "silR": False, "yMs": 0, "rMs": 0, "yLatch": False, "rLatch": False,
                "hotR": False, "reason": "POTHOLE_GUARD" if i == 3 else "NORMAL",
                "rx": (i + 1) * 10, "lost": 0, "resync": 0, "offlineSec": 0,
            }
            a_r = dict(a_l)
            a_r.update({
                "n": n + 2, "id": "C3_9F6FE8", "side": "R",
                "tL": t_r, "tR": t_r, "vL": v_r, "vR": v_r,
                "kL": 3.0 + i * 0.3, "hfL": 0.65 + i * 0.02,
                "zL": 1.2 + i * 0.3, "mvL": i >= 2,
                "reason": "ML_BEARING_IMPULSE" if i >= 8 else "NORMAL",
                "lost": 1, "offlineSec": 2,
            })
            h.feed(json.dumps(m_obj))
            h.feed(json.dumps(a_l))
            h.feed(json.dumps(a_r))
            h.advance(1.0)

        h.logger.close()
        name = h.sessions()[0]
        sess_dir = os.path.join(h.out, name)

        # Verify Stage 2 health persisted into session.json
        summary = h.read_session(name)
        health = summary["health"]
        self.assertIsNotNone(health)
        self.assertEqual(health["samples"], 10)
        self.assertEqual(health["can"]["rx"], 200)
        self.assertEqual(health["can"]["dropped"], 1)
        self.assertEqual(health["max_loop_ms_peak"], 37)
        self.assertEqual(health["min_free_heap"], 211000)
        self.assertEqual(health["sd"], "OK")
        self.assertEqual(health["nodes"]["C3_9F6FE8"]["offlineSec"], 2)
        self.assertEqual(summary["nodes"]["C3_9F6FE8"]["offline_sec"], 2)

        # Verify report.md AND client_report.html created automatically and copied to share_dir
        report_path = os.path.join(sess_dir, "report.md")
        client_path = os.path.join(sess_dir, "client_report.html")
        self.assertTrue(os.path.isfile(report_path))
        self.assertTrue(os.path.isfile(client_path))
        self.assertTrue(os.path.isfile(os.path.join(h.share, name, "report.md")))
        self.assertTrue(os.path.isfile(os.path.join(h.share, name, "client_report.html")))
        with open(report_path, encoding="utf-8") as f:
            md = f.read()
        self.assertIn("Звіт поїздки TechBIT", md)
        self.assertIn("`T1-L`", md)
        self.assertIn("`T1-R`", md)
        self.assertIn("37 мс", md)
        self.assertIn("POTHOLE_GUARD", md)
        self.assertIn("ML_BEARING_IMPULSE", md)
        self.assertIn("Лише в русі", md)

        # Verify exact structured math via analyze_session
        stats = rep.analyze_session(sess_dir)
        self.assertAlmostEqual(stats["wheels"]["T1-L"]["rms"]["p50"], 0.95, places=3)
        self.assertAlmostEqual(stats["wheels"]["T1-L"]["rms"]["max"], 1.40, places=3)
        self.assertAlmostEqual(stats["axles"]["T1"]["vib_ratio"]["p50"], 2.00, places=3)
        self.assertAlmostEqual(stats["axles"]["T1"]["delta_temp_c"]["max"], 9.5, places=2)
        self.assertEqual(stats["axles"]["T1"]["paired_seconds"], 10)

        # Verify standalone `report` CLI command works on existing recording (with custom --out)
        custom_md = os.path.join(h.tmp, "custom_report.md")
        rc = dl.main(["report", sess_dir, "--out", custom_md])
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.isfile(custom_md))

        # Verify `rebuild` also generates report.md
        rebuilt_out = os.path.join(h.tmp, "rebuilt_s2")
        rc2 = dl.main(["rebuild", sess_dir, "--out", rebuilt_out])
        self.assertEqual(rc2, 0)
        self.assertTrue(os.path.isfile(os.path.join(rebuilt_out, name, "report.md")))

    def test_report_handles_empty_and_legacy_stage1_session_gracefully(self):
        tmp_sess = os.path.join(self.h.tmp, "legacy_sess")
        os.makedirs(tmp_sess)
        with open(os.path.join(tmp_sess, "wheels.csv"), "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=dl.CSV_COLUMNS).writeheader()
        md = rep.generate_report_markdown(tmp_sess)
        self.assertIn("немає рядків коліс", md)
        self.assertIn("Дані `health` відсутні", md)
        self.assertEqual(dl.main(["report", os.path.join(self.h.tmp, "does_not_exist")]), 1)


def _ws_masked_frame(payload_bytes, opcode=0x1, mask=b"\x37\xfa\x21\x3d"):
    length = len(payload_bytes)
    first = 0x80 | (opcode & 0x0F)
    if length < 126:
        hdr = struct.pack("!BB", first, 0x80 | length)
    elif length < 65536:
        hdr = struct.pack("!BBH", first, 0x80 | 126, length)
    else:
        hdr = struct.pack("!BBQ", first, 0x80 | 127, length)
    masked = bytes(payload_bytes[i] ^ mask[i & 3] for i in range(length))
    return hdr + mask + masked


def _ws_read_server_frame(sock):
    def _exact(n):
        buf = bytearray()
        while len(buf) < n:
            c = sock.recv(n - len(buf))
            if not c:
                raise EOFError("socket closed")
            buf.extend(c)
        return bytes(buf)

    b0, b1 = _exact(2)
    opcode = b0 & 0x0F
    length = b1 & 0x7F
    if length == 126:
        length = struct.unpack("!H", _exact(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", _exact(8))[0]
    payload = _exact(length) if length > 0 else b""
    return opcode, payload


class LiveStreamServerTest(unittest.TestCase):
    def setUp(self):
        self.commands = []
        self.cmd_evt = threading.Event()

        def _on_cmd(cmd):
            self.commands.append(cmd)
            self.cmd_evt.set()

        self.srv = ls.LiveStreamServer(
            port=0,
            on_command=_on_cmd,
            status_provider=lambda: {"connected": True, "severity": "GREEN"},
        )
        self.port = self.srv.start()
        self.addCleanup(self.srv.stop)

    def _connect_ws(self, origin=None):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=3.0)
        key = base64.b64encode(b"0123456789abcdef").decode("ascii")
        req = (
            "GET /ws HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
        )
        if origin is not None:
            req += f"Origin: {origin}\r\n"
        req += "\r\n"
        s.sendall(req.encode("ascii"))
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = s.recv(1024)
            if not chunk:
                break
            resp += chunk
        return s, resp.decode("iso-8859-1", errors="replace"), key

    def test_origin_security_rejects_remote_site_and_allows_localhost(self):
        # Cross-site origin MUST be rejected with 403
        s_bad, resp_bad, _ = self._connect_ws(origin="https://evil.example.com")
        s_bad.close()
        self.assertTrue(resp_bad.startswith("HTTP/1.1 403"), resp_bad)

        # Sandboxed iframe Origin: null MUST be rejected with 403
        s_null, resp_null, _ = self._connect_ws(origin="null")
        s_null.close()
        self.assertTrue(resp_null.startswith("HTTP/1.1 403"), resp_null)

        # Local workbench origin http://localhost:5050 MUST succeed with RFC 6455 accept key
        s_ok, resp_ok, key = self._connect_ws(origin="http://localhost:5050")
        self.addCleanup(s_ok.close)
        expected_accept = base64.b64encode(hashlib.sha1((key + ls.WS_GUID).encode("ascii")).digest()).decode("ascii")
        self.assertTrue(resp_ok.startswith("HTTP/1.1 101"), resp_ok)
        self.assertIn(f"Sec-WebSocket-Accept: {expected_accept}", resp_ok)

    def test_health_endpoint_returns_json(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=3.0)
        self.addCleanup(s.close)
        s.sendall(f"GET /health HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nOrigin: http://localhost:5050\r\n\r\n".encode("ascii"))
        raw = b""
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            raw += chunk
        head, body = raw.split(b"\r\n\r\n", 1)
        self.assertIn(b"200 OK", head)
        self.assertIn(b"Access-Control-Allow-Origin: http://localhost:5050", head)
        payload = json.loads(body.decode("utf-8"))
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["port"], self.port)
        self.assertEqual(payload["severity"], "GREEN")

    def test_broadcast_medium_frames_ping_pong_and_bidirectional_commands(self):
        s, resp, _ = self._connect_ws(origin="http://127.0.0.1:5050")
        self.addCleanup(s.close)
        self.assertTrue(resp.startswith("HTTP/1.1 101"))

        # Wait briefly until client is registered
        deadline = time.monotonic() + 2.0
        while self.srv.client_count() < 1 and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.srv.client_count(), 1)

        # Broadcast a >200-byte JSON line (exercises RFC 6455 16-bit extended length framing!)
        big_line = json.dumps({"type": "techbit_s3_master", "pad": "x" * 260, "n": 42})
        self.srv.broadcast_line(big_line)
        op, payload = _ws_read_server_frame(s)
        self.assertEqual(op, 0x1)
        self.assertEqual(payload.decode("utf-8"), big_line)

        # Send Ping -> expect Pong with identical payload
        s.sendall(_ws_masked_frame(b"hb", opcode=0x9))
        op_pong, pong_payload = _ws_read_server_frame(s)
        self.assertEqual(op_pong, 0xA)
        self.assertEqual(pong_payload, b"hb")

        # Send plain CLI command AND JSON {"cmd": ...} command AND rejected multiline injection
        s.sendall(_ws_masked_frame(b"status"))
        self.assertTrue(self.cmd_evt.wait(timeout=2.0))
        self.cmd_evt.clear()
        s.sendall(_ws_masked_frame(b'{"cmd": "pilot silent on"}'))
        self.assertTrue(self.cmd_evt.wait(timeout=2.0))
        # Malicious multi-line injection must be silently dropped by sanitize_command
        self.assertIsNone(ls.sanitize_command("status\nrelearn"))
        self.assertIsNone(ls.sanitize_command("x" * 300))
        self.assertEqual(self.commands, ["status", "pilot silent on"])

        # Clean close handshake
        s.sendall(_ws_masked_frame(b"", opcode=0x8))
        op_close, _ = _ws_read_server_frame(s)
        self.assertEqual(op_close, 0x8)

    def test_slow_client_queue_drops_oldest_without_blocking_broadcast(self):
        s, resp, _ = self._connect_ws()
        self.addCleanup(s.close)
        self.assertTrue(resp.startswith("HTTP/1.1 101"))
        deadline = time.monotonic() + 2.0
        while self.srv.client_count() < 1 and time.monotonic() < deadline:
            time.sleep(0.02)

        t0 = time.monotonic()
        for i in range(400):
            self.srv.broadcast_line(f'{{"n":{i}}}')
        elapsed = time.monotonic() - t0
        # Must stay non-blocking (< 0.5 s for 400 lines even if client never reads!)
        self.assertLess(elapsed, 0.5)

    def test_audit_hardening_origin_injection_ws_protocol_and_exclusive_bind(self):
        # 1. CR/LF injection, userinfo, bad port, path, empty string, non-loopback all rejected
        bad_origins = [
            "",
            "null",
            "http://localhost:5050\nSet-Cookie: x=1",
            "http://localhost:5050\rX-Injected: 1",
            "http://evil.com@localhost:5050",
            "http://localhost:5050.evil.com",
            "http://localhost:99999",
            "http://localhost/foo?bar=1",
            "https://127.0.0.1.evil.com",
        ]
        for bad in bad_origins:
            self.assertFalse(ls.is_allowed_origin(bad), f"Must reject origin: {bad!r}")
        self.assertEqual(ls.parse_allowed_origin("http://localhost:5050"), "http://localhost:5050")
        self.assertEqual(ls.parse_allowed_origin("http://[::1]:5050"), "http://[::1]:5050")
        self.assertTrue(ls.is_allowed_origin(None))

        # 2. Empty Origin header & duplicate Origin header rejected over socket
        s_empty, resp_empty, _ = self._connect_ws(origin="")
        s_empty.close()
        self.assertTrue(resp_empty.startswith("HTTP/1.1 403"), resp_empty)

        s_dup = socket.create_connection(("127.0.0.1", self.port), timeout=2.0)
        key = base64.b64encode(b"0123456789abcdef").decode("ascii")
        s_dup.sendall((
            f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
            "Origin: https://evil.com\r\nOrigin: http://localhost:5050\r\n"
            f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii"))
        resp_dup = s_dup.recv(1024).decode("iso-8859-1", errors="replace")
        s_dup.close()
        self.assertTrue(resp_dup.startswith("HTTP/1.1 400"), resp_dup)

        # 3. Non-ASCII Sec-WebSocket-Key returns 400 cleanly (no unhandled UnicodeEncodeError)
        s_key = socket.create_connection(("127.0.0.1", self.port), timeout=2.0)
        s_key.sendall((
            f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
            "Upgrade: websocket\r\nConnection: keep-alive, Upgrade\r\n"
            "Sec-WebSocket-Key: \xff\xfe\xfd\xfc\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode("iso-8859-1"))
        resp_key = s_key.recv(1024).decode("iso-8859-1", errors="replace")
        s_key.close()
        self.assertTrue(resp_key.startswith("HTTP/1.1 400"), resp_key)

        # 4. Wrong Sec-WebSocket-Version returns 426 Upgrade Required
        s_ver = socket.create_connection(("127.0.0.1", self.port), timeout=2.0)
        s_ver.sendall((
            f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
            f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 8\r\n\r\n"
        ).encode("ascii"))
        resp_ver = s_ver.recv(1024).decode("iso-8859-1", errors="replace")
        s_ver.close()
        self.assertTrue(resp_ver.startswith("HTTP/1.1 426"), resp_ver)

        # 5. Double-bind on the same port must fail with OSError (no silent hijack on Windows)
        dup_srv = ls.LiveStreamServer(port=self.port)
        with self.assertRaises(OSError):
            dup_srv.start()

        # 6. Command sanitizer blocks C1 CSI and Unicode line separators, and enforces <= 255 ASCII
        self.assertIsNone(ls.sanitize_command("status\x9b31m"))
        self.assertIsNone(ls.sanitize_command("status\u2028relearn"))
        self.assertIsNone(ls.sanitize_command("a" * 256))
        self.assertEqual(ls.sanitize_command("a" * 255), "a" * 255)

    def test_report_audit_edge_cases_parked_ratio_silent_inf_and_main_v2_nodes(self):
        tmp = tempfile.mkdtemp(prefix="techbit_rep_edge_")
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        csv_path = os.path.join(tmp, "wheels.csv")
        # Parked low RMS (0.05 vs 0.08 < 0.25 floor), silent sensor pair, offline row with latched reason,
        # inf in numeric field, and unmapped U-L/U-R pair
        rows = [
            {"t_laptop": "2026-12-22T10:00:00.100+02:00", "t_device_ms": "1000", "node_id": "C3_1",
             "slot": "1", "wheel": "T1-L", "side": "L", "online": "True", "vib_rms": "0.05",
             "kurtosis": "3.0", "hf_energy": "0.5", "temp_c": "30.0", "moving": "False",
             "sensor_silent": "False", "reason": "NORMAL", "can_rx": "inf"},
            {"t_laptop": "2026-12-22T10:00:00.100+02:00", "t_device_ms": "1000", "node_id": "C3_2",
             "slot": "1", "wheel": "T1-R", "side": "R", "online": "True", "vib_rms": "0.08",
             "kurtosis": "3.0", "hf_energy": "0.5", "temp_c": "31.0", "moving": "False",
             "sensor_silent": "False", "reason": "NORMAL", "can_rx": "10"},
            {"t_laptop": "2026-12-22T10:00:01.100+02:00", "t_device_ms": "2000", "node_id": "C3_1",
             "slot": "1", "wheel": "T1-L", "side": "L", "online": "True", "vib_rms": "2.00",
             "kurtosis": "3.0", "hf_energy": "0.5", "temp_c": "30.0", "moving": "True",
             "sensor_silent": "True", "reason": "SENSOR_WEAK_SIGNAL", "can_rx": "11"},
            {"t_laptop": "2026-12-22T10:00:01.100+02:00", "t_device_ms": "2000", "node_id": "C3_2",
             "slot": "1", "wheel": "T1-R", "side": "R", "online": "True", "vib_rms": "0.40",
             "kurtosis": "3.0", "hf_energy": "0.5", "temp_c": "31.0", "moving": "True",
             "sensor_silent": "False", "reason": "NORMAL", "can_rx": "11"},
            # Offline row with latched reason MUST NOT inflate reason_counts
            {"t_laptop": "2026-12-22T10:00:02.100+02:00", "t_device_ms": "3000", "node_id": "C3_1",
             "slot": "1", "wheel": "T1-L", "side": "L", "online": "False", "vib_rms": "2.00",
             "kurtosis": "3.0", "hf_energy": "0.5", "temp_c": "30.0", "moving": "False",
             "sensor_silent": "False", "reason": "ML_BEARING_IMPULSE", "can_rx": "11"},
        ]
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=dl.CSV_COLUMNS)
            w.writeheader()
            for r in rows:
                w.writerow(r)

        stats = rep.analyze_session(tmp)
        # Parked ratio clamped >= 1.0 (not 0.08/0.25 = 0.32!) and silent pair neutralized to 1.0
        self.assertEqual(stats["axles"]["T1"]["vib_ratio"]["min"], 1.0)
        self.assertEqual(stats["axles"]["T1"]["vib_ratio"]["max"], 1.0)
        # Offline latched reason excluded from reason_counts
        self.assertNotIn("ML_BEARING_IMPULSE", stats["reason_counts"])
        self.assertEqual(stats["reason_counts"].get("SENSOR_WEAK_SIGNAL"), 1)
        # No crash on "inf" in can_rx
        self.assertEqual(stats["nodes"]["C3_1"]["can_rx"], 11)


class ClientReportTest(unittest.TestCase):
    def setUp(self):
        self.h = Harness(share=True)
        self.addCleanup(self.h.cleanup)

    def test_vibration_only_silent_run_honest_disclosure_and_no_jargon(self):
        h = self.h
        for i in range(8):
            n = 1 + i * 3
            t_ms = (i + 1) * 1000
            m_obj = {
                "type": "techbit_s3_master", "n": n, "boot": 31, "tMs": t_ms, "utc": 1798588800 + i,
                "timeSet": True, "fw": "2.4.0-mvp", "deviceId": "S3_5BCA80",
                "vehicleClass": "truck", "tractorId": "DAF_XF_105",
                "severity": "GREEN", "wheelCode": "OK", "activeNodes": 2, "nodes": [],
            }
            a1 = {
                "type": "techbit_axle", "n": n + 1, "boot": 31, "tMs": t_ms, "id": "C3_111111",
                "slot": 4, "side": "B", "paired": False, "online": True, "seq": i + 1, "flags": 0x03, "up": 50 + i,
                "tL": 0.0, "tR": 0.0, "vL": 1.10, "vR": 1.20, "pkL": 2.4, "pkR": 2.5,
                "crL": 2.2, "crR": 2.2, "fL": 140, "fR": 145, "kL": 3.0, "kR": 3.1,
                "hfL": 0.25, "hfR": 0.27, "tonL": 2.0, "tonR": 2.0, "lowL": 0.5, "lowR": 0.5,
                "zL": 0.3, "zR": 0.4, "bL": True, "bR": True, "mvL": True, "mvR": True,
                "silL": False, "silR": False, "yMs": 0, "rMs": 0, "yLatch": False, "rLatch": False,
                "reason": "POTHOLE_GUARD" if i == 4 else "NORMAL",
                "rx": i + 1, "lost": 0, "resync": 0,
            }
            a2 = dict(a1)
            a2.update({"n": n + 2, "id": "C3_222222", "slot": 5, "vL": 1.05, "vR": 1.12, "reason": "NORMAL"})
            h.feed(json.dumps(m_obj))
            if i == 0:
                h.logger.note_command("pilot silent on")
            h.feed(json.dumps(a1))
            h.feed(json.dumps(a2))
            h.advance(1.0)
        h.logger.close()

        sess_dir = os.path.join(h.out, h.sessions()[0])
        stats = rep.analyze_session(sess_dir)
        self.assertFalse(stats["temp_active"])
        self.assertTrue(stats["silent_mode"])
        self.assertEqual(stats["pothole_events"], 1)
        out_html = os.path.join(h.tmp, "polonne_client.html")
        rc = dl.main([
            "client-report", sess_dir, "--out", out_html,
            "--fleet", "АТП Полонне",
            "--vehicle", "DAF XF 105 + Schmitz",
            "--route", "Полонне — Шепетівка (58 км)",
            "--notes", "Тестове встановлення на 2-гу та 3-тю осі причепа",
            "--contact", "Матвій · wheelguard.pp.ua",
        ])
        self.assertEqual(rc, 0)
        with open(out_html, encoding="utf-8") as f:
            doc = f.read()

        self.assertIn("УСІ КОЛЕСА В НОРМІ", doc)
        self.assertIn("АТП Полонне", doc)
        self.assertIn("DAF XF 105 + Schmitz", doc)
        self.assertIn("НАПІВПРИЧІП", doc)
        self.assertIn("підйомна", doc)
        self.assertIn("датчики температури ступиць не підключались", doc)
        self.assertIn("в тихому режимі збору даних", doc)
        self.assertIn("відфільтрувала дорожні удари / ями (1 епізод)", doc)
        # Temperature column MUST be hidden when temp sensors were not connected
        self.assertNotIn("<th>Температура (пік)</th>", doc)
        # Zero engineering / internal jargon leakage
        for forbidden in (
            "kurtosis", "hf_energy", "POTHOLE_GUARD", "ML_BEARING_IMPULSE",
            "TEMP_CRITICAL_BRAKE", "CAN bus-off", "ESP32", "RuleEngine",
            "z_score", "студент", "курсова",
        ):
            self.assertNotIn(forbidden, doc)

    def test_red_alarm_with_temperature_imbalance_and_xss_escaping(self):
        h = self.h
        pkt = json.dumps({
            "type": "techbit_main_v2", "n": 1, "boot": 42, "tMs": 5000, "fw": "2.4.0-mvp",
            "deviceId": "M2_112233", "role": "trailer", "asset": "TL_042",
            "axleTotal": 3, "ax1": 2, "ax2": 3, "severity": "RED", "wheelCode": "P3-L",
            "axles": [
                {"slot": 4, "tL": 41.0, "tR": 42.0, "vL": 1.1, "vR": 1.2,
                 "kL": 3.0, "kR": 3.1, "hfL": 0.22, "hfR": 0.24, "zL": 0.4, "zR": 0.5,
                 "flags": 3, "reason": "NORMAL"},
                {"slot": 5, "tL": 104.5, "tR": 44.0, "vL": 7.1, "vR": 1.1,
                 "kL": 6.4, "kR": 3.0, "hfL": 0.85, "hfR": 0.21, "zL": 8.2, "zR": 0.3,
                 "flags": 3, "reason": "TEMP_CRITICAL_BRAKE"},
            ],
        })
        h.feed(pkt)
        h.advance(1.0)
        h.logger.close()

        sess_dir = os.path.join(h.out, h.sessions()[0])
        doc = crep.generate_client_report_html(
            sess_dir,
            fleet='<script>alert("xss")</script>',
            notes='" onclick="evil()',
        )
        self.assertIn("ПОТРІБНА ПЕРЕВІРКА", doc)
        self.assertIn("<th>Температура (пік)</th>", doc)
        self.assertIn("104 °C", doc)
        self.assertIn("критичний перегрів гальма або ступиці", doc)
        self.assertIn("ліве сильніше", doc)
        # XSS payloads MUST be escaped
        self.assertNotIn("<script>alert", doc)
        self.assertIn("&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;", doc)
        self.assertNotIn('" onclick="evil()', doc)
        self.assertIn("&quot; onclick=&quot;evil()", doc)

    def test_empty_session_and_missing_dir_handled_cleanly(self):
        empty_dir = os.path.join(self.h.tmp, "empty_client_sess")
        os.makedirs(empty_dir)
        with open(os.path.join(empty_dir, "wheels.csv"), "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=dl.CSV_COLUMNS).writeheader()
        doc = crep.generate_client_report_html(empty_dir)
        self.assertIn("НЕДОСТАТНЬО ДАНИХ", doc)
        self.assertEqual(dl.main(["client-report", os.path.join(self.h.tmp, "nope")]), 1)

    def test_sd_card_root_auto_detects_newest_s3_master_v1_1_csv_without_clock(self):
        sd_root = os.path.join(self.h.tmp, "fake_sd")
        log_dir = os.path.join(sd_root, "techbit", "log_000")
        os.makedirs(log_dir)

        s3_hdr = (
            "utc_iso,uptime_ms,severity,wheel_code,node_id,slot,from_trailer,"
            "temp_l_c,temp_r_c,vib_l_mms,vib_r_mms,freq_l_hz,freq_r_hz,flags,"
            "side,crest_l,crest_r,kurt_l,kurt_r,hf_l,hf_r,z_l,z_r,"
            "moving_l,moving_r,silent_l,silent_r,reason\n"
        )
        # Older boot 10
        with open(os.path.join(log_dir, "telemetry_b00010.csv"), "w", encoding="utf-8") as f:
            f.write(s3_hdr)
            f.write("1970-01-01T00:00:00Z,1000,GREEN,OK,C3_111111,4,1,0.0,0.0,1.00,1.05,120,120,0x03,B,2.1,2.1,3.0,3.0,0.2,0.2,0.2,0.2,1,1,0,0,NORMAL\n")

        # Newer boot 42 (v1.1 dual-wheel node on P2, unset 1970 clock, 120s uptime span, SHADOW + pothole)
        boot42 = os.path.join(log_dir, "telemetry_b00042.csv")
        with open(boot42, "w", encoding="utf-8") as f:
            f.write(s3_hdr)
            for idx in range(5):
                up = 10000 + idx * 30000  # 10s -> 130s = 120s duration
                sev = "SHADOW" if idx == 2 else "GREEN"
                reason = "POTHOLE_GUARD" if idx == 3 else "NORMAL"
                f.write(
                    f"1970-01-01T00:00:00Z,{up},{sev},OK,C3_222222,4,1,"
                    f"0.0,0.0,1.10,1.20,140,145,0x03,B,2.2,2.3,3.0,3.1,0.25,0.26,0.3,0.4,1,1,0,0,{reason}\n"
                )
            # Simulate a power-loss truncated final line when ignition turns off
            f.write("1970-01-01T00:00:00Z,131000,GR")

        # Passing the SD card root directory auto-selects newest boot 42 and writes both reports beside it
        rc = dl.main(["report", sd_root])
        self.assertEqual(rc, 0)
        md_path = os.path.join(log_dir, "telemetry_b00042_report.md")
        html_path = os.path.join(log_dir, "telemetry_b00042_client_report.html")
        self.assertTrue(os.path.isfile(md_path))
        self.assertTrue(os.path.isfile(html_path))

        stats = rep.analyze_session(sd_root)
        self.assertEqual(stats["source"], "sd_s3_master")
        self.assertEqual(stats["boot"], 42)
        self.assertAlmostEqual(stats["duration_s"], 120.0, places=1)
        self.assertFalse(stats["temp_active"])
        self.assertTrue(stats["silent_mode"])
        self.assertEqual(stats["pothole_events"], 1)

        with open(md_path, encoding="utf-8") as f:
            md = f.read()
        self.assertIn("microSD (s3_master)", md)
        self.assertIn("`P2-L`", md)
        self.assertIn("`P2-R`", md)

        with open(html_path, encoding="utf-8") as f:
            doc = f.read()
        self.assertIn("УСІ КОЛЕСА В НОРМІ", doc)
        self.assertIn("2 хв", doc)
        self.assertNotIn("1970", doc)
        self.assertNotIn("<th>Температура (пік)</th>", doc)

    def test_sd_s3_master_v1_single_sensor_nodes_pair_left_and_right_from_l_column(self):
        csv_path = os.path.join(self.h.tmp, "telemetry_b00015.csv")
        with open(csv_path, "w", encoding="utf-8") as f:
            f.write(
                "utc_iso,uptime_ms,severity,wheel_code,node_id,slot,from_trailer,"
                "temp_l_c,temp_r_c,vib_l_mms,vib_r_mms,freq_l_hz,freq_r_hz,flags,"
                "side,crest_l,crest_r,kurt_l,kurt_r,hf_l,hf_r,z_l,z_r,"
                "moving_l,moving_r,silent_l,silent_r,reason\n"
            )
            # v1 single-sensor left (1.0 mm/s) + right (2.5 mm/s stored in *_l, mirrored/noise in *_r)
            for i in range(6):
                up = (i + 1) * 1000
                f.write(f"2026-12-30T09:00:0{i}Z,{up},GREEN,OK,C3_LEFT01,1,0,0.0,0.0,1.00,9.99,120,120,0xA1,L,2.1,2.1,3.0,3.0,0.2,0.2,0.3,0.0,1,0,0,0,NORMAL\n")
                f.write(f"2026-12-30T09:00:0{i}Z,{up},YELLOW,T1-R,C3_RGHT02,1,0,0.0,0.0,2.50,0.10,160,160,0xA1,R,2.8,2.1,4.2,3.0,0.4,0.2,2.1,0.0,1,0,0,0,VIB_ASYMMETRY\n")

        stats = rep.analyze_session(csv_path)
        self.assertEqual(set(stats["wheels"].keys()), {"T1-L", "T1-R"})
        self.assertAlmostEqual(stats["wheels"]["T1-L"]["rms"]["p50"], 1.00, places=2)
        self.assertAlmostEqual(stats["wheels"]["T1-R"]["rms"]["p50"], 2.50, places=2)
        self.assertAlmostEqual(stats["axles"]["T1"]["vib_ratio"]["p50"], 2.50, places=2)
        self.assertEqual(stats["axles"]["T1"]["louder_side"], "R")

    def test_sd_main_module_v2_csv_parses_temperature_and_red_alarm(self):
        csv_path = os.path.join(self.h.tmp, "telemetry_v2_b00077.csv")
        with open(csv_path, "w", encoding="utf-8") as f:
            f.write(
                "utc_iso,uptime_ms,vin_v,cjc_l_c,cjc_r_c,severity,wheel_code,node_id,slot,from_trailer,"
                "temp_l_c,temp_r_c,vib_l_mms,vib_r_mms,freq_l_hz,freq_r_hz,flags,"
                "crest_l,crest_r,kurt_l,kurt_r,hf_l,hf_r,z_l,z_r,moving_l,moving_r,silent_l,silent_r,reason\n"
            )
            f.write("2026-12-30T11:00:00Z,1000,24.2,28.0,28.1,GREEN,OK,M2_AABBCC,5,1,42.0,43.0,1.10,1.15,140,140,0x03,2.2,2.2,3.0,3.0,0.2,0.2,0.3,0.3,1,1,0,0,NORMAL\n")
            f.write("2026-12-30T11:15:00Z,901000,24.1,29.0,29.2,RED,P3-L,M2_AABBCC,5,1,108.0,44.0,6.40,1.10,220,140,0x03,4.1,2.2,6.2,3.0,0.8,0.2,7.5,0.3,1,1,0,0,TEMP_CRITICAL_BRAKE\n")

        stats = rep.analyze_session(csv_path)
        self.assertEqual(stats["source"], "sd_main_v2")
        self.assertTrue(stats["temp_active"])
        self.assertEqual(stats["alarms"][-1]["severity"], "RED")
        self.assertEqual(stats["alarms"][-1]["wheel"], "P3-L")

        doc = crep.generate_client_report_html(csv_path)
        self.assertIn("ПОТРІБНА ПЕРЕВІРКА", doc)
        self.assertIn("108 °C", doc)
        self.assertIn("критичний перегрів гальма або ступиці", doc)


if __name__ == "__main__":
    unittest.main()
