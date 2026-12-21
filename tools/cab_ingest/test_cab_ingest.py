"""Comprehensive unit & HTTP integration tests for TechBIT cab_ingest."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from typing import Any, Dict, Tuple

from tools.cab_ingest.config import DeviceRecord, ServerConfig
from tools.cab_ingest.demo_feed import build_scenario_batch
from tools.cab_ingest.server import create_server
from tools.cab_ingest.telegram_bot import format_telegram_alert, parse_callback_data
from tools.cab_ingest.validator import ValidationError, validate_ingest_batch


def _sample_record(
    rec_id: str = "17-101",
    *,
    rec_type: str = "state",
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
        "t": "2026-12-20T12:00:00Z",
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
                    "t": "2026-12-20T10:05:00Z",
                    "type": "module_lost",
                    "tractor": "TR_1",
                    "trailer": "TL_2",
                    "wheels": [],
                }
            ],
        }
        batch = validate_ingest_batch(payload)
        self.assertEqual(batch.records[0].severity, 2)

    def test_rejects_bad_version_and_physical_bounds(self) -> None:
        with self.assertRaises(ValidationError):
            validate_ingest_batch({"v": 2, "dev": "CAB_01", "recs": [_sample_record()]})
        with self.assertRaises(ValidationError):
            validate_ingest_batch({"v": 1, "dev": "CAB_01", "recs": []})

        bad_temp = _sample_record(hot_temp=450.0)
        with self.assertRaises(ValidationError):
            validate_ingest_batch({"v": 1, "dev": "CAB_01", "recs": [bad_temp]})

        bad_vbus = _sample_record()
        bad_vbus["vbus"] = 48.0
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


class TestIngestHttpServer(unittest.TestCase):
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

    def test_auth_headers_and_rejection(self) -> None:
        payload = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [_sample_record("1-1")]}

        # Missing key -> 401
        status, _, _ = self._req("POST", "/api/ingest", payload)
        self.assertEqual(status, 401)

        # Wrong key -> 401
        status, _, _ = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "wrong"})
        self.assertEqual(status, 401)

        # Valid X-Device-Key -> 200 + ack
        status, hdrs, raw = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})
        self.assertEqual(status, 200)
        self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
        body = json.loads(raw)
        self.assertEqual(body, {"ack": ["1-1"], "cfg": 1, "fw": None})

        # Valid Authorization: Bearer fallback on /api/v1/ingest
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
        # Spec 9.3/9.4: duplicate MUST still be acknowledged so cab_screen_v2 clears LittleFS queue
        self.assertEqual(json.loads(r1)["ack"], ["17-500"])
        self.assertEqual(json.loads(r2)["ack"], ["17-500"])

        _, _, alerts_raw = self._req("GET", "/api/alerts")
        alerts = json.loads(alerts_raw)["alerts"]
        self.assertEqual(len(alerts), 1)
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
        # Truck 1: normal, then trailer change to TL_099
        r1 = _sample_record("1-1", rec_type="state", tractor="TR_001", trailer="TL_042")
        r2 = _sample_record("1-2", rec_type="trailer_changed", tractor="TR_001", trailer="TL_099")
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [r1, r2]}, {"X-Device-Key": "key-alpha"})

        # Truck 2: moving_with_red -> must sort first (priority 0)
        r3 = _sample_record("2-1", rec_type="moving_with_red", tractor="TR_002", trailer="TL_019", wheel="P3-L", reason="TEMP_CRITICAL_BRAKE", sev=3, hot_temp=114.0, kmh=60)
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_D4E5F6", "fw": "3.0.0", "recs": [r3]}, {"X-Device-Key": "key-beta"})

        _, _, fraw = self._req("GET", "/api/fleet")
        fleet = json.loads(fraw)
        self.assertEqual(fleet["vehicles"][0]["dev_id"], "CAB_D4E5F6")
        self.assertEqual(fleet["vehicles"][0]["status_code"], "moving_red")
        self.assertEqual(fleet["counts"]["red"], 1)
        self.assertEqual(fleet["counts"]["ok"], 1)

        _, _, v1raw = self._req("GET", "/api/vehicles/CAB_A1B2C3")
        hitches = json.loads(v1raw)["hitch_history"]
        self.assertEqual(len(hitches), 2)
        self.assertEqual(hitches[0]["trailer"], "TL_099")
        self.assertIsNone(hitches[0]["to_utc"])
        self.assertEqual(hitches[1]["trailer"], "TL_042")
        self.assertIsNotNone(hitches[1]["to_utc"])

    def test_mechanic_labeling_api_and_telegram_callback(self) -> None:
        r1 = _sample_record("1-70", rec_type="alarm", wheel="P3-L", reason="TEMP_CRITICAL_BRAKE", sev=3, hot_temp=105.0)
        self._req("POST", "/api/ingest", {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [r1]}, {"X-Device-Key": "key-alpha"})

        _, _, fraw = self._req("GET", "/api/fleet")
        self.assertEqual(json.loads(fraw)["unreviewed_alerts"], 1)

        _, _, araw = self._req("GET", "/api/alerts")
        alert_id = json.loads(araw)["alerts"][0]["id"]

        # Invalid label -> 400
        s_bad, _, _ = self._req("POST", f"/api/alerts/{alert_id}/label", {"label": "bogus"})
        self.assertEqual(s_bad, 400)

        # Valid label -> 200 and unreviewed drops to 0
        s_ok, _, lraw = self._req(
            "POST",
            f"/api/alerts/{alert_id}/label",
            {"label": "brake_caliper", "note": "Закис супорт", "actor": "web:taras"},
        )
        self.assertEqual(s_ok, 200)
        labeled = json.loads(lraw)["alert"]
        self.assertEqual(labeled["mechanic_label"], "brake_caliper")
        self.assertEqual(labeled["labeled_by"], "web:taras")

        _, _, fraw2 = self._req("GET", "/api/fleet")
        self.assertEqual(json.loads(fraw2)["unreviewed_alerts"], 0)

        # Nonexistent alert -> 404
        s_404, _, _ = self._req("POST", "/api/alerts/99999/label", {"label": "bearing"})
        self.assertEqual(s_404, 404)

    def test_fault_injection_modes_and_admin_token(self) -> None:
        # Admin token required when configured
        s_unauth, _, _ = self._req("POST", "/api/admin/fault-mode", {"mode": "http_500"})
        self.assertEqual(s_unauth, 401)

        s_ok, _, _ = self._req(
            "POST",
            "/api/admin/fault-mode",
            {"mode": "http_500"},
            {"X-Admin-Token": "secret-admin-42"},
        )
        self.assertEqual(s_ok, 200)

        payload = {"v": 1, "dev": "CAB_A1B2C3", "fw": "3.0.0", "recs": [_sample_record("f-1")]}
        s_500, _, _ = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})
        self.assertEqual(s_500, 500)

        # drop_ack: stores data but returns empty ack
        self._req(
            "POST",
            "/api/admin/fault-mode",
            {"mode": "drop_ack"},
            {"X-Admin-Token": "secret-admin-42"},
        )
        s_da, _, raw_da = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})
        self.assertEqual(s_da, 200)
        self.assertEqual(json.loads(raw_da)["ack"], [])

        # silent: closes socket without HTTP response
        self._req(
            "POST",
            "/api/admin/fault-mode",
            {"mode": "silent"},
            {"X-Admin-Token": "secret-admin-42"},
        )
        with self.assertRaises((http.client.RemoteDisconnected, ConnectionError, OSError)):
            self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})

        # Restore normal -> retry of f-1 returns ack=["f-1"]
        self._req(
            "POST",
            "/api/admin/fault-mode",
            {"mode": "normal"},
            {"X-Admin-Token": "secret-admin-42"},
        )
        s_norm, _, raw_norm = self._req("POST", "/api/ingest", payload, {"X-Device-Key": "key-alpha"})
        self.assertEqual(s_norm, 200)
        self.assertEqual(json.loads(raw_norm)["ack"], ["f-1"])

    def test_security_headers_static_and_edge_errors(self) -> None:
        # Static index + CSP
        s, hdrs, data = self._req("GET", "/")
        self.assertEqual(s, 200)
        self.assertIn("script-src 'self'", hdrs.get("content-security-policy", ""))
        self.assertEqual(hdrs.get("x-frame-options"), "DENY")
        self.assertIn(b"TechBIT", data)

        # Path traversal blocked
        s_trav, _, _ = self._req("GET", "/../server.py")
        self.assertIn(s_trav, (403, 404))

        # HEAD /api/health
        s_head, _, _ = self._req("HEAD", "/api/health")
        self.assertEqual(s_head, 200)

        # Bad query param
        s_lim, _, _ = self._req("GET", "/api/alerts?limit=notanumber")
        self.assertEqual(s_lim, 400)

        # Production mode disables demo endpoint
        self.srv.app.config.allow_demo_keys = False
        s_demo, _, _ = self._req("POST", "/api/demo/scenario", {"scenario": "seed_fleet"})
        self.assertEqual(s_demo, 403)


if __name__ == "__main__":
    unittest.main()
