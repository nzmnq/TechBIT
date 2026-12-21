"""TechBIT cab_screen_v2 Ingest Server & Fleet Dispatcher Console.

Zero-dependency Python 3.11+ HTTP + SSE server implementing:
- Spec Section 9.3: POST /api/ingest (X-Device-Key auth, JSON validation, ack)
- Spec Section 9.4: JSON Lines raw log + fault injection modes (normal/http_500/silent/drop_ack)
- SQLite WAL structured fleet state, hitch history, alerts, and ML feedback labels
- Telegram Bot instant dispatcher notifications + mechanic inline callback polling
- Real-time SSE web dispatcher console (`web/`) with strict CSP security headers

Run locally:
    python -m tools.cab_ingest.server --seed-demo
"""

from __future__ import annotations

import argparse
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
import signal
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from .config import ServerConfig, load_config
from .demo_feed import build_scenario_batch
from .storage import FleetStorage
from .telegram_bot import TelegramNotifier
from .validator import ValidationError, validate_ingest_batch


WEB_DIR = Path(__file__).resolve().parent / "web"
VALID_FAULT_MODES = frozenset({"normal", "http_500", "silent", "drop_ack"})

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".ico": "image/x-icon",
}

CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "font-src 'self'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'"
)


class EventBroker:
    """Thread-safe Server-Sent Events pub/sub fan-out with bounded per-client queues."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: List[queue.Queue[str]] = []

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=32)
        with self._lock:
            self._clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)

    def publish(self, event_name: str, payload: Dict[str, Any]) -> None:
        frame = f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n"
        with self._lock:
            dead: List[queue.Queue[str]] = []
            for q in self._clients:
                try:
                    q.put_nowait(frame)
                except queue.Full:
                    try:
                        q.get_nowait()
                        q.put_nowait(frame)
                    except queue.Empty:
                        dead.append(q)
            for q in dead:
                if q in self._clients:
                    self._clients.remove(q)


class IngestApp:
    """Shared application state wired into ThreadingHTTPServer."""

    def __init__(self, config: ServerConfig, silent_sleep_sec: float = 8.0) -> None:
        self.config = config
        self.silent_sleep_sec = silent_sleep_sec
        self.storage = FleetStorage(
            db_path=config.db_path,
            jsonl_path=config.jsonl_path,
            offline_after_sec=config.offline_after_sec,
        )
        self.broker = EventBroker()
        self._fault_lock = threading.Lock()
        self._fault_mode = config.fault_mode if config.fault_mode in VALID_FAULT_MODES else "normal"
        self.telegram = TelegramNotifier(
            bot_token=config.telegram_bot_token,
            chat_id=config.telegram_chat_id,
            public_base_url=config.public_base_url,
            on_label_callback=self._on_telegram_label,
        )

    @property
    def fault_mode(self) -> str:
        with self._fault_lock:
            return self._fault_mode

    def set_fault_mode(self, mode: str) -> str:
        if mode not in VALID_FAULT_MODES:
            raise ValueError(f"Unsupported fault mode: {mode!r}")
        with self._fault_lock:
            self._fault_mode = mode
        self.broker.publish("fault_mode", {"fault_mode": mode})
        return mode

    def _on_telegram_label(self, alert_id: int, label: str, actor: str) -> None:
        updated = self.storage.set_alert_label(alert_id, label, labeled_by=actor)
        if updated is not None:
            self.broker.publish("alert_labeled", {"alert": updated})

    def process_ingest(
        self,
        raw_payload: Dict[str, Any],
        device_key: str,
    ) -> Tuple[int, Dict[str, Any]]:
        """Executes the full Spec 9.3 ingest pipeline (auth -> validate -> store -> notify)."""
        try:
            batch = validate_ingest_batch(raw_payload)
        except ValidationError as exc:
            return HTTPStatus.BAD_REQUEST, {"error": "validation_error", "detail": str(exc)}

        dev_rec = self.config.verify_device_key(batch.dev_id, device_key)
        if dev_rec is None:
            return HTTPStatus.UNAUTHORIZED, {"error": "invalid_device_key"}

        acked_ids, new_alerts, duplicates = self.storage.ingest_batch(
            batch,
            fleet_name=dev_rec.fleet,
            device_label=dev_rec.label,
            raw_payload=raw_payload,
        )

        for alert in new_alerts:
            if alert["severity"] >= 2 or alert["type"] == "trailer_changed":
                self.telegram.notify_alert(alert)

        self.broker.publish(
            "fleet_update",
            {
                "dev": batch.dev_id,
                "acked": len(acked_ids),
                "duplicates": duplicates,
                "new_alerts": len(new_alerts),
            },
        )

        if self.fault_mode == "drop_ack":
            return HTTPStatus.OK, {"ack": [], "cfg": self.config.cfg_version, "fw": None}

        return HTTPStatus.OK, {"ack": acked_ids, "cfg": self.config.cfg_version, "fw": None}

    def run_demo_scenario(self, scenario: str) -> Dict[str, Any]:
        if not self.config.allow_demo_keys:
            raise PermissionError("Demo scenarios are disabled in production mode")
        batches = build_scenario_batch(scenario)
        total_acked = 0
        for _dev_id, dev_key, payload in batches:
            code, resp = self.process_ingest(payload, dev_key)
            if code != HTTPStatus.OK:
                raise RuntimeError(f"Demo ingest failed ({code}): {resp}")
            total_acked += len(resp.get("ack", []))
        return {
            "ok": True,
            "scenario": scenario,
            "acked": total_acked,
            "focus_dev": batches[0][0] if len(batches) == 1 else None,
        }

    def close(self) -> None:
        self.telegram.stop()
        self.storage.close()


class CabIngestHttpServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: Tuple[str, int], app: IngestApp) -> None:
        self.app = app
        super().__init__(server_address, CabIngestRequestHandler)


class CabIngestRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Compact structured access log on stderr (quiet for SSE keepalives)
        sys.stderr.write(f"[cab_ingest] {self.address_string()} - {fmt % args}\n")

    @property
    def app(self) -> IngestApp:
        return self.server.app  # type: ignore[attr-defined]

    def _send_security_headers(self, *, is_api: bool) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP_HEADER)
        if is_api:
            self.send_header("Cache-Control", "no-store")

    def _send_json(self, status: int, body: Any) -> None:
        raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self._send_security_headers(is_api=True)
        if status >= 400:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> Tuple[Optional[Any], Optional[Tuple[int, Dict[str, Any]]]]:
        cl_raw = self.headers.get("Content-Length")
        if cl_raw is None:
            return None, (HTTPStatus.LENGTH_REQUIRED, {"error": "missing_content_length"})
        try:
            length = int(cl_raw)
        except ValueError:
            return None, (HTTPStatus.BAD_REQUEST, {"error": "invalid_content_length"})
        if length <= 0:
            return None, (HTTPStatus.BAD_REQUEST, {"error": "empty_body"})
        if length > self.app.config.max_body_bytes:
            return None, (HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "payload_too_large"})

        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8")), None
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return None, (HTTPStatus.BAD_REQUEST, {"error": "invalid_json", "detail": str(exc)})

    def _extract_device_key(self) -> str:
        key = self.headers.get("X-Device-Key", "").strip()
        if key:
            return key
        auth = self.headers.get("Authorization", "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return ""

    def _serve_static(self, rel_path: str) -> None:
        clean = "index.html" if rel_path in ("", "/") else rel_path.lstrip("/")
        target = (WEB_DIR / clean).resolve()
        try:
            target.relative_to(WEB_DIR.resolve())
        except ValueError:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
            return

        if not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return

        data = target.read_bytes()
        ctype = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
        self.send_response(HTTPStatus.OK)
        self._send_security_headers(is_api=False)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _handle_sse(self) -> None:
        self.send_response(HTTPStatus.OK)
        self._send_security_headers(is_api=True)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        q = self.app.broker.subscribe()
        try:
            self.wfile.write(b"event: connected\ndata: {\"ok\":true}\n\n")
            self.wfile.flush()
            while True:
                try:
                    frame = q.get(timeout=15.0)
                    self.wfile.write(frame.encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.app.broker.unsubscribe(q)
            self.close_connection = True

    def do_HEAD(self) -> None:
        if urlparse(self.path).path == "/api/health":
            self.send_response(HTTPStatus.OK)
            self._send_security_headers(is_api=True)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(HTTPStatus.NOT_FOUND)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "devices_configured": len(self.app.config.devices),
                    "demo_enabled": self.app.config.allow_demo_keys,
                    "fault_mode": self.app.fault_mode,
                    "telegram_live": self.app.telegram.is_live,
                },
            )
            return

        if path == "/api/fleet":
            overview = self.app.storage.get_fleet_overview()
            overview["fault_mode"] = self.app.fault_mode
            overview["demo_enabled"] = self.app.config.allow_demo_keys
            overview["telegram_live"] = self.app.telegram.is_live
            overview["telegram_recent"] = self.app.telegram.recent_messages()[:10]
            self._send_json(HTTPStatus.OK, overview)
            return

        if path.startswith("/api/vehicles/"):
            dev_id = path[len("/api/vehicles/") :].strip("/")
            detail = self.app.storage.get_vehicle_detail(dev_id)
            if detail is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "vehicle_not_found"})
            else:
                self._send_json(HTTPStatus.OK, detail)
            return

        if path == "/api/alerts":
            only_unrev = qs.get("unreviewed", ["0"])[0] in ("1", "true")
            try:
                limit = min(200, max(1, int(qs.get("limit", ["80"])[0])))
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_limit"})
                return
            self._send_json(
                HTTPStatus.OK,
                {"alerts": self.app.storage.list_alerts(limit=limit, only_unreviewed=only_unrev)},
            )
            return

        if path == "/api/admin/fault-mode":
            self._send_json(HTTPStatus.OK, {"fault_mode": self.app.fault_mode})
            return

        if path == "/api/stream":
            self._handle_sse()
            return

        if path.startswith("/api/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown_endpoint"})
            return

        self._serve_static(path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        # Spec Section 9.3 & 9.4 ingest endpoint
        if path in ("/api/ingest", "/api/v1/ingest"):
            mode = self.app.fault_mode
            if mode == "http_500":
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "injected_fault_500"})
                return
            if mode == "silent":
                time.sleep(self.app.silent_sleep_sec)
                self.close_connection = True
                return

            payload, err = self._read_json_body()
            if err is not None:
                self._send_json(err[0], err[1])
                return

            status, resp = self.app.process_ingest(payload, self._extract_device_key())
            self._send_json(status, resp)
            return

        # Mechanic ML feedback labeling: POST /api/alerts/<id>/label
        if path.startswith("/api/alerts/") and path.endswith("/label"):
            parts = path.strip("/").split("/")
            if len(parts) != 4:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_alert_path"})
                return
            try:
                alert_id = int(parts[2])
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_alert_id"})
                return

            payload, err = self._read_json_body()
            if err is not None:
                self._send_json(err[0], err[1])
                return
            if not isinstance(payload, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "body_must_be_object"})
                return

            label = str(payload.get("label", "")).strip()
            note = str(payload.get("note", "")).strip()
            actor = str(payload.get("actor", "web:dispatcher")).strip() or "web:dispatcher"
            try:
                updated = self.app.storage.set_alert_label(alert_id, label, note=note, labeled_by=actor)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            if updated is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "alert_not_found"})
                return

            self.app.broker.publish("alert_labeled", {"alert": updated})
            self._send_json(HTTPStatus.OK, {"ok": True, "alert": updated})
            return

        # Spec 9.4 fault injection toggle: POST /api/admin/fault-mode
        if path == "/api/admin/fault-mode":
            if self.app.config.admin_token:
                provided = self.headers.get("X-Admin-Token", "").strip()
                if not hmac.compare_digest(
                    self.app.config.admin_token.encode("utf-8"), provided.encode("utf-8")
                ):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "invalid_admin_token"})
                    return
            payload, err = self._read_json_body()
            if err is not None:
                self._send_json(err[0], err[1])
                return
            if not isinstance(payload, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "body_must_be_object"})
                return
            try:
                mode = self.app.set_fault_mode(str(payload.get("mode", "")).strip().lower())
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "fault_mode": mode})
            return

        # Local interactive demo injector: POST /api/demo/scenario
        if path == "/api/demo/scenario":
            payload, err = self._read_json_body()
            if err is not None:
                self._send_json(err[0], err[1])
                return
            if not isinstance(payload, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "body_must_be_object"})
                return
            scenario = str(payload.get("scenario", "")).strip()
            try:
                res = self.app.run_demo_scenario(scenario)
            except PermissionError as exc:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
                return
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, res)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown_endpoint"})


def create_server(config: ServerConfig, silent_sleep_sec: float = 8.0) -> CabIngestHttpServer:
    app = IngestApp(config=config, silent_sleep_sec=silent_sleep_sec)
    if config.telegram_poll_callbacks:
        app.telegram.start_polling()
    return CabIngestHttpServer((config.host, config.port), app)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="TechBIT cab_screen_v2 ingest receiver & dispatcher web console"
    )
    parser.add_argument("--host", default=None, help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Listen port (default: 8787)")
    parser.add_argument("--data-dir", type=Path, default=None, help="Directory for fleet.db and ingest.jsonl")
    parser.add_argument("--devices", type=Path, default=None, help="Path to devices.json key registry")
    parser.add_argument(
        "--fault-mode",
        choices=["normal", "http_500", "silent", "drop_ack"],
        default=None,
        help="Spec 9.4 fault injection mode for testing cab_screen_v2 retries",
    )
    parser.add_argument("--no-demo", action="store_true", help="Disable demo keys and demo scenario endpoints")
    parser.add_argument(
        "--seed-demo",
        action="store_true",
        help="Seed 4 realistic Ukrainian trucks if the database is currently empty",
    )
    args = parser.parse_args()

    cfg = load_config(
        host=args.host,
        port=args.port,
        data_dir=args.data_dir,
        devices_file=args.devices,
        allow_demo_keys=False if args.no_demo else None,
        fault_mode=args.fault_mode,
    )
    srv = create_server(cfg)

    if args.seed_demo and cfg.allow_demo_keys:
        if srv.app.storage.get_fleet_overview()["counts"]["total"] == 0:
            srv.app.run_demo_scenario("seed_fleet")

    def _shutdown(_signum: int, _frame: Any) -> None:
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    tg_state = "LIVE" if srv.app.telegram.is_live else "DRY-RUN (set TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID)"
    print(f"TechBIT Dispatcher & Ingest Server running at http://{cfg.host}:{cfg.port}/")
    print(f"  Ingest API : POST http://{cfg.host}:{cfg.port}/api/ingest  (header: X-Device-Key)")
    print(f"  Database   : {cfg.db_path}")
    print(f"  JSONL log  : {cfg.jsonl_path}")
    print(f"  Telegram   : {tg_state}")
    print(f"  Devices    : {len(cfg.devices)} registered | fault_mode={srv.app.fault_mode}")

    try:
        srv.serve_forever()
    finally:
        srv.server_close()
        srv.app.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
