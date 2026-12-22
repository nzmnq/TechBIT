"""Localhost-only RFC 6455 WebSocket server for TechBIT drive_logger (Stage 3).

Streams every raw ESP32 serial line to connected local workbench clients over
ws://127.0.0.1:<port>/ws without ever blocking serial capture, and forwards
single-line CLI commands from workbench back to drive_logger -> ESP32.

Security:
  - Binds strictly to 127.0.0.1 (exclusive bind on Windows; no silent hijack).
  - Strictly validates HTTP Origin (rejects control chars, duplicate headers,
    empty Origin, userinfo/path/query, non-loopback hosts) and echoes only a
    canonically reconstructed Origin with Vary: Origin.
  - Enforces RFC 6455 client masking, RSV/control-frame rules, handshake &
    mid-frame deadlines, connection cap, and printable-ASCII command filtering.

Pure Python standard library (zero external dependencies).
"""

import base64
import binascii
import hashlib
import json
import queue
import socket
import struct
import sys
import threading
import time
from urllib.parse import urlparse


WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
DEFAULT_LIVE_PORT = 8765
MAX_CLIENTS = 16
MAX_CLIENT_QUEUE = 256
MAX_INCOMING_PAYLOAD = 4096
MAX_CMD_LEN = 255          # Fits firmware g_cmdBuf[256] (255 bytes + NUL)
MAX_HEADER_BYTES = 8192
HANDSHAKE_TIMEOUT_S = 5.0
MID_FRAME_TIMEOUT_S = 5.0
ALLOWED_ORIGIN_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def parse_allowed_origin(origin):
    """Validate an Origin header value and return a canonical loopback origin string, or None."""
    if not isinstance(origin, str) or not origin:
        return None
    # Reject whitespace, CR/LF, C0/C1 control chars, and non-ASCII before urlparse
    if any(ord(ch) <= 0x20 or ord(ch) >= 0x7F for ch in origin):
        return None
    try:
        parsed = urlparse(origin)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    if "@" in (parsed.netloc or "") or parsed.username is not None or parsed.password is not None:
        return None
    if parsed.path or parsed.params or parsed.query or parsed.fragment:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is not None and not (1 <= port <= 65535):
        return None
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_ORIGIN_HOSTS:
        return None
    host_fmt = "[::1]" if host == "::1" else host
    port_fmt = f":{port}" if port is not None else ""
    return f"{parsed.scheme}://{host_fmt}{port_fmt}"


def is_allowed_origin(origin):
    """Return True if Origin is absent (None) or a valid canonical loopback http/https origin."""
    if origin is None:
        return True
    return parse_allowed_origin(origin) is not None


def _is_valid_ws_key(ws_key):
    """RFC 6455 §4.2.1: 16-byte nonce encoded as standard ASCII base64."""
    if not isinstance(ws_key, str) or not (16 <= len(ws_key) <= 64):
        return False
    if any(ord(ch) <= 0x20 or ord(ch) >= 0x7F for ch in ws_key):
        return False
    try:
        raw = base64.b64decode(ws_key.encode("ascii"), validate=True)
    except (binascii.Error, ValueError):
        return False
    return len(raw) == 16


def sanitize_command(raw_text):
    """Extract a safe printable-ASCII single-line ESP32 CLI command from text or {"cmd": "..."}."""
    if not isinstance(raw_text, str):
        return None
    text = raw_text.strip()
    if not text:
        return None
    if text.startswith("{"):
        try:
            obj = json.loads(text)
            if isinstance(obj, dict) and isinstance(obj.get("cmd"), str):
                text = obj["cmd"].strip()
            else:
                return None
        except ValueError:
            return None
    if not text or len(text) > MAX_CMD_LEN:
        return None
    # Restrict strictly to printable ASCII (blocks CR/LF, ESC, C0/C1 ANSI CSI, Unicode line breaks)
    if any(ord(ch) < 0x20 or ord(ch) > 0x7E for ch in text):
        return None
    return text


def encode_ws_frame(payload_bytes, opcode=0x1):
    """Encode an unmasked server->client RFC 6455 frame."""
    length = len(payload_bytes)
    first = 0x80 | (opcode & 0x0F)
    if length < 126:
        header = struct.pack("!BB", first, length)
    elif length < 65536:
        header = struct.pack("!BBH", first, 126, length)
    else:
        header = struct.pack("!BBQ", first, 127, length)
    return header + payload_bytes


class _BufferedSocket:
    """Preserves leftover bytes read past HTTP \\r\\n\\r\\n for subsequent WebSocket frame reads."""

    def __init__(self, conn, initial=b""):
        self.conn = conn
        self._buf = bytearray(initial)

    def recv(self, n):
        if self._buf:
            out = bytes(self._buf[:n])
            del self._buf[:n]
            return out
        return self.conn.recv(n)


def _recv_exact(reader, n, stop_event=None, closed_event=None, allow_first_timeout=False, deadline=None):
    buf = bytearray()
    while len(buf) < n:
        if stop_event is not None and stop_event.is_set():
            return None
        if closed_event is not None and closed_event.is_set():
            return None
        if deadline is not None and time.monotonic() >= deadline:
            return None
        try:
            chunk = reader.recv(n - len(buf))
        except socket.timeout:
            if allow_first_timeout and not buf:
                raise
            if stop_event is not None and stop_event.is_set():
                return None
            if closed_event is not None and closed_event.is_set():
                return None
            if deadline is not None and time.monotonic() >= deadline:
                return None
            continue
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def read_ws_frame(reader, max_payload=MAX_INCOMING_PAYLOAD, stop_event=None, closed_event=None):
    """Read one RFC 6455 frame from a client socket/reader.

    Returns (fin, opcode, payload_bytes) or None on EOF / stop / mid-frame stall.
    Raises socket.timeout ONLY when idle before the first header byte.
    Raises ValueError on protocol violation (unmasked, RSV bits, bad control frame, oversized).
    """
    hdr = _recv_exact(
        reader, 2, stop_event=stop_event, closed_event=closed_event, allow_first_timeout=True
    )
    if hdr is None:
        return None
    mid_deadline = time.monotonic() + MID_FRAME_TIMEOUT_S
    b0, b1 = hdr[0], hdr[1]
    fin = bool(b0 & 0x80)
    rsv = b0 & 0x70
    opcode = b0 & 0x0F
    masked = bool(b1 & 0x80)
    length = b1 & 0x7F

    if rsv != 0:
        raise ValueError("rsv_bits_set")
    if not masked:
        raise ValueError("unmasked_client_frame")

    is_control = opcode >= 0x8
    if is_control and not fin:
        raise ValueError("fragmented_control_frame")
    if is_control and length > 125:
        raise ValueError("control_frame_too_large")

    if length == 126:
        ext = _recv_exact(reader, 2, stop_event=stop_event, closed_event=closed_event, deadline=mid_deadline)
        if ext is None:
            return None
        length = struct.unpack("!H", ext)[0]
    elif length == 127:
        ext = _recv_exact(reader, 8, stop_event=stop_event, closed_event=closed_event, deadline=mid_deadline)
        if ext is None:
            return None
        length = struct.unpack("!Q", ext)[0]

    if length > max_payload:
        raise ValueError("payload_too_large")

    mask_key = _recv_exact(reader, 4, stop_event=stop_event, closed_event=closed_event, deadline=mid_deadline)
    if mask_key is None:
        return None

    payload = (
        _recv_exact(reader, length, stop_event=stop_event, closed_event=closed_event, deadline=mid_deadline)
        if length > 0
        else b""
    )
    if payload is None:
        return None

    unmasked = bytes(payload[i] ^ mask_key[i & 3] for i in range(length))
    return fin, opcode, unmasked


def _read_http_request(conn, stop_event=None):
    """Read HTTP request head up to \\r\\n\\r\\n within HANDSHAKE_TIMEOUT_S.

    Returns (method, path, headers_lower, leftover_bytes, dup_origin) or None.
    """
    buf = bytearray()
    deadline = time.monotonic() + HANDSHAKE_TIMEOUT_S
    while b"\r\n\r\n" not in buf:
        rem = deadline - time.monotonic()
        if rem <= 0 or (stop_event is not None and stop_event.is_set()):
            return None
        conn.settimeout(min(1.0, rem))
        try:
            chunk = conn.recv(2048)
        except socket.timeout:
            continue
        if not chunk:
            return None
        buf.extend(chunk)
        if len(buf) > MAX_HEADER_BYTES:
            return None

    head_bytes, leftover = bytes(buf).split(b"\r\n\r\n", 1)
    head = head_bytes.decode("iso-8859-1", errors="replace")
    lines = head.split("\r\n")
    if not lines:
        return None
    parts = lines[0].split(" ")
    if len(parts) < 2:
        return None
    method = parts[0].upper()
    path = parts[1].split("?", 1)[0]
    headers = {}
    dup_origin = False
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            kl = k.strip().lower()
            if kl == "origin" and "origin" in headers:
                dup_origin = True
            headers[kl] = v.strip()
    return method, path, headers, leftover, dup_origin


class _WsClient:
    def __init__(self, conn):
        self.conn = conn
        self.send_q = queue.Queue(maxsize=MAX_CLIENT_QUEUE)
        self.closed = threading.Event()
        self.send_lock = threading.Lock()

    def enqueue(self, text):
        if self.closed.is_set():
            return
        try:
            self.send_q.put_nowait(text)
        except queue.Full:
            # Drop oldest queued line so slow browsers never stall ESP32 serial capture
            try:
                self.send_q.get_nowait()
            except queue.Empty:
                pass
            try:
                self.send_q.put_nowait(text)
            except queue.Full:
                pass

    def send_raw_frame(self, frame_bytes):
        with self.send_lock:
            self.conn.sendall(frame_bytes)

    def close(self):
        if self.closed.is_set():
            return
        self.closed.set()
        try:
            self.send_q.put_nowait(None)
        except queue.Full:
            pass
        try:
            self.conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.conn.close()
        except OSError:
            pass


class LiveStreamServer:
    """Loopback WebSocket broadcaster + command receiver for drive_logger."""

    def __init__(self, port=DEFAULT_LIVE_PORT, on_command=None, on_client_change=None, status_provider=None):
        self.requested_port = int(port)
        self.port = self.requested_port
        self.on_command = on_command
        self.on_client_change = on_client_change
        self.status_provider = status_provider

        self._sock = None
        self._stop = threading.Event()
        self._accept_thread = None
        self._lock = threading.Lock()
        self._clients = set()
        self._pending_conns = set()

    @property
    def url(self):
        return f"ws://127.0.0.1:{self.port}/ws"

    def client_count(self):
        with self._lock:
            return len(self._clients)

    def start(self):
        """Bind strictly on 127.0.0.1 (exclusive on Windows) and start accept loop."""
        if not (0 <= self.requested_port <= 65535):
            raise OSError(f"Invalid live port: {self.requested_port}")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == "win32":
            # Avoid SO_REUSEADDR on Windows (allows silent port hijacking); use exclusive bind.
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", self.requested_port))
            sock.listen(16)
        except Exception:
            sock.close()
            raise
        sock.settimeout(0.5)
        self._sock = sock
        self.port = sock.getsockname()[1]
        self._stop.clear()
        self._accept_thread = threading.Thread(target=self._accept_loop, name="drive_logger_ws", daemon=True)
        self._accept_thread.start()
        return self.port

    def stop(self):
        """Shut down listener and close all active and pending sockets cleanly."""
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        with self._lock:
            clients = list(self._clients)
            self._clients.clear()
            pending = list(self._pending_conns)
            self._pending_conns.clear()
        for c in clients:
            c.close()
        for p in pending:
            try:
                p.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                p.close()
            except OSError:
                pass
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=2.0)
            self._accept_thread = None

    def broadcast_line(self, line):
        """Non-blocking broadcast of one raw serial line to all connected WebSocket clients."""
        if not line:
            return
        with self._lock:
            clients = list(self._clients)
        for c in clients:
            c.enqueue(line)

    def _accept_loop(self):
        while not self._stop.is_set() and self._sock is not None:
            try:
                conn, _addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with self._lock:
                if self._stop.is_set() or (len(self._clients) + len(self._pending_conns)) >= MAX_CLIENTS * 2:
                    try:
                        conn.close()
                    except OSError:
                        pass
                    continue
                self._pending_conns.add(conn)
            t = threading.Thread(target=self._handle_conn, args=(conn,), daemon=True)
            t.start()

    def _notify_client_change(self):
        if self.on_client_change:
            try:
                self.on_client_change(self.client_count())
            except Exception:
                pass

    def _send_http(self, conn, status, body="", content_type="text/plain; charset=utf-8",
                   canonical_origin=None, extra_headers=""):
        body_bytes = body.encode("utf-8") if isinstance(body, str) else body
        cors = (
            f"Access-Control-Allow-Origin: {canonical_origin}\r\nVary: Origin\r\n"
            if canonical_origin
            else ""
        )
        resp = (
            f"HTTP/1.1 {status}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body_bytes)}\r\n"
            f"{cors}{extra_headers}"
            "Connection: close\r\n\r\n"
        ).encode("iso-8859-1") + body_bytes
        try:
            conn.sendall(resp)
        except OSError:
            pass

    def _release_pending(self, conn):
        with self._lock:
            self._pending_conns.discard(conn)

    def _handle_conn(self, conn):
        leftover = b""
        try:
            req = _read_http_request(conn, stop_event=self._stop)
            if req is None:
                self._release_pending(conn)
                conn.close()
                return
            method, path, headers, leftover, dup_origin = req

            if dup_origin:
                self._send_http(conn, "400 Bad Request", "Duplicate Origin header\n")
                self._release_pending(conn)
                conn.close()
                return

            canonical_origin = None
            if "origin" in headers:
                canonical_origin = parse_allowed_origin(headers["origin"])
                if canonical_origin is None:
                    self._send_http(conn, "403 Forbidden", "Forbidden origin\n")
                    self._release_pending(conn)
                    conn.close()
                    return

            if method == "GET" and path == "/health":
                payload = {
                    "ok": True,
                    "clients": self.client_count(),
                    "port": self.port,
                    "wsUrl": self.url,
                }
                if self.status_provider:
                    try:
                        extra = self.status_provider()
                        if isinstance(extra, dict):
                            payload.update(extra)
                    except Exception:
                        pass
                self._send_http(
                    conn,
                    "200 OK",
                    json.dumps(payload, ensure_ascii=False),
                    content_type="application/json; charset=utf-8",
                    canonical_origin=canonical_origin,
                )
                self._release_pending(conn)
                conn.close()
                return

            upgrade_tokens = [tok.strip().lower() for tok in headers.get("upgrade", "").split(",")]
            conn_tokens = [tok.strip().lower() for tok in headers.get("connection", "").split(",")]
            ws_version = headers.get("sec-websocket-version", "")
            ws_key = headers.get("sec-websocket-key", "")

            if method != "GET" or path not in ("/ws", "/") or "websocket" not in upgrade_tokens or "upgrade" not in conn_tokens:
                self._send_http(conn, "400 Bad Request", "Expected WebSocket upgrade on /ws\n")
                self._release_pending(conn)
                conn.close()
                return

            if ws_version != "13":
                self._send_http(
                    conn,
                    "426 Upgrade Required",
                    "WebSocket version 13 required\n",
                    extra_headers="Sec-WebSocket-Version: 13\r\n",
                )
                self._release_pending(conn)
                conn.close()
                return

            if not _is_valid_ws_key(ws_key):
                self._send_http(conn, "400 Bad Request", "Invalid Sec-WebSocket-Key\n")
                self._release_pending(conn)
                conn.close()
                return

            with self._lock:
                self._pending_conns.discard(conn)
                if self._stop.is_set() or len(self._clients) >= MAX_CLIENTS:
                    self._send_http(conn, "503 Service Unavailable", "Too many WebSocket clients\n")
                    conn.close()
                    return
                accept = base64.b64encode(hashlib.sha1((ws_key + WS_GUID).encode("ascii")).digest()).decode("ascii")
                handshake = (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode("ascii")
                conn.sendall(handshake)
                conn.settimeout(1.0)
                client = _WsClient(conn)
                self._clients.add(client)
        except Exception:
            self._release_pending(conn)
            try:
                conn.close()
            except OSError:
                pass
            return

        self._notify_client_change()
        writer = threading.Thread(target=self._writer_loop, args=(client,), daemon=True)
        writer.start()
        reader = _BufferedSocket(conn, leftover)

        def _send_close(code):
            try:
                client.send_raw_frame(encode_ws_frame(struct.pack("!H", code), opcode=0x8))
            except OSError:
                pass

        try:
            frag_chunks = []
            frag_opcode = None
            while not self._stop.is_set() and not client.closed.is_set():
                try:
                    frame = read_ws_frame(reader, stop_event=self._stop, closed_event=client.closed)
                except socket.timeout:
                    continue
                except ValueError as err:
                    _send_close(1009 if str(err) == "payload_too_large" else 1002)
                    break
                if frame is None:
                    break
                fin, opcode, payload = frame

                if opcode == 0x8:  # Close
                    if len(payload) == 1:
                        _send_close(1002)
                    elif len(payload) >= 2:
                        code = struct.unpack("!H", payload[:2])[0]
                        _send_close(code if (1000 <= code <= 4999) else 1002)
                    else:
                        try:
                            client.send_raw_frame(encode_ws_frame(b"", opcode=0x8))
                        except OSError:
                            pass
                    break

                if opcode == 0x9:  # Ping -> Pong (control frames may arrive mid-fragment)
                    try:
                        client.send_raw_frame(encode_ws_frame(payload, opcode=0xA))
                    except OSError:
                        break
                    continue

                if opcode == 0xA:  # Pong
                    continue

                if opcode == 0x1:  # Text frame
                    if frag_opcode is not None:
                        _send_close(1002)
                        break
                    if fin:
                        if not self._dispatch_text(payload):
                            _send_close(1007)
                            break
                    else:
                        frag_opcode = 0x1
                        frag_chunks = [payload]
                elif opcode == 0x2:  # Binary frame (not used for CLI, accept/ignore cleanly if unfragmented)
                    if frag_opcode is not None:
                        _send_close(1002)
                        break
                    if not fin:
                        frag_opcode = 0x2
                        frag_chunks = [payload]
                elif opcode == 0x0:  # Continuation
                    if frag_opcode is None:
                        _send_close(1002)
                        break
                    frag_chunks.append(payload)
                    if sum(len(c) for c in frag_chunks) > MAX_INCOMING_PAYLOAD:
                        _send_close(1009)
                        break
                    if fin:
                        full_payload = b"".join(frag_chunks)
                        done_opcode = frag_opcode
                        frag_chunks = []
                        frag_opcode = None
                        if done_opcode == 0x1 and not self._dispatch_text(full_payload):
                            _send_close(1007)
                            break
                else:
                    # Reserved opcode (0x3..0x7, 0xB..0xF) -> protocol error 1002
                    _send_close(1002)
                    break
        except OSError:
            pass
        finally:
            with self._lock:
                self._clients.discard(client)
            client.close()
            writer.join(timeout=1.0)
            self._notify_client_change()

    def _writer_loop(self, client):
        while not self._stop.is_set() and not client.closed.is_set():
            try:
                item = client.send_q.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            try:
                frame = encode_ws_frame(item.encode("utf-8"), opcode=0x1)
                client.send_raw_frame(frame)
            except OSError:
                client.close()
                break

    def _dispatch_text(self, payload_bytes):
        """Decode strict UTF-8 and forward valid command. Returns False on invalid UTF-8."""
        try:
            text = payload_bytes.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            return False
        if self.on_command:
            cmd = sanitize_command(text)
            if cmd:
                try:
                    self.on_command(cmd)
                except Exception:
                    pass
        return True
