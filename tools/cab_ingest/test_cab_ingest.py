"""Comprehensive unit & HTTP integration tests for TechBIT cab_ingest."""

from __future__ import annotations

import base64
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from typing import Any, Dict, Tuple

from tools.cab_ingest.auth import (
    SessionManager,
    is_newer_version,
    make_password_hash,
    parse_semver,
    verify_password,
)
from tools.cab_ingest.config import DeviceRecord, ServerConfig
from tools.cab_ingest.demo_feed import build_scenario_batch
from tools.cab_ingest.server import create_server
from tools.cab_ingest.telegram_bot import format_telegram_alert, parse_callback_data
from tools.cab_ingest.validator import ValidationError, validate_ingest_batch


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
    }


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

        # Reject "w": "OK" inside wheels[] and formula-like reason
        with self.assertRaises(ValidationError):
            validate_ingest_batch(
                {
                    "v": 1,
                    "dev": "CAB_01",
                    "recs": [
                        {
                            "id": "2-3",
                            "t": "2026-12-20T12:02:00Z",
                            "type": "state",
                            "wheels": [{"w": "OK", "c": 40.0, "vib": 0, "sev": 0}],
                        }
                    ],
                }
            )
        with self.assertRaises(ValidationError):
            validate_ingest_batch(
                {
                    "v": 1,
                    "dev": "CAB_01",
                    "recs": [{"id": "2-4", "type": "state", "reason": "=CMD|calc", "wheels": []}],
                }
            )

    def test_rejects_bad_version_and_physical_bounds(self) -> None:
        with self.assertRaises(ValidationError):
            validate_ingest_batch({"v": 2, "dev": "CAB_01", "recs": [_sample_record()]})
        with self.assertRaises(ValidationError):
            validate_ingest_batch({"v": 1, "dev": "CAB_01", "recs": []})

        bad_temp = _sample_record(hot_temp=700.0)
        with self.assertRaises(ValidationError):
            validate_ingest_batch({"v": 1, "dev": "CAB_01", "recs": [bad_temp]})

        bad_vbus = _sample_record()
        bad_vbus["vbus"] = 70.0
        with self.assertRaises(ValidationError):
            validate_ingest_batch({"v": 1, "dev": "CAB_01", "recs": [bad_vbus]})

        bad_wheel = _sample_record(wheel="X9-Z")
        with self.assertRaises(ValidationError):
            validate_ingest_batch({"v": 1, "dev": "CAB_01", "recs": [bad_wheel]})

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
