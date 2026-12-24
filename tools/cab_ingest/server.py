"""TechBIT cab_screen_v2 Ingest Server & Fleet Dispatcher Console.

Zero-dependency Python 3.11+ HTTP + SSE server implementing:
- Spec Section 9.3: POST /api/ingest (X-Device-Key auth, JSON validation, ack, OTA fw hint)
- Spec Section 9.4: JSON Lines raw log + fault injection modes (normal/http_500/silent/drop_ack)
- SQLite WAL structured fleet state, hitch history, alerts, ML feedback labels,
  hashed device key registry, and OTA firmware release registry
- Signed HttpOnly session authentication with server-side revocation, CSRF defense,
  and trusted-proxy-aware login rate limiting
- ML dataset export (CSV formula-safe UTF-8 BOM for Excel & JSONL for ML pipelines)
- Async Telegram Bot dispatcher notifications + mechanic inline callback polling
- Real-time SSE web dispatcher console (`web/`) with strict CSP security headers

Run locally:
    python -m tools.cab_ingest.server --seed-demo
"""

from __future__ import annotations

import argparse
import base64
from collections import Counter, deque
import csv
import hmac
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import queue
import re
import signal
import socket
import sys
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Optional, Set, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from .auth import SessionManager, is_damaged_password_hash, is_newer_version, verify_password
from .config import ConfigError, ServerConfig, load_config
from .demo_feed import add_heating, build_scenario_batch
from .storage import ARCHIVE_ESCAPES, FleetStorage
from .telegram_bot import TelegramNotifier
from .validator import ValidationError, clean_ingest_body, validate_ingest_batch


WEB_DIR = Path(__file__).resolve().parent / "web"
CLEANING_INTERVAL_SEC = 24 * 3600
INGEST_PATHS = ("/api/ingest", "/api/v1/ingest")
# cab_screen_v2 keeps the reply in 1024 bytes together with the closing zero and cuts off the rest
MAX_CAB_REPLY_BYTES = 1022
# A live stream holds a worker for as long as the page is open, so there are far fewer of them than workers
MAX_WORKERS = 64
MAX_STREAM_CLIENTS = 16
# Workers that only cab uploads may take, so that a busy console never delays an alarm
INGEST_RESERVED_WORKERS = 8
# A cab batch has 6 levels. Python's own limit is about 1000 or 10000, depending on its version, and a body
# that json.loads has only just managed to read can be too deep for json.dumps in the archive
MAX_JSON_DEPTH = 32
VALID_FAULT_MODES = frozenset({"normal", "http_500", "silent", "drop_ack"})
CSV_FORMULA_RE = re.compile(r"^[\s]*[=+\-@\t\r]")
# A spreadsheet that splits at ";" ignores the quotes written for ",", so a cell or a row can start inside a text
CSV_INNER_FORMULA_RE = re.compile(r'[;\t\r\n][\s"]*(?=[=+\-@])')

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}

CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; "
    "connect-src 'self'; "
    "font-src 'self'; "
    "object-src 'none'; "
    "form-action 'self'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'"
)

CSV_COLUMNS = [
    "alert_id",
    "dev_id",
    "rec_id",
    "ts_utc",
    "fleet_name",
    "tractor",
    "trailer",
    "unbound",
    "alert_type",
    "alarm_id",
    "firmware_severity",
    "wheel_code",
    "firmware_reason",
    "max_temp_c",
    "max_delta_c",
    "kmh",
    "vbus",
    "lat",
    "lon",
    "mechanic_label",
    "mechanic_note",
    "labeled_by",
    "labeled_utc",
    "wheels_json",
]


def _json_bytes(body: Any) -> bytes:
    return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _csv_safe(val: Any) -> Any:
    """Neutralizes Excel/Calc DDE formula injection on exported string cells."""
    if val is None:
        return ""
    if isinstance(val, (int, float)):
        return val
    text = str(val).replace("\x00", "")  # Spreadsheets skip NUL, so a formula sign could hide behind it
    safe = CSV_INNER_FORMULA_RE.sub(r"\g<0>'", text)
    if text and CSV_FORMULA_RE.match(text):
        return "'" + safe
    return safe


def _check_json_depth(value: Any) -> None:
    """Raises ValueError for too deep nesting. Goes level by level, so it cannot run out of stack itself."""
    level = [value]
    for _ in range(MAX_JSON_DEPTH):
        level = [v for x in level if isinstance(x, (dict, list)) for v in (x.values() if isinstance(x, dict) else x)]
    if level:
        raise ValueError(f"nested deeper than {MAX_JSON_DEPTH} levels")


def _netloc(url: str) -> Optional[str]:
    """Host and port of an address, or None for one that cannot be read, such as "http://["."""
    try:
        return urlparse(url).netloc.lower()
    except ValueError:
        return None


class EventBroker:
    """Thread-safe Server-Sent Events pub/sub fan-out with bounded clients and clean shutdown."""

    def __init__(self, max_clients: int = MAX_STREAM_CLIENTS) -> None:
        self._max_clients = max_clients
        self._lock = threading.Lock()
        self._clients: List[queue.Queue[Optional[str]]] = []
        self._closed = False

    def subscribe(self) -> Optional[queue.Queue[Optional[str]]]:
        q: queue.Queue[Optional[str]] = queue.Queue(maxsize=32)
        with self._lock:
            if self._closed or len(self._clients) >= self._max_clients:
                return None
            self._clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[Optional[str]]) -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)

    def publish(self, event_name: str, payload: Dict[str, Any]) -> None:
        frame = (
            f"event: {event_name}\n"
            f"data: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n"
        )
        with self._lock:
            if self._closed:
                return
            for q in list(self._clients):
                try:
                    q.put_nowait(frame)
                except queue.Full:
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        q.put_nowait(frame)
                    except queue.Full:
                        pass

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for q in list(self._clients):
                try:
                    q.put_nowait(None)
                except queue.Full:
                    try:
                        q.get_nowait()
                        q.put_nowait(None)
                    except (queue.Empty, queue.Full):
                        pass


class LoginRateLimiter:
    """Bounded sliding-window per-IP rate limiter for failed dispatcher login attempts."""

    def __init__(
        self, max_failures: int = 10, window_sec: float = 60.0, max_tracked_ips: int = 2048
    ) -> None:
        self.max_failures = max_failures
        self.window_sec = window_sec
        self.max_tracked_ips = max_tracked_ips
        self._lock = threading.Lock()
        self._attempts: Dict[str, Deque[float]] = {}

    def _prune_ip(self, ip: str, now: float) -> Optional[Deque[float]]:
        dq = self._attempts.get(ip)
        if dq is None:
            return None
        cutoff = now - self.window_sec
        while dq and dq[0] < cutoff:
            dq.popleft()
        if not dq:
            self._attempts.pop(ip, None)
            return None
        return dq

    def is_limited(self, ip: str) -> bool:
        now = time.monotonic()
        with self._lock:
            dq = self._prune_ip(ip, now)
            return bool(dq and len(dq) >= self.max_failures)

    def record_failure(self, ip: str) -> None:
        now = time.monotonic()
        with self._lock:
            dq = self._prune_ip(ip, now)
            if dq is None:
                if len(self._attempts) >= self.max_tracked_ips:
                    # Prune expired entries first, then evict oldest tracked IP
                    for k in list(self._attempts.keys()):
                        self._prune_ip(k, now)
                    if len(self._attempts) >= self.max_tracked_ips:
                        oldest = next(iter(self._attempts))
                        self._attempts.pop(oldest, None)
                dq = deque()
                self._attempts[ip] = dq
            dq.append(now)

    def clear(self, ip: str) -> None:
        with self._lock:
            self._attempts.pop(ip, None)


class IngestApp:
    """Shared application state wired into ThreadingHTTPServer."""

    def __init__(self, config: ServerConfig, silent_sleep_sec: float = 8.0) -> None:
        self.config = config
        self.silent_sleep_sec = silent_sleep_sec
        self.storage = FleetStorage(
            db_path=config.db_path,
            jsonl_path=config.jsonl_path,
            offline_after_sec=config.offline_after_sec,
            rejected_device_keys=config.rejected_device_keys,
        )
        self.device_notes = self.storage.sync_configured_devices(config.devices)
        if config.auth_enabled and config.allow_demo_keys:
            self.device_notes.append("public demo keys are accepted; set TECHBIT_ALLOW_DEMO_KEYS=0 on a real server")
        self.sessions = SessionManager(
            config.session_secret, config.session_ttl_sec, password_setting=config.dispatcher_password
        )
        self.login_limiter = LoginRateLimiter()
        self.broker = EventBroker()
        self._fault_lock = threading.Lock()
        self._fault_mode = config.fault_mode if config.fault_mode in VALID_FAULT_MODES else "normal"
        self.telegram = TelegramNotifier(
            bot_token=config.telegram_bot_token,
            chat_id=config.telegram_chat_id,
            public_base_url=config.public_base_url,
            on_label_callback=self._on_telegram_label,
        )
        self._stop_cleaning = threading.Event()
        self._cleaner: Optional[threading.Thread] = None

    def erase_locations(self, dev_id: str) -> Optional[int]:
        erased = self.storage.erase_locations(dev_id)
        if erased is not None:
            self.broker.publish("devices_updated", {"dev_id": dev_id})
        return erased

    def erase_old_locations(self) -> int:
        if not self.config.location_days:
            return 0
        before = datetime.now(timezone.utc) - timedelta(days=self.config.location_days)
        return self.storage.erase_locations_before(before.strftime("%Y-%m-%dT%H:%M:%SZ"))

    def start_cleaning(self) -> None:
        """Erases old places now and then once a day."""

        def loop() -> None:
            while True:
                try:
                    self.erase_old_locations()
                except Exception as exc:  # The next day it tries again, but the operator must know
                    print(f"Old locations were NOT erased: {exc!r}", file=sys.stderr)
                if self._stop_cleaning.wait(CLEANING_INTERVAL_SEC):
                    return

        if self.config.location_days and self._cleaner is None:
            self._cleaner = threading.Thread(target=loop, name="location-cleaner", daemon=True)
            self._cleaner.start()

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

    def _ota_hint_for_fw(self, current_fw: str, base_url: str = "") -> Optional[Dict[str, Any]]:
        active = self.storage.get_active_ota_release()
        if active is None:
            return None
        if not is_newer_version(current_fw, active["version"]):
            return None
        dl_path = f"/api/ota/download/{active['version']}"
        origin = (self.config.public_base_url or base_url).rstrip("/")
        url = f"{origin}{dl_path}" if origin else dl_path
        return {
            "ver": active["version"],
            "url": url,
            "sha256": active["sha256"],
            "size": active["size_bytes"],
            "sig": active["sig"],  # Empty for an unsigned release: the cab then refuses to install it
        }

    def process_ingest(
        self,
        raw_payload: Dict[str, Any],
        device_key: str,
        *,
        base_url: str = "",
    ) -> Tuple[int, Dict[str, Any]]:
        """Executes the full Spec 9.3 ingest pipeline (validate -> auth -> store -> notify)."""
        try:
            batch = validate_ingest_batch(raw_payload)
        except ValidationError as exc:
            return HTTPStatus.BAD_REQUEST, {"error": "validation_error", "detail": str(exc)}

        dev_rec = self.storage.verify_device_key(batch.dev_id, device_key)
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

        fw_hint = self._ota_hint_for_fw(batch.fw, base_url=base_url)
        reply = {
            "ack": [] if self.fault_mode == "drop_ack" else acked_ids,
            "cfg": self.config.cfg_version,
            "fw": fw_hint,
        }
        size = len(_json_bytes(reply))
        if fw_hint is not None and size > MAX_CAB_REPLY_BYTES:
            # The ack matters more: without it the cab sends the same records again
            reply["fw"] = None
            print(
                f"[cab_ingest] {batch.dev_id}: update {fw_hint['ver']} not offered, "
                f"the reply would take {size} bytes of {MAX_CAB_REPLY_BYTES}",
                file=sys.stderr,
            )
        return HTTPStatus.OK, reply

    def run_demo_scenario(self, scenario: str) -> Dict[str, Any]:
        if not self.config.allow_demo_keys:
            raise PermissionError("Demo scenarios are disabled in production mode")
        batches = build_scenario_batch(scenario)
        known = {v["dev_id"]: v for v in self.storage.get_fleet_overview()["vehicles"]}
        for dev_id, dev_key, payload in batches:
            # The key first: a real board may have the ID of a demo truck, and its data must stay
            if dev_id in known and self.storage.verify_device_key(dev_id, dev_key) and add_heating(payload, known[dev_id]):
                self.storage.hide_from_chart(dev_id, since_utc=payload["recs"][0]["t"])
        total_acked = 0
        for _dev_id, dev_key, payload in batches:
            code, resp = self.process_ingest(payload, dev_key)
            if code == HTTPStatus.UNAUTHORIZED:
                continue  # This demo truck was deleted, disabled or given a new key in the console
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
        self._stop_cleaning.set()
        self.broker.close()
        self.telegram.stop()
        if self._cleaner is not None:
            self._cleaner.join(timeout=5.0)
        self.storage.close()


class CabIngestHttpServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    # The default queue of 5 resets connections as soon as two or three pages are opened at the same moment
    request_queue_size = 128

    def __init__(
        self,
        server_address: Tuple[str, int],
        app: IngestApp,
        max_workers: int = MAX_WORKERS,
        ingest_reserved: int = INGEST_RESERVED_WORKERS,
    ) -> None:
        self.app = app
        self._worker_sem = threading.Semaphore(max_workers)
        self.console_sem = threading.Semaphore(max_workers - ingest_reserved)
        # Connections whose worker waits for the client: silent, slow, or idle after an answer
        self.waiting: Set[_DeadlineReader] = set()
        self.waiting_lock = threading.Lock()
        super().__init__(server_address, CabIngestRequestHandler)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._worker_sem.acquire(blocking=False) and not self._replace_waiting():
            self.shutdown_request(request)
            return
        t = threading.Thread(
            target=self._bounded_worker,
            args=(request, client_address),
            daemon=True,
        )
        t.start()

    def _replace_waiting(self) -> bool:
        """Closes the connection that has waited for its client the longest and takes over its worker."""
        for attempt in range(10):  # For a moment all of them may be busy with complete requests
            with self.waiting_lock:
                # First from the address that has the most of them, so that a flood pushes out mostly itself
                count = Counter(r.ip for r in self.waiting)
                longest = min(
                    (r for r in self.waiting if r.replaceable), key=lambda r: (-count[r.ip], r.since), default=None
                )
                # One that has waited for a few milliseconds is in use, and some worker is probably about to finish
                if longest is not None and (attempt or time.monotonic() - longest.since > 0.005):
                    self.waiting.discard(longest)
                    longest.interrupt()
            if self._worker_sem.acquire(timeout=0.1 if attempt else 0.02):
                return True
        return False

    def _bounded_worker(self, request: Any, client_address: Any) -> None:
        try:
            self.process_request_thread(request, client_address)
        finally:
            self._worker_sem.release()

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exc_info()[1], ConnectionError):  # A client that has gone is not our error
            super().handle_error(request, client_address)


class _DeadlineReader(io.RawIOBase):
    """Socket reader that also limits the time for one whole request, not only for one read."""

    def __init__(self, sock: socket.socket, idle_sec: float, server: CabIngestHttpServer, ip: str) -> None:
        super().__init__()
        self._sock = sock
        self._idle_sec = idle_sec
        self._server = server
        self.ip = ip
        self.deadline = 0.0
        self.since = 0.0  # The start of the wait that is going on now
        self.replaceable = True
        self.interrupted = False

    def readable(self) -> bool:
        return True

    def readinto(self, buf: Any) -> int:
        now = time.monotonic()
        if self.interrupted:
            raise socket.timeout("a newer connection needed the worker")
        if now >= self.deadline:
            raise socket.timeout("request was not received in time")
        self._sock.settimeout(min(self._idle_sec, self.deadline - now))
        self.since = now
        with self._server.waiting_lock:
            self._server.waiting.add(self)
        try:
            got = self._sock.recv_into(buf)
        finally:
            with self._server.waiting_lock:
                self._server.waiting.discard(self)
            self._sock.settimeout(self._idle_sec)  # Writing the response has its own limit
        if self.interrupted and not got:  # An ordinary end of the stream would let half a request run
            raise socket.timeout("a newer connection needed the worker")
        return got

    def interrupt(self) -> None:
        self.interrupted = True  # For good: the next request on this connection would get a new deadline
        try:
            self._sock.shutdown(socket.SHUT_RD)  # Wakes up recv_into; a request that is already complete still gets its answer
        except OSError:
            pass  # The client has already gone


class CabIngestRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    socket_timeout_sec = 15.0
    # Headers and body together: enough for a 4 MiB OTA image at about 0.6 Mbit/s
    request_deadline_sec = 60.0
    # The slowest that an answer may be read, in bytes per second: 4 MiB then take the 5 minutes of the Caddyfile
    min_read_rate = 14_000

    def setup(self) -> None:
        self.request.settimeout(self.socket_timeout_sec)
        super().setup()
        self.rfile.close()
        self._reader = _DeadlineReader(
            self.connection, self.socket_timeout_sec, self.server, self.client_address[0]  # type: ignore[arg-type]
        )
        self.rfile = io.BufferedReader(self._reader)

    def handle_one_request(self) -> None:
        self._reader.deadline = time.monotonic() + self.request_deadline_sec
        self._reader.replaceable = True
        self._in_console_sem = False
        self._body_unread = False
        self.headers = self.MessageClass()  # Else a request that cannot be read is logged as the previous visitor's
        try:
            super().handle_one_request()
        finally:
            if self._in_console_sem:
                self.server.console_sem.release()  # type: ignore[attr-defined]
        if self._body_unread:
            self._skip_body()

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        # The server reads neither chunked bodies nor the body of a GET or HEAD. On a connection that
        # stays open they would be taken for the next request, which can be another visitor's.
        has_body = self.headers.get_all("Content-Length", []) not in ([], ["0"])
        if "Transfer-Encoding" in self.headers or (has_body and self.command in ("GET", "HEAD")):
            self.close_connection = True
        self._body_unread = has_body
        if "\0" in self.path or _netloc(self.path) is None:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_path"})
            return False
        if self.command == "POST" and self.path.split("?", 1)[0] in INGEST_PATHS:
            return True
        self._in_console_sem = self.server.console_sem.acquire(blocking=False)  # type: ignore[attr-defined]
        if not self._in_console_sem:
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "server_busy"})
        # A console request that has begun, such as an OTA upload, is not cut off: it cannot take the reserved workers
        self._reader.replaceable = not self._in_console_sem
        return self._in_console_sem

    # Control characters from a request could clear the terminal or fake a log line; a lone 0x9b works like ESC [.
    # The backslash is escaped too, or a typed "\x1b" would look like a real one.
    _log_escapes = {c: f"\\x{c:02x}" for c in (*range(0x20), *range(0x7F, 0xA0))}
    _log_escapes[ord("\\")] = "\\\\"

    def log_message(self, fmt: str, *args: Any) -> None:
        line = f"[cab_ingest] {self._client_ip()} - {fmt % args}"
        sys.stderr.write(line.translate(self._log_escapes) + "\n")

    @property
    def app(self) -> IngestApp:
        return self.server.app  # type: ignore[attr-defined]

    def _client_ip(self) -> str:
        if self.app.config.trust_proxy:
            xff = self.headers.get("X-Forwarded-For", "").strip()
            if xff:
                parts = [p.strip() for p in xff.split(",") if p.strip()]
                if parts:
                    return parts[-1]
        return self.client_address[0] if self.client_address else "unknown"

    def _is_https(self) -> bool:
        if self.app.config.cookie_secure:
            return True
        if self.app.config.trust_proxy:
            proto = self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
            if proto == "https":
                return True
        return False

    def _request_origin(self) -> str:
        if self.app.config.public_base_url:
            return self.app.config.public_base_url
        host = self.headers.get("Host", "").strip()
        if not host:
            return ""
        scheme = "https" if self._is_https() else "http"
        return f"{scheme}://{host}"

    def end_headers(self) -> None:
        if self._reader.interrupted and not self.close_connection:
            self.send_header("Connection", "close")  # Nothing more is read from it, so a proxy must not use it again
        super().end_headers()

    def _send_security_headers(self, *, is_api: bool) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Security-Policy", CSP_HEADER)
        if is_api:
            self.send_header("Cache-Control", "no-store")

    def _send_json(
        self,
        status: int,
        body: Any,
        *,
        extra_headers: Optional[List[Tuple[str, str]]] = None,
    ) -> None:
        raw = _json_bytes(body)
        self.send_response(status)
        self._send_security_headers(is_api=True)
        if status >= 400:
            self.close_connection = True
        if self.close_connection:
            self.send_header("Connection", "close")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self._write_body(raw)

    def _send_bytes(
        self,
        status: int,
        data: bytes,
        content_type: str,
        *,
        is_api: bool = True,
        extra_headers: Optional[List[Tuple[str, str]]] = None,
    ) -> None:
        self.send_response(status)
        self._send_security_headers(is_api=is_api)
        if self.close_connection:
            self.send_header("Connection", "close")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self._write_body(data)

    def _write_body(self, data: bytes) -> None:
        # The limit is for the whole write, however steadily the client reads, so a large answer gets more time
        self.connection.settimeout(self.socket_timeout_sec + len(data) / self.min_read_rate)
        try:
            self.wfile.write(data)
        finally:
            self.connection.settimeout(self.socket_timeout_sec)

    def _header_text(self, name: str) -> str:
        """A header that may hold Ukrainian text: http.client takes every byte of it for a latin-1 character."""
        text = self.headers.get(name, "")
        try:
            text = text.encode("latin-1").decode("utf-8")
        except UnicodeDecodeError:
            pass  # The client did send latin-1
        return text.strip()

    def _skip_body(self) -> None:
        """Takes in the body of a request that was answered without it.

        Closing the connection over unread data resets it, and a client that is still sending sees that and not the answer.
        """
        self._reader.replaceable = True
        try:
            left = int(self.headers.get("Content-Length", "0"))
            while left > 0 and (chunk := self.rfile.read(min(left, 65536))):
                left -= len(chunk)
        except (ValueError, OSError):  # A length that is not a number, or the client is too slow or has gone
            self.close_connection = True

    def _read_exact(self, length: int) -> Optional[bytes]:
        self._body_unread = False
        chunks: List[bytes] = []
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(remaining)
            if not chunk:
                return None
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _drain_optional_body(self) -> None:
        """Prevents HTTP/1.1 keep-alive desync on body-less POST/DELETE handlers."""
        cl_raw = self.headers.get("Content-Length")
        if not cl_raw:
            return
        try:
            length = int(cl_raw)
        except ValueError:
            self.close_connection = True
            return
        if length <= 0:
            return
        if length > self.app.config.max_body_bytes:
            self.close_connection = True
            return
        if self._read_exact(length) is None:
            self.close_connection = True

    def _read_raw_body(
        self, max_bytes: int
    ) -> Tuple[Optional[bytes], Optional[Tuple[int, Dict[str, Any]]]]:
        cl_raw = self.headers.get("Content-Length")
        if cl_raw is None:
            return None, (HTTPStatus.LENGTH_REQUIRED, {"error": "missing_content_length"})
        try:
            length = int(cl_raw)
        except ValueError:
            return None, (HTTPStatus.BAD_REQUEST, {"error": "invalid_content_length"})
        if length <= 0:
            return None, (HTTPStatus.BAD_REQUEST, {"error": "empty_body"})
        if length > max_bytes:
            return None, (HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "payload_too_large"})
        raw = self._read_exact(length)
        if raw is None or len(raw) != length:
            return None, (HTTPStatus.BAD_REQUEST, {"error": "truncated_body"})
        return raw, None

    def _read_json_body(
        self,
        max_bytes: Optional[int] = None,
        prepare: Optional[Callable[[bytes], bytes]] = None,
    ) -> Tuple[Optional[Any], Optional[Tuple[int, Dict[str, Any]]]]:
        limit = max_bytes if max_bytes is not None else self.app.config.max_body_bytes
        raw, err = self._read_raw_body(limit)
        if err is not None or raw is None:
            return None, err
        if prepare is not None:
            raw = prepare(raw)
        try:
            body = json.loads(raw.decode("utf-8"))
            _check_json_depth(body)
            if prepare is None:  # A cab's record is stored without an unreadable text, a person is told about it
                json.dumps(body, ensure_ascii=False).encode("utf-8")  # Raises for half of a surrogate pair
            return body, None
        except (ValueError, RecursionError) as exc:  # A plain ValueError: an integer with thousands of digits
            return None, (HTTPStatus.BAD_REQUEST, {"error": "invalid_json", "detail": str(exc)})

    def _extract_device_key(self) -> str:
        key = self.headers.get("X-Device-Key", "").strip()
        if key:
            return key
        auth = self.headers.get("Authorization", "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return ""

    def _current_user(self) -> Optional[str]:
        if not self.app.config.auth_enabled:
            return self.app.config.dispatcher_user
        token = self.app.sessions.extract_cookie(self.headers.get("Cookie", ""))
        return self.app.sessions.verify_token(token)

    def _check_csrf(self) -> bool:
        fetch_site = self.headers.get("Sec-Fetch-Site", "").strip().lower()
        if not self.app.config.auth_enabled:  # Scripts may do anything then, but not a foreign page in the same browser
            return fetch_site in ("", "same-origin", "none")
        if fetch_site:
            if fetch_site not in ("same-origin", "none"):
                return False
        else:
            host = self.headers.get("Host", "").strip().lower()
            origin = self.headers.get("Origin", "").strip()
            referer = self.headers.get("Referer", "").strip()
            if origin and host and _netloc(origin) != host:
                return False
            if referer and host and _netloc(referer) != host:
                return False

        # Reject browser "simple" form content-types without custom header
        ctype = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if ctype in ("application/x-www-form-urlencoded", "multipart/form-data", "text/plain"):
            if self.headers.get("X-Requested-With", "").strip().lower() != "fetch":
                return False
        return True

    def _require_dispatcher(self, *, mutating: bool = False) -> Optional[str]:
        user = self._current_user()
        if user is None:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "authentication_required"})
            return None
        if mutating and not self._check_csrf():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "csrf_rejected"})
            return None
        return user

    def _serve_static(self, rel_path: str) -> None:
        clean = "index.html" if rel_path in ("", "/") else rel_path.lstrip("/")
        target = (WEB_DIR / clean).resolve()
        try:
            target.relative_to(WEB_DIR.resolve())
        except ValueError:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
            return

        if not os.path.isfile(target):  # Path.is_file() raises for a name that is too long
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return

        data = target.read_bytes()
        ctype = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
        self._send_bytes(
            HTTPStatus.OK,
            data,
            ctype,
            is_api=False,
            extra_headers=[("Cache-Control", "no-cache")],
        )

    def _handle_sse(self) -> None:
        if self._require_dispatcher(mutating=False) is None:
            return

        q = self.app.broker.subscribe()
        if q is None:
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "too_many_sse_clients"})
            return

        try:  # From here on, or a client that has already gone would keep its place for ever
            self.close_connection = True
            self.send_response(HTTPStatus.OK)
            self._send_security_headers(is_api=True)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()

            self.wfile.write(b'event: connected\ndata: {"ok":true}\n\n')
            self.wfile.flush()
            while True:
                try:
                    frame = q.get(timeout=15.0)
                except queue.Empty:
                    frame = ": keepalive\n\n"
                if frame is None or not self._current_user():  # The person has logged out or the session has expired
                    break
                self.wfile.write(frame.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.app.broker.unsubscribe(q)

    def _handle_ml_export(self, qs: Dict[str, List[str]]) -> None:
        fmt = qs.get("format", ["csv"])[0].strip().lower()
        labeled_only = qs.get("labeled_only", ["1"])[0].strip().lower() not in ("0", "false", "no")
        try:
            limit = min(50000, max(1, int(qs.get("limit", ["10000"])[0])))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_limit"})
            return
        if fmt not in ("csv", "jsonl"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "unsupported_export_format"})
            return

        rows = self.app.storage.export_ml_rows(labeled_only=labeled_only, limit=limit)
        suffix = "labeled" if labeled_only else "all"

        if fmt == "jsonl":
            lines = [json.dumps(r, ensure_ascii=False, separators=(",", ":")).translate(ARCHIVE_ESCAPES) for r in rows]
            payload = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
            self._send_bytes(
                HTTPStatus.OK,
                payload,
                "application/x-ndjson; charset=utf-8",
                extra_headers=[
                    ("Content-Disposition", f'attachment; filename="techbit_ml_{suffix}.jsonl"')
                ],
            )
            return

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(CSV_COLUMNS)
        for r in rows:
            wheels_str = json.dumps(r["wheels"], ensure_ascii=False, separators=(",", ":"))
            writer.writerow(
                [
                    r["alert_id"],
                    _csv_safe(r["dev_id"]),
                    _csv_safe(r["rec_id"]),
                    _csv_safe(r["ts_utc"]),
                    _csv_safe(r["fleet_name"]),
                    _csv_safe(r["tractor"]),
                    _csv_safe(r["trailer"]),
                    1 if r["unbound"] else 0,
                    _csv_safe(r["alert_type"]),
                    r["alarm_id"],
                    r["firmware_severity"],
                    _csv_safe(r["wheel_code"]),
                    _csv_safe(r["firmware_reason"]),
                    "" if r["max_temp_c"] is None else r["max_temp_c"],
                    r["max_delta_c"],
                    "" if r["kmh"] is None else r["kmh"],
                    "" if r["vbus"] is None else r["vbus"],
                    "" if r["lat"] is None else r["lat"],
                    "" if r["lon"] is None else r["lon"],
                    _csv_safe(r["mechanic_label"]),
                    _csv_safe(r["mechanic_note"]),
                    _csv_safe(r["labeled_by"]),
                    _csv_safe(r["labeled_utc"]),
                    _csv_safe(wheels_str),
                ]
            )
        payload = ("\ufeff" + buf.getvalue()).encode("utf-8")
        self._send_bytes(
            HTTPStatus.OK,
            payload,
            "text/csv; charset=utf-8",
            extra_headers=[
                ("Content-Disposition", f'attachment; filename="techbit_ml_{suffix}.csv"')
            ],
        )

    def _handle_ota_download(self, version: str) -> None:
        dev_id = self.headers.get("X-Device-Id", "").strip()
        dev_key = self._extract_device_key()
        board_ok = bool(dev_id and dev_key and self.app.storage.verify_device_key(dev_id, dev_key))
        if not board_ok and self._current_user() is None:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "ota_auth_required"})
            return

        rel = self.app.storage.get_ota_release(version)
        if rel is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "ota_release_not_found"})
            return

        target = (self.app.config.ota_dir / rel["filename"]).resolve()
        try:
            target.relative_to(self.app.config.ota_dir.resolve())
        except ValueError:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
            return
        if not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "ota_binary_missing"})
            return

        data = target.read_bytes()
        self.app.storage.increment_ota_downloads(rel["version"])
        self._send_bytes(
            HTTPStatus.OK,
            data,
            "application/octet-stream",
            extra_headers=[
                ("Content-Disposition", f'attachment; filename="{rel["filename"]}"'),
                ("X-Firmware-Version", rel["version"]),
                ("X-Firmware-SHA256", rel["sha256"]),
            ],
        )

    def do_HEAD(self) -> None:
        if urlparse(self.path).path == "/api/health":
            self.send_response(HTTPStatus.OK)
            self._send_security_headers(is_api=True)
        else:
            self.send_response(HTTPStatus.NOT_FOUND)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            if self.app.config.auth_enabled and self._current_user() is None:
                self._send_json(HTTPStatus.OK, {"ok": True, "auth_enabled": True})
                return
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "devices_configured": len(self.app.storage.list_registered_devices()),
                    "demo_enabled": self.app.config.allow_demo_keys,
                    "auth_enabled": self.app.config.auth_enabled,
                    "fault_mode": self.app.fault_mode,
                    "telegram_live": self.app.telegram.is_live,
                },
            )
            return

        if path == "/api/auth/me":
            user = self._current_user()
            self._send_json(
                HTTPStatus.OK,
                {
                    "auth_enabled": self.app.config.auth_enabled,
                    "authenticated": user is not None,
                    "user": user,
                },
            )
            return

        if path.startswith("/api/ota/download/"):
            version = unquote(path[len("/api/ota/download/") :]).strip("/")
            self._handle_ota_download(version)
            return

        if path == "/api/stream":
            self._handle_sse()
            return

        if path == "/api/fleet":
            if self._require_dispatcher() is None:
                return
            overview = self.app.storage.get_fleet_overview()
            overview["fault_mode"] = self.app.fault_mode
            overview["demo_enabled"] = self.app.config.allow_demo_keys
            overview["auth_enabled"] = self.app.config.auth_enabled
            overview["admin_token_required"] = bool(self.app.config.admin_token)
            overview["telegram_live"] = self.app.telegram.is_live
            overview["telegram_recent"] = self.app.telegram.recent_messages()[:10]
            overview["active_ota"] = self.app.storage.get_active_ota_release()
            self._send_json(HTTPStatus.OK, overview)
            return

        if path.startswith("/api/vehicles/"):
            if self._require_dispatcher() is None:
                return
            dev_id = unquote(path[len("/api/vehicles/") :]).strip("/")
            try:
                hours = min(8760, max(0, int(qs.get("hours", ["0"])[0])))
                limit = min(500, max(1, int(qs.get("limit", ["120"])[0])))
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_query_params"})
                return
            detail = self.app.storage.get_vehicle_detail(dev_id, history_limit=limit, hours=hours)
            if detail is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "vehicle_not_found"})
            else:
                self._send_json(HTTPStatus.OK, detail)
            return

        if path == "/api/alerts":
            if self._require_dispatcher() is None:
                return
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

        if path == "/api/devices":
            if self._require_dispatcher() is None:
                return
            self._send_json(
                HTTPStatus.OK,
                {"devices": self.app.storage.list_registered_devices()},
            )
            return

        if path == "/api/ota/releases":
            if self._require_dispatcher() is None:
                return
            self._send_json(
                HTTPStatus.OK,
                {
                    "releases": self.app.storage.list_ota_releases(),
                    "active": self.app.storage.get_active_ota_release(),
                },
            )
            return

        if path == "/api/export/ml":
            if self._require_dispatcher() is None:
                return
            self._handle_ml_export(qs)
            return

        if path == "/api/admin/fault-mode":
            if self._require_dispatcher() is None:
                return
            self._send_json(HTTPStatus.OK, {"fault_mode": self.app.fault_mode})
            return

        if path.startswith("/api/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown_endpoint"})
            return

        self._serve_static(path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        # Spec Section 9.3 & 9.4 ingest endpoint (authenticated by X-Device-Key)
        if path in INGEST_PATHS:
            dev_key = self._extract_device_key()
            if not dev_key:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "invalid_device_key"})
                return

            mode = self.app.fault_mode
            if mode == "http_500":
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "injected_fault_500"})
                return
            if mode == "silent":
                time.sleep(self.app.silent_sleep_sec)
                self.close_connection = True
                return

            payload, err = self._read_json_body(prepare=clean_ingest_body)
            if err is not None:
                self._send_json(err[0], err[1])
                return

            status, resp = self.app.process_ingest(
                payload, dev_key, base_url=self._request_origin()
            )
            self._send_json(status, resp)
            return

        # Spec 9.4 fault injection toggle: allows X-Admin-Token OR dispatcher session (when token unset)
        if path == "/api/admin/fault-mode":
            if self.app.config.admin_token:
                provided = self._header_text("X-Admin-Token")
                if not hmac.compare_digest(
                    self.app.config.admin_token.encode("utf-8"), provided.encode("utf-8")
                ):
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "invalid_admin_token"})
                    return
            elif self._require_dispatcher(mutating=True) is None:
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

        # Dispatcher login / logout
        if path == "/api/auth/login":
            ip = self._client_ip()
            if self.app.login_limiter.is_limited(ip):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "too_many_attempts"})
                return
            payload, err = self._read_json_body()
            if err is not None:
                self._send_json(err[0], err[1])
                return
            if not isinstance(payload, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "body_must_be_object"})
                return

            username = str(payload.get("username", "")).strip()
            password = str(payload.get("password", ""))
            if not self.app.config.auth_enabled:
                self._send_json(HTTPStatus.OK, {"ok": True, "user": self.app.config.dispatcher_user})
                return

            user_ok = hmac.compare_digest(
                username.encode("utf-8"), self.app.config.dispatcher_user.encode("utf-8")
            )
            pass_ok = verify_password(password, self.app.config.dispatcher_password)
            if not (user_ok and pass_ok):
                self.app.login_limiter.record_failure(ip)
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "invalid_credentials"})
                return

            self.app.login_limiter.clear(ip)
            token = self.app.sessions.issue_token(username)
            cookie = self.app.sessions.format_set_cookie(token, secure=self._is_https())
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "user": username},
                extra_headers=[("Set-Cookie", cookie)],
            )
            return

        if path == "/api/auth/logout":
            if not self._check_csrf():
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "csrf_rejected"})
                return
            self._drain_optional_body()
            token = self.app.sessions.extract_cookie(self.headers.get("Cookie", ""))
            if token:
                self.app.sessions.revoke_token(token)
            cookie = self.app.sessions.format_clear_cookie(secure=self._is_https())
            self._send_json(
                HTTPStatus.OK,
                {"ok": True},
                extra_headers=[("Set-Cookie", cookie)],
            )
            return

        # All remaining POST endpoints require dispatcher session (when auth is enabled)
        actor_user = self._require_dispatcher(mutating=True)
        if actor_user is None:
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
            if self.app.config.auth_enabled:
                actor = f"web:{actor_user}"
            else:
                actor = str(payload.get("actor", f"web:{actor_user}")).strip() or f"web:{actor_user}"
            try:
                updated = self.app.storage.set_alert_label(alert_id, label, note=note, labeled_by=actor)
            except (ValueError, OverflowError) as exc:  # The second one: SQLite cannot hold such a number
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            if updated is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "alert_not_found"})
                return

            self.app.broker.publish("alert_labeled", {"alert": updated})
            self._send_json(HTTPStatus.OK, {"ok": True, "alert": updated})
            return

        # Fleet device registry: POST /api/devices & POST /api/devices/<dev_id>/rotate-key
        if path == "/api/devices":
            payload, err = self._read_json_body()
            if err is not None:
                self._send_json(err[0], err[1])
                return
            if not isinstance(payload, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "body_must_be_object"})
                return
            try:
                rec, raw_key = self.app.storage.create_device(
                    str(payload.get("dev_id", "")),
                    fleet_name=str(payload.get("fleet_name", "Default Fleet")),
                    label=str(payload.get("label", "")),
                    raw_key=str(payload.get("key", "")) or None,
                    driver_phone=str(payload.get("driver_phone") or ""),
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self.app.broker.publish("devices_updated", {"dev_id": rec["dev_id"]})
            self._send_json(HTTPStatus.CREATED, {"ok": True, "device": rec, "device_key": raw_key})
            return

        if path.startswith("/api/devices/") and path.endswith("/rotate-key"):
            parts = path.strip("/").split("/")
            if len(parts) != 4:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_device_path"})
                return
            self._drain_optional_body()
            dev_id = unquote(parts[2])
            rotated = self.app.storage.rotate_device_key(dev_id)
            if rotated is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "device_not_found"})
                return
            rec, new_key = rotated
            self.app.broker.publish("devices_updated", {"dev_id": dev_id})
            self._send_json(HTTPStatus.OK, {"ok": True, "device": rec, "device_key": new_key})
            return

        # The driver or the company asked to erase where the truck has been
        if path.startswith("/api/devices/") and path.endswith("/erase-locations"):
            parts = path.strip("/").split("/")
            if len(parts) != 4:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_device_path"})
                return
            self._drain_optional_body()
            dev_id = unquote(parts[2])
            erased = self.app.erase_locations(dev_id)
            if erased is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "device_not_found"})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "dev_id": dev_id, "erased": erased})
            return

        # OTA Firmware Release Upload & Activation
        if path == "/api/ota/releases":
            ctype = self.headers.get("Content-Type", "").lower()
            if ctype.startswith("application/octet-stream"):
                raw_bin, err = self._read_raw_body(self.app.config.max_ota_bytes)
                if err is not None or raw_bin is None:
                    self._send_json(err[0], err[1])  # type: ignore[index]
                    return
                version = self.headers.get("X-FW-Version", "").strip()
                notes = self._header_text("X-FW-Notes")
                sig = self.headers.get("X-FW-Sig", "").strip()
                activate = self.headers.get("X-FW-Active", "0").strip().lower() in ("1", "true", "yes")
            else:
                max_json = int(self.app.config.max_ota_bytes * 1.4) + 4096
                payload, err = self._read_json_body(max_bytes=max_json)
                if err is not None:
                    self._send_json(err[0], err[1])
                    return
                if not isinstance(payload, dict):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "body_must_be_object"})
                    return
                version = str(payload.get("version", "")).strip()
                notes = str(payload.get("notes", "")).strip()
                sig = str(payload.get("sig") or "").strip()
                activate = bool(payload.get("activate", False))
                b64_data = str(payload.get("data_b64", "")).strip()
                try:
                    raw_bin = base64.b64decode(b64_data, validate=True)
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_base64_firmware"})
                    return

            try:
                rel = self.app.storage.save_ota_release(
                    version=version,
                    data=raw_bin,
                    ota_dir=self.app.config.ota_dir,
                    notes=notes,
                    sig=sig,
                    activate=activate,
                    max_bytes=self.app.config.max_ota_bytes,
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self.app.broker.publish("ota_updated", {"version": rel["version"]})
            self._send_json(HTTPStatus.CREATED, {"ok": True, "release": rel})
            return

        if path.startswith("/api/ota/releases/") and path.endswith("/activate"):
            parts = path.strip("/").split("/")
            if len(parts) != 5:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_ota_path"})
                return
            self._drain_optional_body()
            ver = unquote(parts[3])
            try:
                active = self.app.storage.set_active_ota_release(ver)
            except KeyError:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "ota_release_not_found"})
                return
            self.app.broker.publish("ota_updated", {"version": ver})
            self._send_json(HTTPStatus.OK, {"ok": True, "active": active})
            return

        if path == "/api/ota/deactivate":
            self._drain_optional_body()
            self.app.storage.set_active_ota_release(None)
            self.app.broker.publish("ota_updated", {"version": None})
            self._send_json(HTTPStatus.OK, {"ok": True, "active": None})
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

    def do_PATCH(self) -> None:
        if self._require_dispatcher(mutating=True) is None:
            return
        path = urlparse(self.path).path
        if path.startswith("/api/devices/"):
            dev_id = unquote(path[len("/api/devices/") :]).strip("/")
            if not dev_id or "/" in dev_id:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_device_id"})
                return
            payload, err = self._read_json_body()
            if err is not None:
                self._send_json(err[0], err[1])
                return
            if not isinstance(payload, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "body_must_be_object"})
                return
            try:
                updated = self.app.storage.update_device(
                    dev_id,
                    fleet_name=str(payload["fleet_name"]) if "fleet_name" in payload else None,
                    label=str(payload["label"]) if "label" in payload else None,
                    enabled=bool(payload["enabled"]) if payload.get("enabled") is not None else None,
                    driver_phone=str(payload["driver_phone"] or "") if "driver_phone" in payload else None,
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            if updated is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "device_not_found"})
                return
            self.app.broker.publish("devices_updated", {"dev_id": dev_id})
            self._send_json(HTTPStatus.OK, {"ok": True, "device": updated})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown_endpoint"})

    def do_DELETE(self) -> None:
        if self._require_dispatcher(mutating=True) is None:
            return
        self._drain_optional_body()
        path = urlparse(self.path).path
        if path.startswith("/api/devices/"):
            dev_id = unquote(path[len("/api/devices/") :]).strip("/")
            if not dev_id or "/" in dev_id:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_device_id"})
                return
            if not self.app.storage.delete_device(dev_id):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "device_not_found"})
                return
            self.app.broker.publish("devices_updated", {"dev_id": dev_id})
            self._send_json(HTTPStatus.OK, {"ok": True, "dev_id": dev_id})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown_endpoint"})


def create_server(config: ServerConfig, silent_sleep_sec: float = 8.0) -> CabIngestHttpServer:
    app = IngestApp(config=config, silent_sleep_sec=silent_sleep_sec)
    if config.telegram_poll_callbacks:
        app.telegram.start_polling()
    app.start_cleaning()
    return CabIngestHttpServer((config.host, config.port), app)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="TechBIT cab_screen_v2 ingest receiver & dispatcher web console"
    )
    parser.add_argument("--host", default=None, help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Listen port (default: 8787)")
    parser.add_argument("--data-dir", type=Path, default=None, help="Directory for fleet.db and ingest.jsonl")
    parser.add_argument("--devices", type=Path, default=None, help="Path to devices.json key registry")
    parser.add_argument("--auth-user", default=None, help="Dispatcher login username (default: dispatcher)")
    parser.add_argument(
        "--auth-pass",
        default=None,
        help="Enable session login (prefer TECHBIT_DISPATCHER_PASS env var in production)",
    )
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

    try:
        cfg = load_config(
            host=args.host,
            port=args.port,
            data_dir=args.data_dir,
            devices_file=args.devices,
            allow_demo_keys=False if args.no_demo else None,
            fault_mode=args.fault_mode,
            dispatcher_user=args.auth_user,
            dispatcher_password=args.auth_pass,
        )
    except ConfigError as exc:
        print(f"TechBIT Dispatcher & Ingest Server did not start: {exc}.", file=sys.stderr)
        return 2
    srv = create_server(cfg)

    if args.seed_demo and cfg.allow_demo_keys:
        if srv.app.storage.get_fleet_overview()["counts"]["total"] == 0:
            srv.app.run_demo_scenario("seed_fleet")

    def _shutdown(_signum: int, _frame: Any) -> None:
        srv.app.broker.close()
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    tg_state = "LIVE" if srv.app.telegram.is_live else "DRY-RUN (set TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID)"
    auth_state = (
        f"ENABLED (user={cfg.dispatcher_user})"
        if cfg.auth_enabled
        else "OPEN (local mode; set TECHBIT_DISPATCHER_PASS to enable)"
    )
    if is_damaged_password_hash(cfg.dispatcher_password):
        auth_state += " | the PBKDF2 hash is damaged, nobody can log in: put it in single quotes in .env"
    print(f"TechBIT Dispatcher & Ingest Server running at http://{cfg.host}:{cfg.port}/")
    print(f"  Ingest API : POST http://{cfg.host}:{cfg.port}/api/ingest  (header: X-Device-Key)")
    print(f"  Auth       : {auth_state}")
    print(f"  Database   : {cfg.db_path}")
    print(f"  JSONL log  : {cfg.jsonl_path}")
    print(f"  Locations  : {f'erased after {cfg.location_days} days' if cfg.location_days else 'kept for ever'}")
    print(f"  Telegram   : {tg_state}")
    print(f"  Devices    : {len(srv.app.storage.list_registered_devices())} registered | fault_mode={srv.app.fault_mode}")
    for note in srv.app.device_notes:
        print(f"               {note}")

    try:
        srv.serve_forever()
    finally:
        srv.server_close()
        srv.app.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
