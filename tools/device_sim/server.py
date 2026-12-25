#!/usr/bin/env python3
"""The «Дорога» sandbox: runs device_sim, the real cab_ingest server and the page, all on this computer.

    python3 server.py            then open http://127.0.0.1:8790

With --backend the records go to the panel of backend/ instead of cab_ingest, the way a real cab sends them.
Docker starts it like that, see Dockerfile.
"""
from __future__ import annotations

import argparse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import queue
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

if sys.version_info < (3, 11):
    sys.exit("Потрібен Python 3.11 або новіший, як і для tools/cab_ingest. Він є в PlatformIO: запустіть run.sh")

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
WEB = HERE / "web"
SIM = HERE / "build" / "device_sim"
DEVICE_KEY = "sim-test-device-key-0001"  # the same test key core/main.cpp types into the cab; opens nothing real
START = ["warm 15", "drive on"]
OUR_AXLES = ("tr", "tl")
CAB = "CAB_C30001"
PAST = 2 * 3600  # with --backend a trip starts so long ago: there is time to drive at x10 without records from the future


def read_frames(stream):
    while True:
        head = stream.read(5)
        if len(head) < 5:
            return
        size, kind = struct.unpack("<Ic", head)
        yield kind.decode(), stream.read(size)


def compact(h: dict) -> dict:
    """One history point without the parts the page does not draw."""
    fw = []
    for m in OUR_AXLES:
        for ax in (h[m] or {}).get("axles", []):
            fw.append({"slot": ax["slot"], "y": ax["yMs"], "r": ax["rMs"], "why": ax["reason"], "open": bool(ax["flags"] & 0x30),
                       "w": [[w["t"], w["rms"], w["kurt"], w["hf"], w["z"]] for w in ax["w"]]})
    cab = h["cab"] or {}
    return {"t": h["t"], "pos": h["pos"], "kmh": h["kmh"], "hitched": h["hitched"], "disc": [w[0] for w in h["w"]], "seat": [w[1] for w in h["w"]],
            "fw": fw, "sev": [(h["tr"] or {}).get("sev", 0), (h["tl"] or {}).get("sev", 0), cab.get("sev", 0)]}


class Trip:
    """One running simulation and everything it has produced so far."""

    def __init__(self, ingest_port: int, epoch: float, publish, backend: Backend | None = None) -> None:
        self.publish = publish
        self.backend = backend
        self.history: list[dict] = []
        self.events: deque = deque(maxlen=4000)
        self.log: list[tuple[float, str]] = []  # what the user did and when, for a replay
        self.state = b"{}"
        self.road = b"{}"
        self.screen, self.screen_seq = b"", 0
        self.epoch = epoch
        self.lock = threading.Lock()
        self.proc = subprocess.Popen([str(SIM), "--build", str(HERE / "build"), "--port", str(ingest_port), "--epoch", str(int(epoch))],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        for kind, data in read_frames(self.proc.stdout):
            if kind == "J":
                self.state = data
                if self.backend:
                    self._keep_time(json.loads(data))
                self.publish("state", data)
            elif kind == "S":
                self.screen, self.screen_seq = data, self.screen_seq + 1
                self.publish("screen", str(self.screen_seq).encode())
            elif kind == "R":
                self.road = data
                self.publish("road", data)
            elif kind == "H":
                p = compact(json.loads(data))
                self.history.append(p)
                self.publish("hist", json.dumps(p).encode())
            elif kind == "L":
                e = json.loads(data)
                if e["kind"] == "cmd" and not e["text"].startswith("watch"):
                    self.log.append((e["t"], e["text"]))
                self.events.append(e)
                self.publish("log", data)

    def _keep_time(self, state: dict) -> None:
        """The panel refuses a time from the future, so a fast trip slows down when it reaches the present."""
        self.backend.now = self.epoch + state["t"]
        if state["speed"] > 1 and self.backend.now >= time.time():
            self.send("speed 1")

    def send(self, line: str) -> None:
        with self.lock:
            self.proc.stdin.write(line.encode() + b"\n")
            self.proc.stdin.flush()

    def close(self) -> None:
        self.proc.stdin.close()
        try:
            self.proc.wait(3)
        except subprocess.TimeoutExpired:
            self.proc.terminate()


class Sandbox:
    def __init__(self, ingest_port: int, data_dir: Path, backend: Backend | None = None) -> None:
        self.ingest_port = ingest_port
        self.backend = backend
        self.restarting = threading.Lock()
        self.clients: list[queue.Queue] = []
        self.clients_lock = threading.Lock()
        self.ingest = start_relay(ingest_port, backend) if backend else start_ingest(ingest_port, data_dir)
        self.trip = self._new_trip()
        self.replay_lock = threading.Lock()

    def _new_trip(self) -> Trip:
        if self.backend:
            self.backend.forget_trip()
        trip = Trip(self.ingest_port, time.time() - (PAST if self.backend else 0), self.publish, self.backend)
        for line in START:
            trip.send(line)
        trip.send("speed 10")
        return trip

    def restart(self) -> None:
        with self.restarting:
            if self.backend:
                self.backend.ask("GET", "/health")  # raises: the old trip goes on when there is nobody to erase it
            self.trip.close()
            self.trip = self._new_trip()
        self.publish("restart", b"{}")

    def publish(self, name: str, data: bytes) -> None:
        msg = b"event: " + name.encode() + b"\ndata: " + data + b"\n\n"
        with self.clients_lock:
            for q in self.clients:
                if name in ("state", "screen") and q.qsize() > 20:
                    continue  # a slow page skips frames instead of lagging behind
                q.put(msg)

    def dispatcher(self) -> dict:
        if self.backend:
            return {"sent": self.backend.sent, "refused": self.backend.refused}
        out = {}
        for k in ("fleet", "alerts"):
            with urlopen(f"http://127.0.0.1:{self.ingest_port}/api/{k}", timeout=3) as r:
                out[k] = json.load(r)
        return out

    def replay(self, req: dict):
        """Runs the same trip again with something changed. Yields progress, then the result."""
        trip = self.trip
        until = trip.history[-1]["t"] if trip.history else 0
        if until < 30:
            yield {"error": "Поїздка ще надто коротка"}
            return
        log = list(trip.log)
        setup = []
        if (pos := req.get("pos")) is not None:
            wheels = [int(w) for w in req["wheels"]]
            log = [(t, c) for t, c in log if not any(re.match(rf"wheel {w} pos ", c) for w in wheels)]
            setup += [(0.0, f"wheel {w} pos {float(pos):.3f}") for w in wheels]
        if (warn := req.get("warn")) is not None:
            setup += [(4.0, f'cli {m} cfg {{"axle_temp_delta_warn_c":{float(warn):.1f},"axle_temp_delta_crit_c":{max(35.0, float(warn) + 5):.1f}}}')
                      for m in ("tractor", "trailer1", "trailer2")]
        if (cf := req.get("cf")) is not None:
            setup.append((0.0, f"param cf_pf {float(cf):.0f}"))
        lines = sorted(setup + log, key=lambda x: x[0])
        with self.replay_lock, tempfile.TemporaryDirectory() as d:
            script = Path(d) / "trip.txt"
            script.write_text("".join(f"{t:.6f} {c}\n" for t, c in lines))
            proc = subprocess.Popen([str(SIM), "--build", str(HERE / "build"), "--script", str(script), "--until", f"{until:.0f}",
                                     "--epoch", str(int(trip.epoch))], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            hist, events = [], []
            try:
                for kind, data in read_frames(proc.stdout):
                    if kind == "H":
                        hist.append(compact(json.loads(data)))
                        if len(hist) % 10 == 0:
                            yield {"progress": min(1.0, hist[-1]["t"] / until)}
                    elif kind == "L":
                        e = json.loads(data)
                        if e["kind"] == "sev":
                            events.append(e)
            finally:
                proc.kill()
                proc.wait()
        yield {"hist": hist, "events": events}


class Backend:
    """The panel of backend/, asked with the key of the simulated cab."""

    def __init__(self, url: str, panel: str, key_file: Path) -> None:
        self.url, self.panel, self.key_file = url.rstrip("/"), panel.rstrip("/"), key_file
        self.sent, self.refused = 0, ""
        self.now = 0.0  # the time on the road; until the cab has found the time itself, the panel needs it

    def ask(self, method: str, path: str, body: bytes = b"", timeout: float = 2.5) -> tuple[int, bytes]:
        # The key is read every time: docker compose up may have given the cab a new one.
        headers = {"Content-Type": "application/json", "X-Device-Id": CAB, "X-Device-Key": self.key_file.read_text().strip(),
                   "X-Simulator-Time": str(int(self.now))}
        try:
            with urlopen(Request(self.url + path, body if method == "POST" else None, headers, method=method), timeout=timeout) as r:
                return r.status, r.read()
        except HTTPError as exc:
            return exc.code, exc.read()

    def ingest(self, body: bytes) -> tuple[int, bytes]:
        try:
            status, answer = self.ask("POST", "/api/ingest", body)
        except OSError:
            status, answer = 502, b"{}"
        if status == 200:
            self.sent += len(json.loads(answer)["ack"])
        self.refused = "" if status == 200 else str(status)
        return status, answer

    def forget_trip(self) -> None:
        """Trips start in the past, so two of them would lie on top of each other. Waits until the old one is erased."""
        while True:
            try:
                status, answer = self.ask("POST", "/api/simulator/reset", timeout=30)
                if status == 200:
                    self.sent = 0
                    return
                reason = f"{status} {answer.decode(errors='replace')}"
            except OSError as exc:
                reason = str(exc)
            print(f"Панель ще не стерла попередній рейс: {reason}", flush=True)
            time.sleep(3)


def start_relay(port: int, backend: Backend):
    """core/main.cpp sends only to this computer. The body goes on as the firmware made it, only the key changes."""

    class Relay(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args) -> None:
            pass

        def do_POST(self) -> None:
            status, answer = backend.ingest(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

    srv = ThreadingHTTPServer(("127.0.0.1", port), Relay)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def start_ingest(port: int, data_dir: Path):
    """tools/cab_ingest as it is, with its own empty database and no Telegram."""
    sys.path.insert(0, str(REPO))
    from tools.cab_ingest.config import DeviceRecord, ServerConfig
    from tools.cab_ingest.server import create_server

    data_dir.mkdir(parents=True, exist_ok=True)
    cfg = ServerConfig(host="127.0.0.1", port=port, data_dir=data_dir, allow_demo_keys=False,
                       devices={CAB: DeviceRecord(CAB, DEVICE_KEY, "Симулятор", "Віртуальна фура")})
    srv = create_server(cfg)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


LOCAL = re.compile(r"127\.0\.0\.1|(\w+\.)?localhost")  # sim.localhost in Docker: no other site can have such a name


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    box: Sandbox

    def log_message(self, *_args) -> None:
        pass

    def _send(self, body: bytes, kind: str = "application/json", code: int = 200, cache: str = "no-store") -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _local(self) -> bool:
        """Only this computer's own page may talk to the simulator."""
        host = re.sub(r":\d+$", "", self.headers.get("Host") or "")
        origin = self.headers.get("Origin")
        ok = LOCAL.fullmatch(host) and (origin is None or LOCAL.fullmatch(re.sub(r"^http://|:\d+$", "", origin)))
        if not ok:
            self.close_connection = True  # the body was not read: a proxy must not take it for the next request
            self._send(b"{}", code=403)
        return bool(ok)

    def do_GET(self) -> None:
        if not self._local():
            return
        path = self.path.split("?")[0]
        trip = self.box.trip
        if path == "/events":
            return self._events()
        if path == "/screen":
            return self._send(trip.screen, "application/octet-stream")
        if path == "/trip":
            body = {"road": json.loads(trip.road), "history": trip.history, "events": list(trip.events),
                    "panel": self.box.backend.panel if self.box.backend else f"http://127.0.0.1:{self.box.ingest_port}"}
            return self._send(json.dumps(body).encode())
        if path == "/dispatcher":
            try:
                return self._send(json.dumps(self.box.dispatcher()).encode())
            except OSError as exc:
                return self._send(json.dumps({"error": str(exc)}).encode(), code=502)
        file = (WEB / (path.lstrip("/") or "index.html")).resolve()
        if WEB in file.parents and file.is_file():
            kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            return self._send(file.read_bytes(), kind + ("; charset=utf-8" if kind.startswith("text/") or kind.endswith("javascript") else ""), cache="no-cache")
        self._send(b"{}", code=404)

    def _events(self) -> None:
        q: queue.Queue = queue.Queue()
        with self.box.clients_lock:
            self.box.clients.append(q)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(b"event: screen\ndata: 0\n\n")
            while True:
                try:
                    self.wfile.write(q.get(timeout=15))
                except queue.Empty:
                    self.wfile.write(b": still here\n\n")
        except OSError:
            pass
        finally:
            with self.box.clients_lock:
                self.box.clients.remove(q)
            self.close_connection = True

    def do_POST(self) -> None:
        if not self._local():
            return
        size = int(self.headers.get("Content-Length") or 0)
        if size > 65536:
            self.close_connection = True
            return self._send(b"{}", code=413)
        body = self.rfile.read(size)
        if self.path == "/cmd":
            for line in body.decode("utf-8", "replace").splitlines():
                if line.strip():
                    self.box.trip.send(line.strip())
            return self._send(b"{}")
        if self.path == "/restart":
            try:
                self.box.restart()
            except OSError:
                return self._send(b"{}", code=502)
            return self._send(b"{}")
        if self.path == "/replay":
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                for part in self.box.replay(json.loads(body or b"{}")):
                    self.wfile.write(json.dumps(part).encode() + b"\n")
                    self.wfile.flush()
            except OSError:
                pass
            return None
        self._send(b"{}", code=404)


def main() -> int:
    ap = argparse.ArgumentParser(description="Пісочниця WheelGuard «Дорога»")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--no-build", action="store_true", help="не перевіряти, чи змінилась прошивка")
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 лише в Docker, де порт відкрито тільки для Caddy")
    ap.add_argument("--backend", metavar="АДРЕСА", help="слати дані в панель із backend/ замість cab_ingest")
    ap.add_argument("--panel", metavar="АДРЕСА", default="http://panel.localhost", help="адреса панелі для посилання на сторінці")
    ap.add_argument("--key-file", type=Path, help="файл із ключем екрана, потрібен разом із --backend")
    args = ap.parse_args()
    if args.backend and not args.key_file:
        ap.error("--backend потребує --key-file")
    if not args.no_build and subprocess.run([sys.executable, str(HERE / "build.py")]).returncode:
        return 1
    with tempfile.TemporaryDirectory(prefix="device_sim_") as data:
        backend = Backend(args.backend, args.panel, args.key_file) if args.backend else None
        Handler.box = Sandbox(args.port + 1, Path(data), backend)
        srv = ThreadingHTTPServer((args.host, args.port), Handler)
        srv.daemon_threads = True
        if backend:
            print(f"Порт {args.port}, дані йдуть у панель {args.panel}", flush=True)
        else:
            print(f"Пісочниця:   http://127.0.0.1:{args.port}\nДиспетчерська: http://127.0.0.1:{args.port + 1}\nЗупинити: Ctrl+C", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            Handler.box.trip.close()
            Handler.box.ingest.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
