#!/usr/bin/env python3
"""TechBIT drive logger.

Records everything the cabin unit (ESP32-S3) prints on its native USB port while driving:

    <out>/<date>_<time>_boot<NNNN>/
        raw.jsonl      every line exactly as received, stamped with the laptop clock
        wheels.csv     one row per wheel per second
        session.json   summary: device, mapping, losses, alarms

One recording per boot of the cabin unit (i.e. per ignition cycle). The logger waits for the unit,
starts by itself, reconnects after a cable drop, keeps the laptop awake and plays a sound when the
recording breaks, recovers, or the unit raises a wheel alarm. Lines typed into this terminal are
forwarded to the unit (status, map, cfg ...).

Spec: .plans/drive-data-logging-spec.md
Only dependency: pyserial.
"""

import argparse
import csv
import glob
import json
import os
import select
import shutil
import subprocess
import sys
import time
from datetime import datetime

ESPRESSIF_VID = 0x303A
BAUD = 115200

STALE_AFTER_S = 3.0        # No line from the unit for this long = the recording is broken
FAIL_REPEAT_S = 30.0       # Repeat the failure sound while the problem lasts
BOOT_WAIT_S = 8.0          # Max time to wait for the boot id before opening an "unknown boot" session
FSYNC_EVERY_S = 5.0
TIME_RETRY_S = 3.0

FLAG_RIGHT_OK = 1 << 1
FLAG_RIGHT_OPEN = 1 << 5

SLOT_CODES = {1: "T1", 2: "T2", 3: "P1", 4: "P2", 5: "P3"}

# Lines of the ROM bootloader: they mean the unit has just (re)started
BOOT_MARKERS = ("ESP-ROM:", "rst:0x")

CSV_COLUMNS = [
    "t_laptop", "t_device_ms", "boot", "n", "node_id", "slot", "wheel", "side", "paired", "online",
    "seq", "flags", "node_uptime_s",
    "temp_c", "vib_rms", "vib_peak", "crest", "dom_freq_hz", "kurtosis", "hf_energy", "tonality",
    "band_low", "z_score", "baseline_ready", "moving", "sensor_silent",
    "yellow_ms", "red_ms", "yellow_latched", "red_latched", "reason",
    "can_rx", "can_lost", "node_resyncs", "severity", "alarm_wheel",
]

# (csv column, key suffix in the techbit_axle line)
CHANNEL_FIELDS = [
    ("temp_c", "t"), ("vib_rms", "v"), ("vib_peak", "pk"), ("crest", "cr"), ("dom_freq_hz", "f"),
    ("kurtosis", "k"), ("hf_energy", "hf"), ("tonality", "ton"), ("band_low", "low"),
    ("z_score", "z"), ("baseline_ready", "b"), ("moving", "mv"), ("sensor_silent", "sil"),
]


def iso_now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def is_single_sensor(axle):
    """A module with one piezo + one SHT40 reports it on the left channel; the right one is a copy."""
    if axle.get("side") in ("L", "R"):
        return True
    flags = int(axle.get("flags", 0))
    return bool(flags & FLAG_RIGHT_OPEN) and not (flags & FLAG_RIGHT_OK)


def wheel_rows(axle, t_laptop, severity, alarm_wheel):
    """CSV rows for one techbit_axle line: one row for a single-sensor module, two for a classic node."""
    slot = int(axle.get("slot", 0))
    code = SLOT_CODES.get(slot, "U")
    common = {
        "t_laptop": t_laptop,
        "t_device_ms": axle.get("tMs"),
        "boot": axle.get("boot"),
        "n": axle.get("n"),
        "node_id": axle.get("id"),
        "slot": slot,
        "side": axle.get("side"),
        "paired": axle.get("paired"),
        "online": axle.get("online"),
        "seq": axle.get("seq"),
        "flags": axle.get("flags"),
        "node_uptime_s": axle.get("up"),
        "yellow_ms": axle.get("yMs"),
        "red_ms": axle.get("rMs"),
        "yellow_latched": axle.get("yLatch"),
        "red_latched": axle.get("rLatch"),
        "reason": axle.get("reason"),
        "can_rx": axle.get("rx"),
        "can_lost": axle.get("lost"),
        "node_resyncs": axle.get("resync"),
        "severity": severity,
        "alarm_wheel": alarm_wheel,
    }
    if is_single_sensor(axle):
        side = axle.get("side")
        letter = side if side in ("L", "R") else "?"
        channels = [(letter, "L")]          # its own sensor is always on the left channel
    else:
        channels = [("L", "L"), ("R", "R")]

    rows = []
    for letter, src in channels:
        row = dict(common)
        row["wheel"] = "%s-%s" % (code, letter)
        for column, key in CHANNEL_FIELDS:
            row[column] = axle.get(key + src)
        rows.append(row)
    return rows


class Sounds:
    """Three distinct signals. Uses macOS system sounds; falls back to the terminal bell elsewhere."""

    FILES = {
        "fail": "/System/Library/Sounds/Basso.aiff",
        "recover": "/System/Library/Sounds/Glass.aiff",
        "alarm": "/System/Library/Sounds/Sosumi.aiff",
    }

    def __init__(self, enabled=True):
        self.enabled = enabled
        self.played = []            # History, used by tests
        self.afplay = shutil.which("afplay") if enabled else None

    def play(self, kind, times=1):
        self.played.append((kind, times))
        if not self.enabled:
            return
        path = self.FILES.get(kind)
        if self.afplay and path and os.path.exists(path):
            cmd = " ; ".join(["%s %s" % (self.afplay, path)] * times)
            subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            sys.stdout.write("\a" * times)
            sys.stdout.flush()


class Session:
    """Files of one boot of the cabin unit."""

    def __init__(self, out_dir, started_at, boot):
        self.boot = boot
        self.started_at = started_at
        boot_tag = ("boot%04d" % boot) if boot is not None else "bootUNK"
        name = "%s_%s" % (started_at.strftime("%Y-%m-%d_%H-%M-%S"), boot_tag)
        self.dir = os.path.join(out_dir, name)
        suffix = 1
        while os.path.exists(self.dir):      # Same boot seen again after a cable drop
            suffix += 1
            self.dir = os.path.join(out_dir, "%s_part%d" % (name, suffix))
        os.makedirs(self.dir)
        self.name = os.path.basename(self.dir)

        self.raw = open(os.path.join(self.dir, "raw.jsonl"), "a", encoding="utf-8")
        self.csv_file = open(os.path.join(self.dir, "wheels.csv"), "a", newline="", encoding="utf-8")
        self.csv = csv.DictWriter(self.csv_file, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        self.csv.writeheader()
        self.last_fsync = time.monotonic()

        self.lines = 0
        self.json_lines = 0
        self.usb_lost_lines = 0
        self.last_n = None
        self.first_t = None
        self.last_t = None
        self.device = {}
        self.nodes = {}          # node id -> stats
        self.alarms = []
        self.status_text = []
        self.time_set = None
        self.commands = []

    def write_raw(self, t_iso, line, kind="line"):
        self.raw.write(json.dumps({"t": t_iso, kind: line}, ensure_ascii=False) + "\n")
        self.raw.flush()
        if kind == "line":
            self.lines += 1
            if self.first_t is None:
                self.first_t = t_iso
            self.last_t = t_iso
        now = time.monotonic()
        if now - self.last_fsync >= FSYNC_EVERY_S:
            self.last_fsync = now
            try:
                os.fsync(self.raw.fileno())
                self.csv_file.flush()
                os.fsync(self.csv_file.fileno())
            except OSError:
                pass

    def note_counter(self, obj):
        self.json_lines += 1
        n = obj.get("n")
        if isinstance(n, int):
            if self.last_n is not None and n > self.last_n + 1:
                self.usb_lost_lines += n - self.last_n - 1
            self.last_n = n

    def note_master(self, obj):
        for key in ("deviceId", "fw", "vehicleClass", "tractorId"):
            if key in obj:
                self.device[key] = obj[key]

    def note_axle(self, axle, t_iso, severity, alarm_wheel):
        node_id = axle.get("id", "?")
        st = self.nodes.setdefault(node_id, {
            "slot": None, "side": None, "seconds": 0, "seconds_online": 0,
            "can_rx": 0, "can_lost": 0, "resyncs": 0, "single_sensor": None,
        })
        st["slot"] = axle.get("slot")
        st["side"] = axle.get("side")
        st["single_sensor"] = is_single_sensor(axle)
        st["seconds"] += 1
        if axle.get("online"):
            st["seconds_online"] += 1
        for src, dst in (("rx", "can_rx"), ("lost", "can_lost"), ("resync", "resyncs")):
            if isinstance(axle.get(src), int):
                st[dst] = axle[src]
        for row in wheel_rows(axle, t_iso, severity, alarm_wheel):
            self.csv.writerow(row)
        self.csv_file.flush()

    def summary(self):
        return {
            "name": self.name,
            "boot": self.boot,
            "started": self.first_t,
            "ended": self.last_t,
            "device": self.device,
            "device_clock_set": self.time_set,
            "lines": self.lines,
            "json_lines": self.json_lines,
            "usb_lost_lines": self.usb_lost_lines,
            "nodes": self.nodes,
            "alarms": self.alarms,
            "commands_sent": self.commands,
            "status_at_start": self.status_text,
        }

    def close(self):
        try:
            with open(os.path.join(self.dir, "session.json"), "w", encoding="utf-8") as f:
                json.dump(self.summary(), f, ensure_ascii=False, indent=2)
        finally:
            self.raw.close()
            self.csv_file.close()


class DriveLogger:
    """All logic that does not touch the serial port, so it can be tested with a synthetic stream."""

    def __init__(self, out_dir, share_dir=None, sounds=None, send=None, say=None):
        self.out_dir = out_dir
        self.share_dir = share_dir
        self.sounds = sounds or Sounds(enabled=False)
        self.send = send or (lambda text: None)       # Writes a command line to the unit
        self.say = say or (lambda text: None)         # Prints an event line for the driver

        self.session = None
        self.pending = []            # (t_iso, wall, line) before the boot id is known
        self.pending_since = None
        self.closed_sessions = []

        self.connected = False
        self.ever_had_data = False
        self.last_line_mono = None
        self.failing = False
        self.last_fail_sound = 0.0
        self.stale = False
        self.nodes_online = {}       # node id -> last known online flag
        self.nodes_seen_online = set()
        self.severity = "GREEN"
        self.alarm_wheel = "OK"
        self.time_sent_at = None
        self.time_tries = 0
        self.status_requested = False

    # ---- connection events -------------------------------------------------------------------
    def on_connect(self, mono):
        self.connected = True
        self.last_line_mono = mono
        self.time_sent_at = None
        self.time_tries = 0
        self.send("json")            # The unit may have been left in "human" mode

    def on_disconnect(self, mono):
        self.connected = False

    # ---- data ---------------------------------------------------------------------------------
    def feed_line(self, line, wall=None, mono=None):
        wall = wall or datetime.now().astimezone()
        mono = time.monotonic() if mono is None else mono
        t_iso = wall.isoformat(timespec="milliseconds")
        self.last_line_mono = mono
        self.ever_had_data = True

        obj = None
        if line.startswith("{"):
            try:
                obj = json.loads(line)
            except ValueError:
                obj = None
        boot = obj.get("boot") if isinstance(obj, dict) else None

        if any(line.startswith(marker) for marker in BOOT_MARKERS):
            # The unit restarted: whatever follows belongs to a new recording
            if self.session is not None:
                self.say("Блок перезавантажився, запис %s закрито" % self.session.name)
                self._close_session()
            self._reset_boot_state()

        if self.session is not None and isinstance(boot, int) and self.session.boot is not None \
                and boot != self.session.boot:
            self.say("Нове завантаження блока (%d), запис %s закрито" % (boot, self.session.name))
            self._close_session()
            self._reset_boot_state()

        if self.session is None:
            if not self.pending:
                self.pending_since = mono
            self.pending.append((t_iso, wall, line))
            if isinstance(boot, int):
                self._open_session(boot)
            elif mono - self.pending_since >= BOOT_WAIT_S or len(self.pending) > 400:
                self._open_session(None)
            return

        self._record(t_iso, line, obj, mono)

    def _reset_boot_state(self):
        self.time_sent_at = None
        self.time_tries = 0
        self.status_requested = False
        self.nodes_online = {}

    def _open_session(self, boot):
        started = self.pending[0][1] if self.pending else datetime.now().astimezone()
        self.session = Session(self.out_dir, started, boot)
        self.say("Запис розпочато: %s" % self.session.dir)
        buffered, self.pending = self.pending, []
        for t_iso, _wall, line in buffered:
            obj = None
            if line.startswith("{"):
                try:
                    obj = json.loads(line)
                except ValueError:
                    obj = None
            self._record(t_iso, line, obj, self.last_line_mono)

    def _record(self, t_iso, line, obj, mono):
        s = self.session
        s.write_raw(t_iso, line)
        if not isinstance(obj, dict):
            if self.status_requested and len(s.status_text) < 40 and line.strip():
                s.status_text.append(line)
            return

        s.note_counter(obj)
        kind = obj.get("type")
        if kind == "techbit_s3_master":
            s.note_master(obj)
            self._on_severity(obj.get("severity", "GREEN"), obj.get("wheelCode", "OK"), t_iso)
            self._sync_time(obj, mono)
        elif kind == "techbit_axle":
            s.note_axle(obj, t_iso, self.severity, self.alarm_wheel)
            self._on_node_state(obj)
        elif kind == "techbit_time":
            s.time_set = {"t_laptop": t_iso, "utc": obj.get("utc"), "iso": obj.get("iso")}
            self.say("Час у блоці виставлено: %s UTC" % obj.get("iso"))
            if not self.status_requested:
                self.status_requested = True
                self.send("status")

    def _sync_time(self, master, mono):
        if master.get("timeSet") is True:
            if not self.status_requested:
                self.status_requested = True
                self.send("status")
            return
        if "timeSet" not in master:
            return                               # Old firmware without the "time" command
        if self.time_tries >= 3:
            return
        if self.time_sent_at is None or mono - self.time_sent_at >= TIME_RETRY_S:
            self.time_sent_at = mono
            self.time_tries += 1
            self.send("time %d" % int(time.time()))

    def _on_severity(self, severity, wheel, t_iso):
        rank = {"GREEN": 0, "YELLOW": 1, "RED": 2}
        if rank.get(severity, 0) > rank.get(self.severity, 0):
            self.session.alarms.append({"t": t_iso, "severity": severity, "wheel": wheel})
            self.say("ТРИВОГА %s, колесо %s" % (severity, wheel))
            self.sounds.play("alarm", times=2 if severity == "RED" else 1)
        elif severity != self.severity:
            self.session.alarms.append({"t": t_iso, "severity": severity, "wheel": wheel})
            self.say("Тривога знята: тепер %s" % severity)
        self.severity = severity
        self.alarm_wheel = wheel

    def _on_node_state(self, axle):
        node_id = axle.get("id", "?")
        online = bool(axle.get("online"))
        before = self.nodes_online.get(node_id)
        self.nodes_online[node_id] = online
        if online:
            if before is False and node_id in self.nodes_seen_online:
                self.say("Вузол %s знову на зв'язку" % node_id)
            self.nodes_seen_online.add(node_id)
        elif before is True:
            self.say("Вузол %s ЗНИК зі зв'язку" % node_id)

    # ---- health / sounds ----------------------------------------------------------------------
    def lost_nodes(self):
        return sorted(n for n, online in self.nodes_online.items()
                      if not online and n in self.nodes_seen_online)

    def tick(self, mono):
        """Call about once a second: detects a silent stream and drives the failure/recovery sounds."""
        if self.session is None and self.pending and self.pending_since is not None \
                and mono - self.pending_since >= BOOT_WAIT_S:
            self._open_session(None)

        if not self.ever_had_data:
            return
        stale = self.last_line_mono is None or (mono - self.last_line_mono) > STALE_AFTER_S
        if stale and not self.stale:
            self.say("Потік від блока зник" if self.connected else "Блок від'єднано від USB")
        if not stale and self.stale:
            self.say("Потік від блока відновлено")
        self.stale = stale

        failing = stale or bool(self.lost_nodes())
        if failing and (not self.failing or mono - self.last_fail_sound >= FAIL_REPEAT_S):
            self.sounds.play("fail")
            self.last_fail_sound = mono
        if not failing and self.failing:
            self.sounds.play("recover")
        self.failing = failing

    def status_line(self):
        if self.session is None:
            return "чекаю на блок..." if not self.ever_had_data else "чекаю на новий запис..."
        s = self.session
        online = sum(1 for v in self.nodes_online.values() if v)
        can_lost = sum(st["can_lost"] for st in s.nodes.values())
        state = "ЗБІЙ" if self.failing else "запис"
        # Most important first: the window may be narrow and the line is cut to its width
        return "%s | %s %s| вузли %d/%d | втрати USB %d CAN %d | рядків %d | %s" % (
            state, self.severity, "" if self.alarm_wheel in ("OK", "") else self.alarm_wheel + " ",
            online, len(self.nodes_online), s.usb_lost_lines, can_lost, s.lines, s.name)

    def note_command(self, text):
        if self.session is not None:
            t_iso = iso_now()
            self.session.commands.append({"t": t_iso, "cmd": text})
            self.session.write_raw(t_iso, text, kind="cmd")

    # ---- closing ------------------------------------------------------------------------------
    def _close_session(self):
        s, self.session = self.session, None
        if s is None:
            return
        s.close()
        self.closed_sessions.append(s.dir)
        shared = self._share(s)
        self.say("Запис закрито: %s%s" % (s.dir, (" -> " + shared) if shared else ""))

    def _share(self, s):
        if not self.share_dir:
            return None
        try:
            os.makedirs(self.share_dir, exist_ok=True)
            target = os.path.join(self.share_dir, s.name)
            shutil.copytree(s.dir, target, dirs_exist_ok=True)
            return target
        except OSError as exc:
            self.say("Не вдалося скопіювати в спільну теку: %s" % exc)
            return None

    def close(self):
        if self.session is None and self.pending:
            self._open_session(None)
        self._close_session()


# ------------------------------------------------------------------------------------------------
# Serial port
# ------------------------------------------------------------------------------------------------
def find_port(explicit=None, skip=()):
    if explicit:
        return explicit if os.path.exists(explicit) else None
    from serial.tools import list_ports
    for info in list_ports.comports():
        if info.vid == ESPRESSIF_VID and info.device not in skip:
            return info.device
    return None


def open_port(port):
    """Open without resetting the ESP32.

    The chip's USB-Serial/JTAG resets it when the host shows DTR low together with RTS high.
    The OS raises both lines on open; leaving them raised (pyserial's default) causes no such
    state. Clearing HUPCL stops the OS from dropping the lines one after the other on close.
    """
    import serial
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = BAUD
    ser.timeout = 0.2
    ser.write_timeout = 1.0
    ser.dtr = True
    ser.rts = True
    # Two programs reading one port steal bytes from each other and both recordings are ruined.
    # With the lock a second logger (or a serial monitor) fails to open instead.
    ser.exclusive = True
    ser.open()
    try:
        import termios
        attrs = termios.tcgetattr(ser.fd)
        attrs[2] &= ~termios.HUPCL
        termios.tcsetattr(ser.fd, termios.TCSANOW, attrs)
    except Exception:
        pass
    return ser


def default_share_dir():
    env = os.environ.get("TECHBIT_SHARE_DIR")
    if env:
        return os.path.expanduser(env)
    # Google Drive for desktop: ~/Library/CloudStorage/GoogleDrive-<account>/<My Drive, localised>
    for root in sorted(glob.glob(os.path.expanduser("~/Library/CloudStorage/GoogleDrive-*"))):
        for name in ("My Drive", "Мій диск", "Мой диск"):
            candidate = os.path.join(root, name)
            if os.path.isdir(candidate):
                return os.path.join(candidate, "TechBIT-drives")
    return None


def run(args):
    out_dir = os.path.expanduser(args.out)
    os.makedirs(out_dir, exist_ok=True)
    share_dir = None if args.no_share else (os.path.expanduser(args.share_dir) if args.share_dir
                                            else default_share_dir())

    ser_box = {"ser": None}
    status_shown = {"on": False}

    def say(text):
        if status_shown["on"]:
            sys.stdout.write("\r\033[K")
            status_shown["on"] = False
        sys.stdout.write("%s  %s\n" % (datetime.now().strftime("%H:%M:%S"), text))
        sys.stdout.flush()

    def send(text):
        ser = ser_box["ser"]
        if ser is None:
            return
        try:
            ser.write((text + "\n").encode("utf-8"))
        except Exception:
            pass

    sounds = Sounds(enabled=not args.quiet)
    logger = DriveLogger(out_dir, share_dir, sounds, send, say)

    say("Записи: %s" % out_dir)
    say("Спільна тека: %s" % (share_dir or "немає (записи лишаються локально)"))
    if not args.quiet:
        say("Перевірка звуків: збій, відновлення, тривога")
        for kind in ("fail", "recover", "alarm"):
            sounds.play(kind)
            time.sleep(1.2)
        sounds.played.clear()

    caffeinate = None
    if shutil.which("caffeinate"):
        caffeinate = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
        say("Ноутбук не засне, доки логер працює. Кришку не закривай.")

    say("Чекаю на кабінний блок на USB. Зупинка: Ctrl-C. Команди блоку можна набирати тут.")
    buf = b""
    skip_ports = {}
    last_tick = 0.0
    wrong_device_check = None
    stdin_open = sys.stdin is not None and not sys.stdin.closed
    drop_partial = False
    busy_reported = None
    try:
        while True:
            now = time.monotonic()
            ser = ser_box["ser"]

            if ser is None:
                skip = [p for p, until in skip_ports.items() if until > now]
                port = find_port(args.port, skip)
                if port:
                    try:
                        ser_box["ser"] = ser = open_port(port)
                        buf = b""
                        drop_partial = True       # We join mid-line: skip up to the first line break
                        say("Блок підключено: %s" % port)
                        logger.on_connect(now)
                        wrong_device_check = now + 6.0
                    except Exception as exc:
                        if "lock" in str(exc).lower() or "busy" in str(exc).lower():
                            if busy_reported != port:
                                busy_reported = port
                                say("Порт %s зайнятий іншою програмою (другий логер, монітор порту "
                                    "чи workbench). Закрий її: писати може лише одна." % port)
                        else:
                            say("Не вдалося відкрити %s: %s" % (port, exc))
                        skip_ports[port] = now + 5.0
                        time.sleep(0.5)
                else:
                    time.sleep(0.3)

            if ser is not None:
                try:
                    chunk = ser.read(4096) if os.path.exists(ser.port) else None
                except Exception:
                    chunk = None
                if chunk is None:
                    say("Порт зник")
                    try:
                        ser.close()
                    except Exception:
                        pass
                    ser_box["ser"] = None
                    logger.on_disconnect(now)
                elif chunk:
                    buf += chunk
                    busy_reported = None
                    if drop_partial and b"\n" in buf:
                        buf = buf.split(b"\n", 1)[1]
                        drop_partial = False
                    while not drop_partial and b"\n" in buf:
                        raw, buf = buf.split(b"\n", 1)
                        line = raw.decode("utf-8", errors="replace").rstrip("\r")
                        if not line:
                            continue
                        if '"type":"techbit_c3_node"' in line and wrong_device_check:
                            say("На %s не кабінний блок, а колісний вузол: пропускаю" % ser.port)
                            skip_ports[ser.port] = now + 60.0
                            ser.close()
                            ser_box["ser"] = None
                            logger.on_disconnect(now)
                            break
                        logger.feed_line(line)
                        if not line.startswith("{") and not line.startswith(
                                ("load:", "SPIWP", "mode:", "entry", "Build:", "Saved PC")):
                            say("блок> " + line)
                if wrong_device_check and now > wrong_device_check:
                    wrong_device_check = None

            # Commands typed by the user
            if stdin_open:
                try:
                    ready, _, _ = select.select([sys.stdin], [], [], 0)
                except (ValueError, OSError):
                    ready, stdin_open = [], False
                if ready:
                    text = sys.stdin.readline()
                    if text == "":
                        stdin_open = False        # stdin closed: keep recording without commands
                    elif text.strip():
                        send(text.strip())
                        logger.note_command(text.strip())

            if now - last_tick >= 1.0:
                last_tick = now
                logger.tick(now)
                # Keep it on one row: a wrapped line cannot be rewritten in place and floods the window
                width = shutil.get_terminal_size((100, 24)).columns
                sys.stdout.write("\r\033[K" + logger.status_line()[:max(20, width - 1)])
                sys.stdout.flush()
                status_shown["on"] = True
    except KeyboardInterrupt:
        say("Зупинка")
    finally:
        logger.close()
        if ser_box["ser"] is not None:
            try:
                ser_box["ser"].close()
            except Exception:
                pass
        if caffeinate is not None:
            caffeinate.terminate()
    for path in logger.closed_sessions:
        print("  " + path)
    return 0


def rebuild(args):
    """Re-create wheels.csv and session.json from raw.jsonl of an existing recording."""
    src = os.path.abspath(os.path.expanduser(args.session))
    raw_path = os.path.join(src, "raw.jsonl")
    if not os.path.isfile(raw_path):
        print("Немає файла %s" % raw_path)
        return 1
    out_dir = os.path.abspath(os.path.expanduser(args.out)) if args.out else src + "_rebuilt"
    os.makedirs(out_dir, exist_ok=True)
    logger = DriveLogger(out_dir, None, Sounds(enabled=False), None, print)
    mono = 0.0
    with open(raw_path, encoding="utf-8") as f:
        for text in f:
            try:
                rec = json.loads(text)
            except ValueError:
                continue
            if "line" not in rec:
                continue
            wall = datetime.fromisoformat(rec["t"])
            mono = wall.timestamp()
            logger.feed_line(rec["line"], wall, mono)
    logger.close()
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="TechBIT: запис даних поїздки з кабінного блока по USB")
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="записувати (типова команда)")
    p_reb = sub.add_parser("rebuild", help="перебудувати wheels.csv і session.json із raw.jsonl")
    for p in (parser, p_run):
        p.add_argument("--out", default="~/TechBIT-drives", help="куди писати під час поїздки")
        p.add_argument("--share-dir", default=None,
                       help="куди копіювати закритий запис (типово тека Google Drive, якщо вона є)")
        p.add_argument("--no-share", action="store_true", help="нікуди не копіювати")
        p.add_argument("--port", default=None, help="порт блока (типово шукається сам)")
        p.add_argument("--quiet", action="store_true", help="без звуків")
    p_reb.add_argument("session", help="тека запису")
    p_reb.add_argument("--out", default=None, help="куди покласти результат")

    args = parser.parse_args(argv)
    if args.command == "rebuild":
        return rebuild(args)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
