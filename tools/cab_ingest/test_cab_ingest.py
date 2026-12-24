"""Comprehensive unit & HTTP integration tests for TechBIT cab_ingest."""

from __future__ import annotations

import base64
import csv
import dataclasses
from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from typing import Any, Dict, Tuple
from unittest import mock

from tools.cab_ingest import server as server_module
from tools.cab_ingest.auth import (
    SessionManager,
    is_damaged_password_hash,
    is_newer_version,
    make_password_hash,
    parse_semver,
    verify_password,
)
from tools.cab_ingest.config import (
    DEMO_DEVICE_KEYS,
    EXAMPLE_DEVICE_KEYS,
    ConfigError,
    DeviceRecord,
    ServerConfig,
    load_config,
)
from tools.cab_ingest.demo_feed import build_scenario_batch
from tools.cab_ingest.server import CabIngestHttpServer, CabIngestRequestHandler, IngestApp, create_server
from tools.cab_ingest.storage import FleetStorage
from tools.cab_ingest.telegram_bot import format_telegram_alert, parse_callback_data
from tools.cab_ingest.validator import ValidationError, clean_ingest_body, validate_ingest_batch

COMPONENT_DIR = Path(__file__).resolve().parent


def _sample_record(
    rec_id: str = "17-101",
    *,
    rec_type: str = "state",
    ts_utc: str = "2026-12-20T12:00:00Z",
    tractor: str = "TR_001",
    trailer: str = "TL_042",
    unbound: bool = False,
    wheel: str = "",
    reason: str = "NORMAL",
    sev: int = 0,
    hot_temp: float = 44.5,
    kmh: int = 78,
    **extra: Any,
) -> Dict[str, Any]:
    return {
        "id": rec_id,
        "t": ts_utc,
        "type": rec_type,
        "lat": 49.8412,
        "lon": 23.8124,
        "kmh": kmh,
        "vbus": 5.04,
        "tractor": tractor,
        "trailer": trailer,
        "unbound": unbound,
        "alarmId": 12 if sev >= 2 else 0,
        "wheel": wheel,
        "reason": reason,
        "wheels": [
            {"w": "T1-L", "c": 41.0, "vib": 0, "sev": 0},
            {"w": "T1-R", "c": 41.5, "vib": 0, "sev": 0},
            {"w": "P3-L", "c": hot_temp, "vib": 2 if sev >= 2 else 0, "sev": sev},
            {"w": "P3-R", "c": 43.0, "vib": 0, "sev": 0},
        ],
        **extra,
    }


def _cab_body(
    rec_id: str,
    *,
    tractor: bytes = b"TR_001",
    trailer: bytes = b"TL_042",
    wheel: bytes = b"P3-L",
    kmh: int = 80,
) -> bytes:
    """One alarm exactly as firmware/lib/TechBitCabLogic/QueueCodec.cpp prints it."""
    return (
        b'{"v":1,"dev":"CAB_A1B2C3","fw":"3.0.0","recs":[{"id":"' + rec_id.encode() + b'",'
        b'"t":"2026-12-20T12:00:00Z","type":"alarm","lat":49.84120,"lon":23.81240,"kmh":'
        + str(kmh).encode()
        + b',"vbus":5.04,"tractor":"' + tractor + b'","trailer":"' + trailer + b'","unbound":false,'
        b'"alarmId":12,"wheel":"' + wheel + b'","reason":"TEMP_CRITICAL_BRAKE","wheels":['
        b'{"w":"P3-L","c":102.4,"vib":2,"sev":3},{"w":"P3-R","c":45.0,"vib":0,"sev":0}]}]}'
    )


def _load_config(env: Dict[str, str] | None = None, **kwargs: Any) -> ServerConfig:
    """load_config without the settings of the computer that runs the tests."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("TECHBIT_", "TELEGRAM_"))}
    with mock.patch.dict(os.environ, {**clean, **(env or {})}, clear=True):
        return load_config(**kwargs)


class TestStartupChecks(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.devices_file = Path(self._tmp.name) / "devices.json"
        self.devices_file.write_text("{}", encoding="utf-8")

    def _load(self, env: Dict[str, str] | None = None, **kwargs: Any) -> ServerConfig:
        return _load_config(env, devices_file=self.devices_file, **kwargs)

    def test_open_console_only_on_loopback(self) -> None:
        for host in ("0.0.0.0", "192.168.1.10", "::"):
            with self.assertRaises(ConfigError):
                self._load(host=host)
            with self.assertRaises(ConfigError):
                self._load({"TECHBIT_DISPATCHER_PASS": "  "}, host=host)
            self.assertTrue(self._load({"TECHBIT_DISPATCHER_PASS": "pilot-pass"}, host=host).auth_enabled)
        with self.assertRaises(ConfigError):
            self._load({"TECHBIT_HOST": ""})  # An empty host means every interface
        for host in ("127.0.0.1", "localhost", "::1"):
            self.assertFalse(self._load(host=host).auth_enabled)

    def test_main_explains_the_refusal_and_exits_with_an_error(self) -> None:
        argv = ["server", "--host", "0.0.0.0", "--port", "0", "--devices", str(self.devices_file)]
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"TECHBIT_DISPATCHER_PASS": ""}), mock.patch.object(
            server_module.sys, "argv", argv
        ), mock.patch.object(server_module.sys, "stderr", err), mock.patch.object(
            server_module, "create_server", side_effect=AssertionError("must not start")
        ):
            self.assertEqual(server_module.main(), 2)
        self.assertIn("TECHBIT_DISPATCHER_PASS", err.getvalue())

    def test_placeholder_and_short_keys_are_refused(self) -> None:
        example = json.loads((COMPONENT_DIR / "devices.json.example").read_text(encoding="utf-8"))
        self.assertEqual({d["key"] for d in example["devices"].values()}, set(EXAMPLE_DEVICE_KEYS))

        for devices in (example, {"CAB_01": "short-key"}, {"CAB_01": "Replace-With-my-own-key"}, {"CAB_01": ""}):
            self.devices_file.write_text(json.dumps(devices), encoding="utf-8")
            with self.assertRaises(ConfigError) as ctx:
                self._load()
            self.assertIn("CAB_", str(ctx.exception))
            self.assertIn("rotate its key in the console", str(ctx.exception))
            self.assertNotIn("short-key", str(ctx.exception))

        self.devices_file.write_text(json.dumps({"CAB_01": "0123456789abcdef"}), encoding="utf-8")
        self.assertEqual(self._load().devices["CAB_01"].key, "0123456789abcdef")

    def test_docker_image_leaves_out_everything_that_git_leaves_out(self) -> None:
        def patterns(name: str) -> set[str]:
            lines = (COMPONENT_DIR / name).read_text(encoding="utf-8").splitlines()
            return {ln.strip().replace("**/", "") for ln in lines if ln.strip() and not ln.startswith("#")}

        self.assertLessEqual(patterns(".gitignore") - {".env"}, patterns(".dockerignore"))
        self.assertLessEqual({".env*", "config/"}, patterns(".dockerignore"))


class TestDeviceRegistryAcrossRestarts(unittest.TestCase):
    REAL = {"CAB_A1B2C3": DeviceRecord("CAB_A1B2C3", "real-key-0123456789", "Львів-Транс", "DAF XF")}
    DEMO = {
        dev_id: DeviceRecord(dev_id, d["key"], d["fleet"], d["label"]) for dev_id, d in DEMO_DEVICE_KEYS.items()
    }

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _start(self, devices: Dict[str, DeviceRecord], demo: bool = False) -> IngestApp:
        app = IngestApp(ServerConfig(data_dir=self.dir, allow_demo_keys=demo, devices=devices))
        self.addCleanup(app.close)
        return app

    def test_deleted_device_stays_deleted_until_added_again(self) -> None:
        app = self._start(self.REAL)
        self.assertIsNotNone(app.storage.verify_device_key("CAB_A1B2C3", "real-key-0123456789"))
        self.assertTrue(app.storage.delete_device("CAB_A1B2C3"))

        app = self._start(self.REAL)
        self.assertIsNone(app.storage.verify_device_key("CAB_A1B2C3", "real-key-0123456789"))
        self.assertEqual(app.storage.list_registered_devices(), [])
        self.assertIn("CAB_A1B2C3: deleted in the console", app.device_notes[0])

        _, new_key = app.storage.create_device("CAB_A1B2C3")
        app = self._start(self.REAL)
        self.assertIsNotNone(app.storage.verify_device_key("CAB_A1B2C3", new_key))
        self.assertIsNone(app.storage.verify_device_key("CAB_A1B2C3", "real-key-0123456789"))

    def test_database_from_an_older_version_opens(self) -> None:
        app = self._start(self.REAL)
        with app.storage._conn as conn:
            conn.execute("DROP TABLE deleted_devices")
        app = self._start(self.REAL)
        self.assertIsNotNone(app.storage.verify_device_key("CAB_A1B2C3", "real-key-0123456789"))
        self.assertTrue(app.storage.delete_device("CAB_A1B2C3"))

    def test_database_without_signatures_and_muted_opens(self) -> None:
        old = self._start(self.REAL).storage
        old.save_ota_release(version="3.1.0", data=b"old image", ota_dir=self.dir / "ota", activate=True)
        payload = {
            "v": 1,
            "dev": "CAB_A1B2C3",
            "fw": "3.0.0",
            "recs": [_sample_record("m-1", rec_type="alarm", wheel="P3-L", sev=2)],
        }
        batch = validate_ingest_batch(payload)
        old.ingest_batch(batch, fleet_name="Львів-Транс", device_label="DAF XF", raw_payload=payload)
        with old._conn as conn:
            for table, column in (
                ("devices", "muted"),
                ("telemetry_records", "muted"),
                ("alerts", "muted"),
                ("ota_releases", "sig"),
            ):
                conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        old.close()

        for _ in range(2):  # The second start finds the columns in place
            app = self._start(self.REAL)
            self.assertEqual(app.storage.get_active_ota_release()["sig"], "")
            self.assertIs(app.storage.get_fleet_overview()["vehicles"][0]["muted"], False)
            self.assertEqual([a["muted"] for a in app.storage.list_alerts()], [False])

        payload["recs"] = [_sample_record("m-2", ts_utc="2026-12-20T12:01:00Z", muted=True)]
        app.process_ingest(payload, "real-key-0123456789")
        self.assertIs(app.storage.get_fleet_overview()["vehicles"][0]["muted"], True)
        app.storage.save_ota_release(version="3.1.0", data=b"old image", ota_dir=self.dir / "ota", sig="0f" * 64)
        self.assertEqual(app.storage.get_active_ota_release()["sig"], "0f" * 64)

    def test_key_changed_in_the_file_is_ignored_with_a_note(self) -> None:
        self._start(self.REAL)
        changed = {"CAB_A1B2C3": DeviceRecord("CAB_A1B2C3", "other-key-0123456789")}
        app = self._start(changed)
        self.assertIsNotNone(app.storage.verify_device_key("CAB_A1B2C3", "real-key-0123456789"))
        self.assertIsNone(app.storage.verify_device_key("CAB_A1B2C3", "other-key-0123456789"))
        self.assertEqual(len(app.device_notes), 1)
        self.assertNotIn("other-key", app.device_notes[0])

    def test_short_key_from_an_older_version_is_replaced_by_rotation(self) -> None:
        self._start({"CAB_A1B2C3": DeviceRecord("CAB_A1B2C3", "truck001")})
        app = self._start(self.REAL)
        self.assertIsNotNone(app.storage.verify_device_key("CAB_A1B2C3", "truck001"))
        self.assertIn("the registered one stays valid", app.device_notes[0])
        self.assertIn("rotate the key in the console", app.device_notes[0])

        _, rotated = app.storage.rotate_device_key("CAB_A1B2C3")
        app = self._start(self.REAL)
        self.assertIsNotNone(app.storage.verify_device_key("CAB_A1B2C3", rotated))
        self.assertIsNone(app.storage.verify_device_key("CAB_A1B2C3", "truck001"))

    def test_demo_keys_on_a_server_with_a_password_are_reported(self) -> None:
        def notes(password: str, demo: bool) -> str:
            cfg = ServerConfig(data_dir=self.dir, allow_demo_keys=demo, dispatcher_password=password)
            app = IngestApp(cfg)
            self.addCleanup(app.close)
            return " ".join(app.device_notes)

        self.assertIn("TECHBIT_ALLOW_DEMO_KEYS=0", notes("pilot-pass", demo=True))
        self.assertEqual(notes("pilot-pass", demo=False), "")
        self.assertEqual(notes("", demo=True), "")  # The open local demo

    def test_new_dispatcher_password_ends_sessions_after_a_restart(self) -> None:
        def start(password: str) -> IngestApp:
            cfg = ServerConfig(data_dir=self.dir, session_secret="fixed-secret", dispatcher_password=password)
            app = IngestApp(cfg)
            self.addCleanup(app.close)
            return app

        tok = start("old-password").sessions.issue_token("dispatcher")
        self.assertEqual(start("old-password").sessions.verify_token(tok), "dispatcher")
        self.assertIsNone(start("new-password").sessions.verify_token(tok))

    def test_demo_keys_in_the_database_stop_working_without_demo_mode(self) -> None:
        demo_key = DEMO_DEVICE_KEYS["CAB_D4E5F6"]["key"]
        app = self._start(self.DEMO, demo=True)
        self.assertIsNotNone(app.storage.verify_device_key("CAB_D4E5F6", demo_key))

        app = self._start(self.REAL)
        self.assertIsNone(app.storage.verify_device_key("CAB_D4E5F6", demo_key))
        with self.assertRaises(ValueError):
            app.storage.create_device("CAB_NEW", raw_key=demo_key)
        # The real key from devices.json takes the place of the demo key of the same board
        self.assertIsNotNone(app.storage.verify_device_key("CAB_A1B2C3", "real-key-0123456789"))

        app = self._start(self.DEMO, demo=True)
        self.assertIsNotNone(app.storage.verify_device_key("CAB_D4E5F6", demo_key))

    def test_demo_scenario_skips_a_deleted_truck(self) -> None:
        app = self._start(self.DEMO, demo=True)
        app.storage.delete_device("CAB_D4E5F6")
        self.assertEqual(app.run_demo_scenario("recover_all")["acked"], 3)

    def test_archive_accepts_a_lone_surrogate(self) -> None:
        app = self._start(self.REAL)
        rec = {**_sample_record("s-1"), "wheel": "\ud800"}
        payload = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [rec]}
        status, resp = app.process_ingest(payload, "real-key-0123456789")
        self.assertEqual((status, resp["ack"]), (200, ["s-1"]))
        line = (self.dir / "ingest.jsonl").read_text(encoding="utf-8")
        self.assertEqual(json.loads(line)["recs"][0]["wheel"], "\ud800")


class TestAuthAndSemver(unittest.TestCase):
    def test_pbkdf2_and_plain_password_verification(self) -> None:
        hashed = make_password_hash("pilot-secret-99", iterations=20_000)
        self.assertTrue(hashed.startswith("pbkdf2_sha256$"))
        self.assertTrue(verify_password("pilot-secret-99", hashed))
        self.assertFalse(verify_password("wrong-pass", hashed))
        self.assertFalse(verify_password("", hashed))
        self.assertFalse(verify_password("pilot-secret-99", "pbkdf2_sha256$500$aa$bb"))

        self.assertTrue(verify_password("plain123", "plain123"))
        self.assertFalse(verify_password("plain12", "plain123"))

    def test_session_tokens_and_tamper_rejection(self) -> None:
        mgr = SessionManager("unit-test-secret", ttl_sec=3600)
        tok = mgr.issue_token("dispatcher")
        self.assertEqual(mgr.verify_token(tok), "dispatcher")
        self.assertIsNone(mgr.verify_token(tok + "x"))
        self.assertIsNone(mgr.verify_token("not-a-token"))

        # Cookie extraction
        hdr = f"other=1; {mgr.COOKIE_NAME}={tok}; theme=night"
        self.assertEqual(mgr.extract_cookie(hdr), tok)

    def test_password_change_ends_sessions(self) -> None:
        old = SessionManager("fixed-secret", password_setting="old-password")
        tok = old.issue_token("dispatcher")
        restarted = SessionManager("fixed-secret", password_setting="old-password")
        self.assertEqual(restarted.verify_token(tok), "dispatcher")
        changed = SessionManager("fixed-secret", password_setting="new-password")
        self.assertIsNone(changed.verify_token(tok))

    def test_damaged_password_hash_is_reported_and_matches_nothing(self) -> None:
        good = make_password_hash("pilot-secret-99", iterations=20_000)
        self.assertFalse(is_damaged_password_hash(good))
        self.assertFalse(is_damaged_password_hash("plain123"))
        # What Docker Compose can leave of an unquoted hash in .env
        for damaged in ("pbkdf2_sha256", "pbkdf2_sha256$200000", "pbkdf2_sha256$200000$$"):
            self.assertTrue(is_damaged_password_hash(damaged))
            self.assertFalse(verify_password(damaged, damaged))

    def test_semver_comparison(self) -> None:
        self.assertEqual(parse_semver("3.1.0"), (3, 1, 0))
        self.assertEqual(parse_semver("v3.1.2"), (3, 1, 2))
        self.assertIsNone(parse_semver("3.1"))
        self.assertTrue(is_newer_version("3.0.0", "3.1.0"))
        self.assertFalse(is_newer_version("3.1.0", "3.1.0"))
        self.assertFalse(is_newer_version("3.2.0", "3.1.9"))
        self.assertFalse(is_newer_version("unknown", "3.1.0"))


class TestValidatorAndTelegram(unittest.TestCase):
    def test_valid_batch_and_compact_aliases(self) -> None:
        payload = {
            "v": 1,
            "dev": "CAB_01",
            "fw": "3.0.0",
            "recs": [
                {
                    "id": "1-1",
                    "t": "2026-12-20T10:00:00Z",
                    "type": "alarm",
                    "lat": 50.1,
                    "lon": 30.2,
                    "kmh": 80,
                    "vbus": 5.0,
                    "tractor": "TR_1",
                    "trailer": "TL_2",
                    "wheel": "P3-L",
                    "reason": "TEMP_CRITICAL_BRAKE",
                    "wheels": [
                        {"w": "P3-L", "c": 102.4, "v": 2, "s": 3},
                        {"w": "P3-R", "c": 45.0, "v": 0, "s": 0},
                    ],
                }
            ],
        }
        batch = validate_ingest_batch(payload)
        self.assertEqual(batch.dev_id, "CAB_01")
        rec = batch.records[0]
        self.assertEqual(rec.severity, 3)
        self.assertEqual(rec.max_temp_c, 102.4)
        self.assertEqual(rec.max_delta_c, 57.4)
        self.assertEqual(rec.hottest_wheel, "P3-L")

    def test_module_lost_sets_yellow_severity(self) -> None:
        payload = {
            "v": 1,
            "dev": "CAB_01",
            "fw": "3.0.0",
            "recs": [
                {
                    "id": "1-2",
                    "t": "1970-01-01T00:00:00Z",
                    "type": "module_lost",
                    "tractor": "TR_1",
                    "trailer": "TL_2",
                    "wheel": "P0",
                    "wheels": [],
                }
            ],
        }
        batch = validate_ingest_batch(payload)
        self.assertEqual(batch.records[0].severity, 2)
        self.assertEqual(batch.records[0].wheel, "P0")
        # Unsynced 1970 board clock substituted with current UTC year
        self.assertGreaterEqual(int(batch.records[0].ts_utc[:4]), 2026)

    def test_firmware_v3_visual_state_650c_and_sample_wheel_strictness(self) -> None:
        # Healthy CabState v3.0.0 sends WHL_OK=3 across calm wheels -> normalized to sev=0 (OK)
        calm_v3 = {
            "v": 1,
            "dev": "CAB_01",
            "fw": "3.0.0",
            "recs": [
                {
                    "id": "2-1",
                    "t": "2026-12-20T12:00:00Z",
                    "type": "state",
                    "tractor": "TR_1",
                    "trailer": "TL_2",
                    "reason": "NORMAL",
                    "alarmId": 0,
                    "wheels": [
                        {"w": "P3-L", "c": 42.0, "vib": 0, "sev": 3},
                        {"w": "P3-R", "c": 43.0, "vib": 0, "sev": 3},
                    ],
                }
            ],
        }
        b_calm = validate_ingest_batch(calm_v3)
        self.assertEqual(b_calm.records[0].severity, 0)
        self.assertEqual(b_calm.records[0].wheels[0].sev, 0)

        # CabState v3.0.0 DANGER=5 at 620C + SENSOR_OPEN=6 (0.0C must NOT fabricate 620C delta!)
        fire_v3 = {
            "v": 1,
            "dev": "CAB_01",
            "fw": "3.0.0",
            "recs": [
                {
                    "id": "2-2",
                    "t": "2026-12-20T12:01:00Z",
                    "type": "alarm",
                    "tractor": "TR_1",
                    "trailer": "TL_2",
                    "wheel": "P3-L",
                    "reason": "TEMP_CRITICAL_BRAKE",
                    "alarmId": 9,
                    "wheels": [
                        {"w": "P3-L", "c": 620.0, "vib": 2, "sev": 5},
                        {"w": "P3-R", "c": 0.0, "vib": 0, "sev": 6},
                    ],
                }
            ],
        }
        b_fire = validate_ingest_batch(fire_v3)
        self.assertEqual(b_fire.records[0].severity, 3)
        self.assertEqual(b_fire.records[0].max_temp_c, 620.0)
        self.assertEqual(b_fire.records[0].max_delta_c, 0.0)
        self.assertTrue(b_fire.records[0].wheels[1].sensor_open)
        self.assertIsNone(b_fire.records[0].wheels[1].temp_c)

        # "w": "OK" inside wheels[] and a formula-like reason are dropped, the record stays
        b_odd = validate_ingest_batch(
            {
                "v": 1,
                "dev": "CAB_01",
                "recs": [
                    {
                        "id": "2-3",
                        "t": "2026-12-20T12:02:00Z",
                        "type": "state",
                        "wheels": [
                            {"w": "OK", "c": 40.0, "vib": 0, "sev": 0},
                            {"w": "P3-L", "c": 41.0, "vib": 0, "sev": 0},
                        ],
                    },
                    {"id": "2-4", "type": "state", "reason": "=CMD|calc", "wheels": []},
                ],
            }
        )
        self.assertEqual([w.code for w in b_odd.records[0].wheels], ["P3-L"])
        self.assertEqual(b_odd.records[1].reason, "UNKNOWN")

    def test_rejects_batch_without_identity(self) -> None:
        def batch(**changes: Any) -> Dict[str, Any]:
            return {"v": 1, "dev": "CAB_01", "recs": [{**_sample_record(), **changes}]}

        validate_ingest_batch(batch())
        for bad in (
            {**batch(), "v": 2},
            {**batch(), "dev": "no spaces allowed"},
            {**batch(), "recs": []},
            {**batch(), "recs": ["text"]},
            batch(id="=1-1"),
            batch(id=None),
            batch(type="party"),
        ):
            with self.assertRaises(ValidationError):
                validate_ingest_batch(bad)

    def test_impossible_optional_values_become_empty(self) -> None:
        def parse(**changes: Any) -> Any:
            rec = {**_sample_record("9-1", rec_type="alarm", wheel="P3-L", reason="TEMP_DELTA_HIGH", sev=2), **changes}
            return validate_ingest_batch({"v": 1, "dev": "CAB_01", "recs": [rec]}).records[0]

        for kmh in (259, -1, float("nan"), 10**400, "80", True, None):
            self.assertIsNone(parse(kmh=kmh).kmh, kmh)
        self.assertEqual(parse(kmh=220).kmh, 220)
        self.assertIsNone(parse(vbus=65.4).vbus)
        for lat, lon in ((99.0, 23.8), (49.8, 199.0), (0.0, 0.0), ("x", 1.0), (float("inf"), 1.0)):
            rec = parse(lat=lat, lon=lon)
            self.assertEqual((rec.lat, rec.lon), (None, None))
        for wheel in ("X9-Z", "T9", 7, ["P3-L"]):
            self.assertEqual(parse(wheel=wheel).wheel, "")
        self.assertEqual(parse(tractor="TR 1;").tractor, "")
        self.assertEqual(parse(trailer="TL<1>").trailer, "?")
        self.assertEqual(parse(trailer="").trailer, "")
        for alarm_id in (-1, 70000, "x"):
            self.assertEqual(parse(alarmId=alarm_id).alarm_id, 0)
        self.assertEqual(parse(wheels="none").wheels, ())
        for ts in ("not a date", "9999-12-31T23:59:59-14:00", "2069-01-01T00:00:00Z"):
            self.assertLessEqual(parse(t=ts).ts_utc, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        # The alarm itself survives with its severity, whatever else is lost
        rec = parse(kmh=999, lat=500, wheel="??", wheels=[{"w": "T0-L", "c": 40.0, "vib": 0, "sev": 0}])
        self.assertEqual((rec.rec_type, rec.severity, rec.reason), ("alarm", 2, "TEMP_DELTA_HIGH"))

    def test_muted_is_true_only_for_a_json_true(self) -> None:
        recs = [_sample_record("1-1"), _sample_record("1-2", muted=True), _sample_record("1-3", muted=False)]
        recs += [_sample_record(f"2-{i}", muted=bad) for i, bad in enumerate(("false", 1, None, [True]))]
        batch = validate_ingest_batch({"v": 1, "dev": "CAB_A1B2C3", "recs": recs})
        self.assertEqual([r.rec_id for r in batch.records if r.muted], ["1-2"])

        # QueueCodec.cpp prints the flag after the wheels; an unreadable trailer name must not hide it
        body = _cab_body("17-1", trailer=b'T"\x01').replace(b"]}]}", b'],"muted":true}]}')
        rec = validate_ingest_batch(json.loads(clean_ingest_body(body))).records[0]
        self.assertEqual((rec.trailer, rec.muted, len(rec.wheels)), ("?", True, 2))

    def test_bad_wheel_sample_does_not_change_the_others(self) -> None:
        rec = _sample_record(hot_temp=-3276.8)
        rec["wheels"][0].update(vib=200, sev=77)
        parsed = validate_ingest_batch({"v": 1, "dev": "CAB_01", "recs": [rec]}).records[0]
        self.assertEqual([w.sev for w in parsed.wheels], [-1, 0, 0, 0])
        self.assertEqual([w.temp_c for w in parsed.wheels], [41.0, 41.5, None, 43.0])
        self.assertEqual(parsed.max_temp_c, 43.0)

        # Healthy v3.0.0 board (WHL_OK=3) with one unknown state must not turn red
        for w in rec["wheels"]:
            w["sev"] = 3
        rec["wheels"][0]["sev"] = 77
        parsed = validate_ingest_batch({"v": 1, "dev": "CAB_01", "recs": [rec]}).records[0]
        self.assertEqual(parsed.severity, 0)

    def test_cab_texts_cannot_break_the_json(self) -> None:
        good = _cab_body("1-1", tractor=b"TR_001", trailer=b"TL_042", wheel=b"P3-L")
        self.assertEqual(clean_ingest_body(good), good)

        for bad in (b'"', b"\\", b"\xff\xfe", b"\n\x01", b'","id":"', b"\\ud800", b'P3"L'):
            for field in ("tractor", "trailer", "wheel"):
                body = _cab_body("1-2", **{field: bad})
                rec = validate_ingest_batch(json.loads(clean_ingest_body(body))).records[0]
                self.assertEqual((rec.rec_id, rec.rec_type, rec.kmh), ("1-2", "alarm", 80), (field, bad))

    def test_demo_scenarios_all_pass_validation(self) -> None:
        for scenario in (
            "seed_fleet",
            "yellow_bearing",
            "red_brake_lock",
            "moving_with_red",
            "rehook_trailer",
            "low_vbus",
            "recover_all",
        ):
            batches = build_scenario_batch(scenario)
            self.assertGreater(len(batches), 0)
            for _dev, _key, payload in batches:
                batch = validate_ingest_batch(payload)
                self.assertGreater(len(batch.records), 0)

    def test_telegram_formatting_and_callback_parser(self) -> None:
        text, markup = format_telegram_alert(
            {
                "id": 7,
                "dev_id": "CAB_A1B2C3",
                "type": "moving_with_red",
                "severity": 3,
                "tractor": "TR_001",
                "trailer": "TL_042",
                "wheel": "P3-L",
                "wheel_uk": "Причіп · вісь 3 · ліве (P3-L)",
                "reason_uk": "Колесо перегріте. Можливо, заклинило гальмо",
                "max_temp_c": 112.5,
                "max_delta_c": 65.0,
                "kmh": 62,
                "lat": 49.8412,
                "lon": 23.8124,
            },
            public_base_url="https://fleet.techbit.ua",
        )
        self.assertIn("СТІЙ — ВОДІЙ ПРОДОВЖУЄ РУХ", text)
        self.assertIn("https://maps.google.com/?q=49.84120,23.81240", text)
        self.assertIn("https://fleet.techbit.ua/#vehicle=CAB_A1B2C3", text)
        self.assertEqual(len(markup["inline_keyboard"]), 2)
        self.assertEqual(markup["inline_keyboard"][0][0]["callback_data"], "lbl:7:brake_caliper")

        self.assertNotIn("Тривоги вимкнено", text)
        for alert_type, unbound, shown in (
            ("alarm", False, True),
            ("module_lost", False, True),
            ("trailer_changed", False, False),
            ("alarm", True, False),  # Another truck's trailer: our flag says nothing about it
        ):
            muted_text, _ = format_telegram_alert({"id": 8, "type": alert_type, "unbound": unbound, "muted": True})
            self.assertEqual("Тривоги вимкнено" in muted_text, shown, (alert_type, unbound))

        self.assertEqual(parse_callback_data("lbl:7:brake_caliper"), (7, "brake_caliper"))
        self.assertEqual(parse_callback_data("lbl:42:false_alarm"), (42, "false_alarm"))
        self.assertIsNone(parse_callback_data("lbl:0:bearing"))
        self.assertIsNone(parse_callback_data("lbl:5:unknown_label"))
        self.assertIsNone(parse_callback_data("bad_prefix:5:bearing"))


class _HttpTestMixin:
    port: int

    def _req(
        self,
        method: str,
        path: str,
        body: Any = None,
        headers: Dict[str, str] | None = None,
    ) -> Tuple[int, Dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5.0)
        try:
            hdrs = dict(headers or {})
            raw_body: bytes | None = None
            if body is not None:
                raw_body = (
                    body
                    if isinstance(body, bytes)
                    else json.dumps(body, ensure_ascii=False).encode("utf-8")
                )
                hdrs.setdefault("Content-Type", "application/json")
                hdrs.setdefault("Content-Length", str(len(raw_body)))
            conn.request(method, path, body=raw_body, headers=hdrs)
            resp = conn.getresponse()
            data = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, data
        finally:
            conn.close()


class TestIngestHttpServer(_HttpTestMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self.cfg = ServerConfig(
            host="127.0.0.1",
            port=0,
            data_dir=self.data_dir,
            allow_demo_keys=True,
            admin_token="secret-admin-42",
            devices={
                "CAB_A1B2C3": DeviceRecord("CAB_A1B2C3", "key-alpha", "Львів-Транс", "DAF XF"),
                "CAB_D4E5F6": DeviceRecord("CAB_D4E5F6", "key-beta", "Львів-Транс", "MAN TGX"),
            },
        )
        self.srv = create_server(self.cfg, silent_sleep_sec=0.05)
        self.port = self.srv.server_address[1]
        self._thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self.srv.app.close()
        self._thread.join(timeout=2.0)
        self._tmp.cleanup()

    def test_auth_headers_and_rejection(self) -> None:
        payload = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [_sample_record("1-1")]}

        status, _, _ = self._req("POST", "/api/ingest", payload)
        self.assertEqual(status, 401)

        status, _, _ = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "wrong"})
        self.assertEqual(status, 401)

        status, hdrs, raw = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})
        self.assertEqual(status, 200)
        self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
        self.assertEqual(json.loads(raw), {"ack": ["1-1"], "cfg": 1, "fw": None})

        payload2 = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [_sample_record("1-2")]}
        status, _, raw = self._req(
            "POST", "/api/v1/ingest", payload2, {"Authorization": "Bearer key-alpha"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["ack"], ["1-2"])

    def test_idempotency_no_duplicate_alerts_or_jsonl(self) -> None:
        alarm_rec = _sample_record(
            "17-500",
            rec_type="alarm",
            wheel="P3-L",
            reason="TEMP_CRITICAL_BRAKE",
            sev=3,
            hot_temp=108.2,
        )
        payload = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [alarm_rec]}

        s1, _, r1 = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})
        s2, _, r2 = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})
        self.assertEqual(s1, 200)
        self.assertEqual(s2, 200)
        self.assertEqual(json.loads(r1)["ack"], ["17-500"])
        self.assertEqual(json.loads(r2)["ack"], ["17-500"])

        _, _, alerts_raw = self._req("GET", "/api/alerts")
        self.assertEqual(len(json.loads(alerts_raw)["alerts"]), 1)
        self.assertEqual(len(self.srv.app.telegram.recent_messages()), 1)

        jsonl_lines = self.cfg.jsonl_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(jsonl_lines), 1)

    def test_bad_optional_fields_do_not_block_the_cab_queue(self) -> None:
        # The cab sends one alarm at a time and repeats it until its id is in the ack
        queue = [
            _cab_body("7-1", kmh=259),
            _cab_body("7-2", wheel=b'P3"L'),
            _cab_body("7-3", trailer=b"\xff\x01"),
            _cab_body("7-4"),
        ]
        for i, body in enumerate(queue, start=1):
            status, _, raw = self._req("POST", "/api/ingest", body, {"X-Device-Key": "key-alpha"})
            self.assertEqual((status, json.loads(raw).get("ack")), (200, [f"7-{i}"]))

        _, _, raw = self._req("GET", "/api/alerts")
        alerts = {a["rec_id"]: a for a in json.loads(raw)["alerts"]}
        self.assertEqual(len(alerts), 4)
        self.assertEqual({a["severity"] for a in alerts.values()}, {3})
        self.assertIsNone(alerts["7-1"]["kmh"])
        self.assertEqual(alerts["7-2"]["wheel"], "P3-L")  # Falls back to the hottest wheel
        self.assertEqual(alerts["7-3"]["trailer"], "?")
        self.assertEqual(len(self.srv.app.telegram.recent_messages()), 4)

    def test_unread_body_is_not_taken_for_the_next_request(self) -> None:
        def answers(raw: bytes) -> int:
            """Sends everything at once and counts the answers until the server closes the connection."""
            with socket.create_connection(("127.0.0.1", self.port), timeout=5.0) as conn:
                conn.sendall(raw)
                got = b""
                try:
                    for chunk in iter(lambda: conn.recv(65536), b""):
                        got += chunk
                except socket.timeout:
                    self.fail(f"still open after {got.count(b'HTTP/1.1 ')} answers to {raw[:60]!r}")
            return got.count(b"HTTP/1.1 ")

        hidden = b"GET /api/auth/me HTTP/1.1\r\nConnection: close\r\n\r\n"
        length = b"Content-Length: %d\r\n" % len(hidden)
        chunked = b"Transfer-Encoding: chunked\r\n"
        for head in (
            b"GET /api/health HTTP/1.1\r\n" + length,
            b"GET / HTTP/1.1\r\n" + length,
            b"GET /api/auth/me HTTP/1.1\r\n" + length,
            b"HEAD /api/health HTTP/1.1\r\n" + length,
            b"HEAD /missing HTTP/1.1\r\n" + length,
            b"GET /api/health HTTP/1.1\r\nContent-Length: 0\r\n" + length,
            b"GET /api/health HTTP/1.1\r\n" + chunked,
            b"POST /api/auth/logout HTTP/1.1\r\n" + chunked,
            b"POST /api/ota/deactivate HTTP/1.1\r\nContent-Length: 0\r\n" + chunked,
        ):
            self.assertEqual(answers(head + b"\r\n" + hidden), 1, head)

        # A request without a body, or with one that the server reads, keeps the connection
        for head in (
            b"GET /api/health HTTP/1.1\r\n",
            b"GET / HTTP/1.1\r\nContent-Length: 0\r\n",
            b"HEAD /api/health HTTP/1.1\r\n",
        ):
            self.assertEqual(answers(head + b"\r\n" + hidden), 2, head)
        self.assertEqual(answers(b"POST /api/auth/logout HTTP/1.1\r\nContent-Length: 2\r\n\r\n{}" + hidden), 2)

    def test_slow_request_is_dropped_at_the_deadline(self) -> None:
        with mock.patch.object(CabIngestRequestHandler, "request_deadline_sec", 0.6):
            for head in (
                b"GET / HTTP/1.1\r\nX-Slow: ",
                b"POST /api/ingest HTTP/1.1\r\nX-Device-Key: any\r\nContent-Length: 5000\r\n\r\n",
            ):
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.1) as conn:
                    conn.sendall(head)
                    start = time.monotonic()
                    closed = False
                    while not closed and time.monotonic() - start < 4.0:
                        try:
                            conn.sendall(b"x")
                            closed = conn.recv(1024) == b""
                        except socket.timeout:
                            pass
                        except ConnectionError:
                            closed = True
                    self.assertTrue(closed, head)
                    self.assertGreater(time.monotonic() - start, 0.4)

    def test_upload_slower_than_one_read_timeout_still_works(self) -> None:
        body = _cab_body("8-1")
        head = (
            "POST /api/ingest HTTP/1.1\r\nX-Device-Key: key-alpha\r\nConnection: close\r\n"
            f"Content-Length: {len(body)}\r\n\r\n"
        )
        with mock.patch.object(CabIngestRequestHandler, "socket_timeout_sec", 0.5):
            with socket.create_connection(("127.0.0.1", self.port), timeout=5.0) as conn:
                conn.sendall(head.encode())
                for i in range(0, len(body), 100):
                    time.sleep(0.15)
                    conn.sendall(body[i : i + 100])
                self.assertTrue(conn.recv(4096).startswith(b"HTTP/1.1 200"))

    def test_repeated_elevated_state_does_not_spam_alerts(self) -> None:
        r1 = _sample_record("17-600", rec_type="alarm", wheel="P3-L", reason="TEMP_DELTA_HIGH", sev=2, hot_temp=74.0)
        r2 = _sample_record("17-601", rec_type="state", wheel="", reason="TEMP_DELTA_HIGH", sev=2, hot_temp=75.0)
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [r1]}, {"X-Device-Key": "key-alpha"})
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [r2]}, {"X-Device-Key": "key-alpha"})

        _, _, alerts_raw = self._req("GET", "/api/alerts")
        self.assertEqual(len(json.loads(alerts_raw)["alerts"]), 1)

    def test_unbound_alarm_does_not_overwrite_own_truck(self) -> None:
        own = _sample_record("17-10", rec_type="state", tractor="TR_001", trailer="TL_042", sev=0, hot_temp=42.0)
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [own]}, {"X-Device-Key": "key-alpha"})

        foreign = _sample_record(
            "17-11",
            rec_type="alarm",
            tractor="TR_001",
            trailer="TL_999",
            unbound=True,
            wheel="P3-L",
            reason="TEMP_CRITICAL_BRAKE",
            sev=3,
            hot_temp=118.0,
        )
        s, _, _ = self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [foreign]}, {"X-Device-Key": "key-alpha"})
        self.assertEqual(s, 200)

        _, _, vraw = self._req("GET", "/api/vehicles/CAB_A1B2C3")
        v = json.loads(vraw)["vehicle"]
        self.assertEqual(v["trailer"], "TL_042")
        self.assertEqual(v["severity"], 0)
        self.assertLess(v["max_temp_c"], 50.0)

        _, _, araw = self._req("GET", "/api/alerts")
        alerts = json.loads(araw)["alerts"]
        self.assertEqual(len(alerts), 1)
        self.assertTrue(alerts[0]["unbound"])
        self.assertEqual(alerts[0]["trailer"], "TL_999")

    def _send(self, *recs: Dict[str, Any]) -> Dict[str, Any]:
        payload = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": list(recs)}
        status, _, raw = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})
        self.assertEqual(status, 200)
        self.assertLess(len(raw), 1023)
        return json.loads(raw)

    def test_muted_truck_is_marked_until_it_warns_again(self) -> None:
        def muted_now() -> bool:
            _, _, raw = self._req("GET", "/api/fleet")
            _, _, detail = self._req("GET", "/api/vehicles/CAB_A1B2C3")
            in_list = json.loads(raw)["vehicles"][0]["muted"]
            self.assertIs(json.loads(detail)["vehicle"]["muted"], in_list)
            return in_list

        self._send(_sample_record("1-1", ts_utc="2026-12-20T12:00:00Z"))
        self.assertFalse(muted_now())
        self._send(_sample_record("1-2", ts_utc="2026-12-20T12:10:00Z", muted=True))
        self.assertTrue(muted_now())

        # Neither an old record from the queue, nor a restart, nor another truck's trailer clears the mark
        self._send(_sample_record("1-3", ts_utc="2026-12-20T12:05:00Z"))
        self._send(_sample_record("1-4", ts_utc="2026-12-20T12:11:00Z", rec_type="boot"))
        self._send(_sample_record("1-5", ts_utc="2026-12-20T12:12:00Z", unbound=True))
        self.assertTrue(muted_now())

        self._send(
            _sample_record(
                "1-6", ts_utc="2026-12-20T12:13:00Z", rec_type="alarm", wheel="P3-L", sev=3, hot_temp=112.0, muted=True
            )
        )
        _, _, raw = self._req("GET", "/api/alerts")
        self.assertTrue(json.loads(raw)["alerts"][0]["muted"])
        self.assertIn("Тривоги вимкнено", self.srv.app.telegram.recent_messages()[0]["text"])

        self._send(_sample_record("1-7", ts_utc="2026-12-20T12:14:00Z"))
        self.assertFalse(muted_now())
        rows = self.srv.app.storage._conn.execute("SELECT rec_id FROM telemetry_records WHERE muted = 1 ORDER BY id")
        self.assertEqual([r["rec_id"] for r in rows], ["1-2", "1-6"])

    def test_hitch_history_and_priority_sorting(self) -> None:
        r1 = _sample_record("1-1", rec_type="state", tractor="TR_001", trailer="TL_042")
        r2 = _sample_record("1-2", rec_type="trailer_changed", tractor="TR_001", trailer="TL_099")
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [r1, r2]}, {"X-Device-Key": "key-alpha"})

        r3 = _sample_record("2-1", rec_type="moving_with_red", tractor="TR_002", trailer="TL_019", wheel="P3-L", reason="TEMP_CRITICAL_BRAKE", sev=3, hot_temp=114.0, kmh=60)
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_D4E5F6", "fw": "3.0.0", "recs": [r3]}, {"X-Device-Key": "key-beta"})

        _, _, fraw = self._req("GET", "/api/fleet")
        fleet = json.loads(fraw)
        self.assertEqual(fleet["vehicles"][0]["dev_id"], "CAB_D4E5F6")
        self.assertEqual(fleet["vehicles"][0]["status_code"], "moving_red")

        _, _, v1raw = self._req("GET", "/api/vehicles/CAB_A1B2C3")
        hitches = json.loads(v1raw)["hitch_history"]
        self.assertEqual(len(hitches), 2)
        self.assertEqual(hitches[0]["trailer"], "TL_099")
        self.assertIsNone(hitches[0]["to_utc"])
        self.assertEqual(hitches[1]["trailer"], "TL_042")
        self.assertIsNotNone(hitches[1]["to_utc"])

    def test_mechanic_labeling_and_ml_export_csv_jsonl(self) -> None:
        now = datetime.now(timezone.utc)
        old_ts = (now - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
        recent_ts = (now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")

        r_old = _sample_record("1-69", rec_type="alarm", ts_utc=old_ts, wheel="P3-L", reason="ML_BEARING_IMPULSE", sev=2, hot_temp=76.0)
        r_new = _sample_record("1-70", rec_type="alarm", ts_utc=recent_ts, wheel="P3-L", reason="TEMP_CRITICAL_BRAKE", sev=3, hot_temp=105.0)
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [r_old, r_new]}, {"X-Device-Key": "key-alpha"})

        _, _, araw = self._req("GET", "/api/alerts")
        alerts = json.loads(araw)["alerts"]
        self.assertEqual(len(alerts), 2)
        top_id = alerts[0]["id"]

        # Invalid label -> 400
        s_bad, _, _ = self._req("POST", f"/api/alerts/{top_id}/label", {"label": "bogus"})
        self.assertEqual(s_bad, 400)

        # Valid label with Excel formula payload -> must be neutralized in CSV export
        s_ok, _, lraw = self._req(
            "POST",
            f"/api/alerts/{top_id}/label",
            {"label": "brake_caliper", "note": "=CMD|' /C calc'!A0", "actor": "web:taras"},
        )
        self.assertEqual(s_ok, 200)
        self.assertEqual(json.loads(lraw)["alert"]["mechanic_label"], "brake_caliper")

        # Export CSV (labeled_only=1) -> UTF-8 BOM + header + 1 row, formula neutralized
        s_csv, hdrs_csv, raw_csv = self._req("GET", "/api/export/ml?format=csv&labeled_only=1")
        self.assertEqual(s_csv, 200)
        self.assertTrue(raw_csv.startswith(b"\xef\xbb\xbf"))
        self.assertIn("text/csv", hdrs_csv.get("content-type", ""))
        csv_rows = list(csv.DictReader(io.StringIO(raw_csv.decode("utf-8-sig"))))
        self.assertEqual(len(csv_rows), 1)
        self.assertEqual(csv_rows[0]["mechanic_label"], "brake_caliper")
        self.assertEqual(csv_rows[0]["mechanic_note"], "'=CMD|' /C calc'!A0")

        # Export JSONL (labeled_only=0) -> 2 lines with full wheels array
        s_jl, _, raw_jl = self._req("GET", "/api/export/ml?format=jsonl&labeled_only=0")
        self.assertEqual(s_jl, 200)
        jl_lines = [json.loads(ln) for ln in raw_jl.decode("utf-8").strip().splitlines()]
        self.assertEqual(len(jl_lines), 2)
        self.assertEqual(len(jl_lines[0]["wheels"]), 4)

        # Time-filtered history (?hours=24) includes only recent point + GPS coords
        s_v, _, vraw = self._req("GET", "/api/vehicles/CAB_A1B2C3?hours=24")
        self.assertEqual(s_v, 200)
        hist = json.loads(vraw)["history"]
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["rec_id"], "1-70")
        self.assertAlmostEqual(hist[0]["lat"], 49.8412, places=4)

        s_bad_h, _, _ = self._req("GET", "/api/vehicles/CAB_A1B2C3?hours=abc")
        self.assertEqual(s_bad_h, 400)

    def test_device_registry_crud_key_rotation_and_disable(self) -> None:
        # Register new cab board
        s, _, raw = self._req(
            "POST",
            "/api/devices",
            {"dev_id": "CAB_NEW01", "fleet_name": "Київ-Карго", "label": "Volvo FH · АА 7741 КТ"},
        )
        self.assertEqual(s, 201)
        body = json.loads(raw)
        first_key = body["device_key"]
        self.assertEqual(len(first_key), 32)

        # List devices never exposes full raw key
        _, _, list_raw = self._req("GET", "/api/devices")
        self.assertNotIn(first_key.encode("utf-8"), list_raw)

        # Ingest works immediately with new board key
        p1 = {"v": 1, "dev": "CAB_NEW01", "fw": "3.0.0", "recs": [_sample_record("n-1")]}
        s_ing, _, _ = self._req("POST", "/api/ingest", p1, {"X-Device-Key": first_key})
        self.assertEqual(s_ing, 200)

        # Rotate key -> old key rejected, new key works
        s_rot, _, rot_raw = self._req("POST", "/api/devices/CAB_NEW01/rotate-key", {})
        self.assertEqual(s_rot, 200)
        second_key = json.loads(rot_raw)["device_key"]
        self.assertNotEqual(first_key, second_key)

        p2 = {"v": 1, "dev": "CAB_NEW01", "fw": "3.0.0", "recs": [_sample_record("n-2")]}
        self.assertEqual(self._req("POST", "/api/ingest", p2, {"X-Device-Key": first_key})[0], 401)
        self.assertEqual(self._req("POST", "/api/ingest", p2, {"X-Device-Key": second_key})[0], 200)

        # Disable board via PATCH -> rejected; delete -> rejected
        s_dis, _, _ = self._req("PATCH", "/api/devices/CAB_NEW01", {"enabled": False})
        self.assertEqual(s_dis, 200)
        p3 = {"v": 1, "dev": "CAB_NEW01", "fw": "3.0.0", "recs": [_sample_record("n-3")]}
        self.assertEqual(self._req("POST", "/api/ingest", p3, {"X-Device-Key": second_key})[0], 401)

        s_del, _, _ = self._req("DELETE", "/api/devices/CAB_NEW01")
        self.assertEqual(s_del, 200)
        self.assertEqual(self._req("DELETE", "/api/devices/CAB_NEW01")[0], 404)

    def test_backfill_does_not_overwrite_live_red_and_keepalive_stays_clean(self) -> None:
        live_red = _sample_record(
            "bf-2",
            rec_type="alarm",
            ts_utc="2026-12-21T14:00:00Z",
            wheel="P3-L",
            reason="TEMP_CRITICAL_BRAKE",
            sev=3,
            hot_temp=112.0,
        )
        old_ok = _sample_record(
            "bf-1",
            rec_type="state",
            ts_utc="2026-12-21T13:00:00Z",
            sev=0,
            hot_temp=41.0,
        )
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [live_red]}, {"X-Device-Key": "key-alpha"})
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [old_ok]}, {"X-Device-Key": "key-alpha"})

        _, _, vraw = self._req("GET", "/api/vehicles/CAB_A1B2C3")
        detail = json.loads(vraw)
        # Live RED state preserved despite older backfilled GREEN packet
        self.assertEqual(detail["vehicle"]["severity"], 3)
        self.assertEqual(detail["vehicle"]["max_temp_c"], 112.0)
        # History ordered chronologically by ts_utc (13:00 before 14:00)
        self.assertEqual([h["rec_id"] for h in detail["history"]], ["bf-1", "bf-2"])

        # Reuse ONE HTTP/1.1 keep-alive connection across body-less POST with '{}' + GET
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5.0)
        try:
            conn.request("POST", "/api/ota/deactivate", body=b"{}", headers={"Content-Type": "application/json", "Content-Length": "2"})
            r1 = conn.getresponse()
            r1.read()
            self.assertEqual(r1.status, 200)

            conn.request("GET", "/api/health")
            r2 = conn.getresponse()
            r2.read()
            self.assertEqual(r2.status, 200)
        finally:
            conn.close()

    def test_ota_upload_activation_ingest_hint_and_download(self) -> None:
        fw_bytes = b"\xe9TechBIT-OTA-IMAGE-3.1.0" * 64
        expected_sha = hashlib.sha256(fw_bytes).hexdigest()

        # Upload via JSON base64 + activate
        s_up, _, up_raw = self._req(
            "POST",
            "/api/ota/releases",
            {
                "version": "3.1.0",
                "notes": "Updated bearing impulse threshold",
                "activate": True,
                "data_b64": base64.b64encode(fw_bytes).decode("ascii"),
            },
        )
        self.assertEqual(s_up, 201)
        rel = json.loads(up_raw)["release"]
        self.assertEqual(rel["sha256"], expected_sha)
        self.assertTrue(rel["is_active"])

        # Board on 3.0.0 receives fw update hint in /api/ingest response
        p_old = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [_sample_record("o-1")]}
        s_i1, _, r_i1 = self._req("POST", "/api/ingest", p_old, {"X-Device-Key": "key-alpha"})
        self.assertEqual(s_i1, 200)
        fw_hint = json.loads(r_i1)["fw"]
        self.assertIsNotNone(fw_hint)
        self.assertEqual(fw_hint["ver"], "3.1.0")
        self.assertEqual(fw_hint["sha256"], expected_sha)
        self.assertEqual(fw_hint["url"], f"http://127.0.0.1:{self.port}/api/ota/download/3.1.0")

        # Board already on 3.1.0 receives fw: null
        p_cur = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.1.0", "recs": [_sample_record("o-2")]}
        _, _, r_i2 = self._req("POST", "/api/ingest", p_cur, {"X-Device-Key": "key-alpha"})
        self.assertIsNone(json.loads(r_i2)["fw"])

        # Raw octet-stream upload for 3.2.0 (inactive)
        fw_320 = b"\xe9TechBIT-OTA-IMAGE-3.2.0" * 32
        s_raw, _, _ = self._req(
            "POST",
            "/api/ota/releases",
            fw_320,
            {
                "Content-Type": "application/octet-stream",
                "X-FW-Version": "3.2.0",
                "X-FW-Notes": "Staging",
                "X-FW-Active": "0",
            },
        )
        self.assertEqual(s_raw, 201)

        # Deactivate OTA -> fw returns null again
        self.assertEqual(self._req("POST", "/api/ota/deactivate", {})[0], 200)
        p_after = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [_sample_record("o-3")]}
        _, _, r_i3 = self._req("POST", "/api/ingest", p_after, {"X-Device-Key": "key-alpha"})
        self.assertIsNone(json.loads(r_i3)["fw"])

    def _upload(self, data: bytes, **fields: Any) -> Tuple[int, Dict[str, Any]]:
        body = {"version": "3.3.0", "activate": True, "data_b64": base64.b64encode(data).decode("ascii"), **fields}
        status, _, raw = self._req("POST", "/api/ota/releases", body)
        return status, json.loads(raw)

    def test_ota_signature_is_checked_stored_and_offered(self) -> None:
        image = b"\xe9signed image" * 64
        sig = "0123456789abcdef" * 8
        status, res = self._upload(image, sig=f" {sig.upper()}\n")
        self.assertEqual((status, res["release"]["sig"]), (201, sig))
        offer = {
            "ver": "3.3.0",
            "url": f"http://127.0.0.1:{self.port}/api/ota/download/3.3.0",
            "sha256": hashlib.sha256(image).hexdigest(),
            "size": len(image),
            "sig": sig,
        }
        self.assertEqual(self._send(_sample_record("s-1"))["fw"], offer)

        # A bad signature is refused before anything is replaced
        for bad in (sig[:-1], sig + "0", "g" + sig[1:], f"sig={sig}", sig[:64] + " " + sig[64:], 128, True):
            status, res = self._upload(b"another image", sig=bad)
            self.assertEqual(status, 400, bad)
            self.assertIn("128 hex", res["error"])
        self.assertEqual(self._send(_sample_record("s-2"))["fw"], offer)
        self.assertEqual(self._req("GET", "/api/ota/download/3.3.0")[2], image)

        # A new image does not inherit the signature of the old one
        for unsigned in ({}, {"sig": ""}, {"sig": None}):
            status, res = self._upload(b"another image", **unsigned)
            self.assertEqual((status, res["release"]["sig"]), (201, ""))
        self.assertEqual(self._send(_sample_record("s-3"))["fw"]["sig"], "")

        headers = {
            "Content-Type": "application/octet-stream",
            "X-FW-Version": "3.4.0",
            "X-FW-Active": "1",
            "X-FW-Sig": sig,
        }
        self.assertEqual(self._req("POST", "/api/ota/releases", image, headers)[0], 201)
        offered = self._send(_sample_record("s-4"))["fw"]
        self.assertEqual((offered["ver"], offered["sig"]), ("3.4.0", sig))
        self.assertEqual(
            self._req("POST", "/api/ota/releases", image, {**headers, "X-FW-Sig": "abc"})[0], 400
        )

    def test_reply_never_outgrows_the_buffer_of_the_cab(self) -> None:
        # The longest values that cab_screen_v2 accepts: five records, 191 characters of address
        self.assertEqual(self._upload(b"x" * 1000, version="999.999.999", sig="f" * 128)[0], 201)
        tail = "/api/ota/download/999.999.999"
        base = "https://fleet.example/"
        recs = [_sample_record(f"4294967295-429496729{i}") for i in range(5)]
        ids = [r["id"] for r in recs]
        app = self.srv.app
        app.config = dataclasses.replace(app.config, public_base_url=base + "a" * (191 - len(base + tail)))
        reply = self._send(*recs)
        self.assertEqual((reply["ack"], len(reply["fw"]["url"])), (ids, 191))

        # When it does not fit, the offer gives way and the ack stays whole
        app.config = dataclasses.replace(app.config, public_base_url=base + "a" * 700)
        with mock.patch.object(server_module.sys, "stderr", io.StringIO()) as err:
            self.assertEqual(self._send(*recs), {"ack": ids, "cfg": 1, "fw": None})
        self.assertIn("update 999.999.999 not offered", err.getvalue())

    def test_fault_injection_modes_and_admin_token(self) -> None:
        self.assertEqual(self._req("POST", "/api/admin/fault-mode", {"mode": "http_500"})[0], 401)
        self.assertEqual(
            self._req("POST", "/api/admin/fault-mode", {"mode": "http_500"}, {"X-Admin-Token": "secret-admin-42"})[0],
            200,
        )

        payload = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [_sample_record("f-1")]}
        self.assertEqual(self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})[0], 500)

        self._req("POST", "/api/admin/fault-mode", {"mode": "drop_ack"}, {"X-Admin-Token": "secret-admin-42"})
        s_da, _, raw_da = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})
        self.assertEqual(s_da, 200)
        self.assertEqual(json.loads(raw_da)["ack"], [])

        self._req("POST", "/api/admin/fault-mode", {"mode": "silent"}, {"X-Admin-Token": "secret-admin-42"})
        with self.assertRaises((http.client.RemoteDisconnected, ConnectionError, OSError)):
            self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})

        self._req("POST", "/api/admin/fault-mode", {"mode": "normal"}, {"X-Admin-Token": "secret-admin-42"})
        s_norm, _, raw_norm = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})
        self.assertEqual(s_norm, 200)
        self.assertEqual(json.loads(raw_norm)["ack"], ["f-1"])

    def test_security_headers_static_and_edge_errors(self) -> None:
        s, hdrs, data = self._req("GET", "/")
        self.assertEqual(s, 200)
        self.assertIn("script-src 'self'", hdrs.get("content-security-policy", ""))
        self.assertIn("tile.openstreetmap.org", hdrs.get("content-security-policy", ""))
        self.assertEqual(hdrs.get("x-frame-options"), "DENY")
        self.assertEqual(hdrs.get("referrer-policy"), "strict-origin-when-cross-origin")
        self.assertIn(b"TechBIT", data)

        s_trav, _, _ = self._req("GET", "/../server.py")
        self.assertIn(s_trav, (403, 404))

        self.assertEqual(self._req("HEAD", "/api/health")[0], 200)
        self.assertEqual(self._req("GET", "/api/alerts?limit=notanumber")[0], 400)

        self.srv.app.config.allow_demo_keys = False
        self.assertEqual(self._req("POST", "/api/demo/scenario", {"scenario": "seed_fleet"})[0], 403)


class TestWorkerPool(_HttpTestMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        devices = {"CAB_A1B2C3": DeviceRecord("CAB_A1B2C3", "key-alpha", "Львів-Транс", "DAF XF")}
        self.app = IngestApp(ServerConfig(data_dir=Path(self._tmp.name), allow_demo_keys=False, devices=devices))
        self.addCleanup(self.app.close)

    def _serve(self, **kwargs: Any) -> None:
        srv = CabIngestHttpServer(("127.0.0.1", 0), self.app, **kwargs)
        self.port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()

        def stop() -> None:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=2.0)

        self.addCleanup(stop)

    def _open(self, request: bytes) -> socket.socket:
        conn = socket.create_connection(("127.0.0.1", self.port), timeout=5.0)
        self.addCleanup(conn.close)
        conn.sendall(request)
        return conn

    def _wait_for_status(self, path: str, status: int) -> None:
        for _ in range(50):
            if self._req("GET", path)[0] == status:
                return
            time.sleep(0.05)
        self.fail(f"{path} never answered {status}")

    def test_busy_console_leaves_workers_for_cab_uploads(self) -> None:
        self._serve(max_workers=4, ingest_reserved=2)
        slow = [self._open(b"POST /api/auth/login HTTP/1.1\r\nContent-Length: 50\r\n\r\n{") for _ in range(2)]
        self._wait_for_status("/api/health", 503)
        status, _, _ = self._req("POST", "/api/ingest", _cab_body("1-1"), {"X-Device-Key": "key-alpha"})
        self.assertEqual(status, 200)
        for conn in slow:
            conn.sendall(b"x" * 49)
            self.assertTrue(conn.recv(4096).startswith(b"HTTP/1.1 400"))
        self._wait_for_status("/api/health", 200)

    def test_live_streams_cannot_take_all_workers(self) -> None:
        self._serve()
        streams = [self._open(b"GET /api/stream HTTP/1.1\r\n\r\n") for _ in range(16)]
        for conn in streams:
            self.assertTrue(conn.recv(64).startswith(b"HTTP/1.1 200"))
        self.assertEqual(self._req("GET", "/api/stream")[0], 503)
        self.assertEqual(self._req("GET", "/api/health")[0], 200)
        self.app.broker.close()


class TestAuthenticatedServer(_HttpTestMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._tmp.name)
        self.cfg = ServerConfig(
            host="127.0.0.1",
            port=0,
            data_dir=self.data_dir,
            allow_demo_keys=False,
            trust_proxy=True,
            dispatcher_user="dispatcher",
            dispatcher_password=make_password_hash("pilot-pass-2026", iterations=20_000),
            devices={
                "CAB_A1B2C3": DeviceRecord("CAB_A1B2C3", "key-alpha", "Львів-Транс", "DAF XF"),
            },
        )
        self.srv = create_server(self.cfg)
        self.port = self.srv.server_address[1]
        self._thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self.srv.app.close()
        self._thread.join(timeout=2.0)
        self._tmp.cleanup()

    def test_auth_gate_csrf_ota_board_download_and_rate_limit(self) -> None:
        # Anonymous dispatcher APIs are blocked
        s_me, _, r_me = self._req("GET", "/api/auth/me")
        self.assertEqual(s_me, 200)
        self.assertEqual(json.loads(r_me), {"auth_enabled": True, "authenticated": False, "user": None})
        self.assertEqual(self._req("GET", "/api/fleet")[0], 401)
        self.assertEqual(self._req("GET", "/api/devices")[0], 401)
        self.assertEqual(self._req("GET", "/api/export/ml")[0], 401)

        # Modem ingest still succeeds without browser session
        p = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [_sample_record("a-1")]}
        self.assertEqual(self._req("POST", "/api/ingest", p, {"X-Device-Key": "key-alpha"})[0], 200)

        # Login with valid PBKDF2 password issues HttpOnly cookie
        s_in, hdrs_in, _ = self._req(
            "POST",
            "/api/auth/login",
            {"username": "dispatcher", "password": "pilot-pass-2026"},
        )
        self.assertEqual(s_in, 200)
        set_cookie = hdrs_in.get("set-cookie", "")
        self.assertIn("HttpOnly", set_cookie)
        self.assertIn("SameSite=Lax", set_cookie)
        cookie_pair = set_cookie.split(";", 1)[0]

        # Authenticated dispatcher requests pass
        self.assertEqual(self._req("GET", "/api/fleet", headers={"Cookie": cookie_pair})[0], 200)

        # Cross-site mutating request rejected by CSRF guard
        s_csrf, _, _ = self._req(
            "POST",
            "/api/devices",
            {"dev_id": "CAB_CSRF1"},
            {"Cookie": cookie_pair, "Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(s_csrf, 403)

        # Upload OTA as dispatcher, then download OTA as board (X-Device-Id + X-Device-Key)
        fw_data = b"ESP32-S3-OTA-BINARY-DATA" * 16
        s_up, _, _ = self._req(
            "POST",
            "/api/ota/releases",
            fw_data,
            {
                "Cookie": cookie_pair,
                "Content-Type": "application/octet-stream",
                "X-FW-Version": "3.1.0",
                "X-FW-Active": "1",
            },
        )
        self.assertEqual(s_up, 201)

        # Anonymous OTA download blocked
        self.assertEqual(self._req("GET", "/api/ota/download/3.1.0")[0], 401)
        # Board OTA download succeeds with X-Device-Id + X-Device-Key
        s_dl, hdrs_dl, body_dl = self._req(
            "GET",
            "/api/ota/download/3.1.0",
            headers={"X-Device-Id": "CAB_A1B2C3", "X-Device-Key": "key-alpha"},
        )
        self.assertEqual(s_dl, 200)
        self.assertEqual(body_dl, fw_data)
        self.assertEqual(hdrs_dl.get("x-firmware-sha256"), hashlib.sha256(fw_data).hexdigest())

        # Verify download_count incremented
        _, _, ota_raw = self._req("GET", "/api/ota/releases", headers={"Cookie": cookie_pair})
        self.assertEqual(json.loads(ota_raw)["releases"][0]["download_count"], 1)

        # Logout clears cookie AND revokes token server-side
        s_out, hdrs_out, _ = self._req("POST", "/api/auth/logout", {}, {"Cookie": cookie_pair})
        self.assertEqual(s_out, 200)
        self.assertIn("Max-Age=0", hdrs_out.get("set-cookie", ""))
        self.assertEqual(self._req("GET", "/api/fleet", headers={"Cookie": cookie_pair})[0], 401)

        # Login rate limiter isolates per X-Forwarded-For IP behind trusted proxy
        for _ in range(10):
            self.assertEqual(
                self._req(
                    "POST",
                    "/api/auth/login",
                    {"username": "dispatcher", "password": "bad"},
                    {"X-Forwarded-For": "203.0.113.10"},
                )[0],
                401,
            )
        self.assertEqual(
            self._req(
                "POST",
                "/api/auth/login",
                {"username": "dispatcher", "password": "bad"},
                {"X-Forwarded-For": "203.0.113.10"},
            )[0],
            429,
        )
        # Legitimate dispatcher from another IP is NOT locked out!
        self.assertEqual(
            self._req(
                "POST",
                "/api/auth/login",
                {"username": "dispatcher", "password": "pilot-pass-2026"},
                {"X-Forwarded-For": "198.51.100.22"},
            )[0],
            200,
        )


if __name__ == "__main__":
    unittest.main()
