"""Thread-safe SQLite WAL + JSONL storage engine for TechBIT cab_ingest.

Implements:
- Idempotent ingestion keyed by UNIQUE(dev_id, rec_id)
- Spec 9.4 raw JSON Lines archive (`ingest.jsonl`)
- Erasing locations on request and after the storage period, in the database and in the archive
- Automatic hitch history tracking (`hitch_history`) on trailer changes
- Priority-sorted fleet "traffic light" overview
- Per-vehicle telemetry trend history & mechanic ML feedback labels
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import threading
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from .auth import generate_device_key, hash_device_key, parse_semver
from .config import MIN_DEVICE_KEY_LEN, PUBLIC_DEVICE_KEYS, DeviceRecord
from .validator import (
    DEV_ID_RE,
    EVENT_TYPE_UK,
    IngestBatch,
    IngestRecord,
    LABEL_UK,
    VALID_MECHANIC_LABELS,
    _parse_iso_utc,
    format_wheel_uk,
    normalize_phone,
    translate_reason_uk,
)


ALERT_TYPES = frozenset({"alarm", "moving_with_red", "module_lost", "trailer_changed"})
# JSON may hold these characters as they are, but a terminal obeys some of them and others break a line in two
ARCHIVE_ESCAPES = {c: f"\\u{c:04x}" for c in (*range(0x7F, 0xA0), 0x2028, 0x2029)}
# A line of the archive that broke off half-way cannot be parsed, but it may still show a place
BROKEN_LINE_PLACE_RE = re.compile(r'("(?:lat|lon)"\s*:\s*)-?[0-9][0-9.eE+-]*')
# The phone stays in the board registry only, so it is erased together with the board
DEVICE_WITH_PHONE_SQL = (
    "SELECT d.*, k.driver_phone FROM devices d LEFT JOIN device_keys k ON k.dev_id = d.dev_id"
)
# An alarm itself keeps only the hottest wheel of the whole truck. Its own axle is in the record it came from
ALERT_WITH_WHEELS_SQL = (
    "SELECT a.*, t.wheels_json FROM alerts a"
    " LEFT JOIN telemetry_records t ON t.dev_id = a.dev_id AND t.rec_id = a.rec_id"
)


def _reason_shown(reason: str, wheel: Dict[str, Any]) -> str:
    """The cab only marks a broken temperature sensor in its records and gives no reason for it."""
    return "SENSOR_WEAK_SIGNAL" if reason == "NORMAL" and wheel.get("open") else reason

# ECDSA P-256 r||s from firmware/scripts/ota_sign.py. The server checks only the format: it has no keys.
OTA_SIG_RE = re.compile(r"[0-9a-f]{128}")

# Columns that databases created before 2026-12-24 do not have
ADDED_COLUMNS = (
    ("devices", "muted", "INTEGER NOT NULL DEFAULT 0"),
    ("telemetry_records", "muted", "INTEGER NOT NULL DEFAULT 0"),
    ("alerts", "muted", "INTEGER NOT NULL DEFAULT 0"),
    ("ota_releases", "sig", "TEXT NOT NULL DEFAULT ''"),
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_epoch(ts_utc: str) -> float:
    try:
        return datetime.fromisoformat(ts_utc.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _archive_line(entry: Dict[str, Any]) -> str:
    text = json.dumps(entry, ensure_ascii=False, separators=(",", ":")).translate(ARCHIVE_ESCAPES)
    # A lone surrogate from a bad text field stays a JSON escape instead of failing the write
    return text.encode("utf-8", errors="backslashreplace").decode("utf-8") + "\n"


class FleetStorage:
    """SQLite (WAL) + JSONL repository with clean schema matching schema_postgres.sql."""

    def __init__(
        self,
        db_path: Path,
        jsonl_path: Path,
        offline_after_sec: int = 1800,
        rejected_device_keys: Iterable[str] = (),
    ) -> None:
        self.db_path = db_path
        self.jsonl_path = jsonl_path
        self.offline_after_sec = offline_after_sec
        self._rejected_key_hashes = frozenset(hash_device_key(k) for k in rejected_device_keys)
        self._lock = threading.RLock()

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        self._read_conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._read_conn.row_factory = sqlite3.Row
        self._read_lock = threading.Lock()

    def close(self) -> None:
        with self._lock, self._read_lock:
            self._conn.close()
            self._read_conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA busy_timeout=5000;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.execute("PRAGMA secure_delete=ON;")  # Erased places and phones are overwritten in the file
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS devices (
                    dev_id          TEXT PRIMARY KEY,
                    fleet_name      TEXT NOT NULL DEFAULT 'Default Fleet',
                    label           TEXT NOT NULL DEFAULT '',
                    fw_version      TEXT NOT NULL DEFAULT '',
                    tractor_id      TEXT NOT NULL DEFAULT '',
                    trailer_id      TEXT NOT NULL DEFAULT '',
                    last_seen_utc   TEXT NOT NULL DEFAULT '',
                    last_rec_utc    TEXT NOT NULL DEFAULT '',
                    last_lat        REAL,
                    last_lon        REAL,
                    last_kmh        INTEGER,
                    last_vbus       REAL,
                    severity        INTEGER NOT NULL DEFAULT 0,
                    moving_with_red INTEGER NOT NULL DEFAULT 0,
                    max_temp_c      REAL,
                    max_delta_c     REAL NOT NULL DEFAULT 0.0,
                    hottest_wheel   TEXT NOT NULL DEFAULT '',
                    alarm_reason    TEXT NOT NULL DEFAULT 'NORMAL',
                    muted           INTEGER NOT NULL DEFAULT 0,
                    wheels_json     TEXT NOT NULL DEFAULT '[]',
                    total_records   INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS telemetry_records (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    dev_id          TEXT NOT NULL,
                    rec_id          TEXT NOT NULL,
                    ts_utc          TEXT NOT NULL,
                    received_utc    TEXT NOT NULL,
                    rec_type        TEXT NOT NULL,
                    lat             REAL,
                    lon             REAL,
                    kmh             INTEGER,
                    vbus            REAL,
                    tractor_id      TEXT NOT NULL,
                    trailer_id      TEXT NOT NULL,
                    unbound         INTEGER NOT NULL DEFAULT 0,
                    muted           INTEGER NOT NULL DEFAULT 0,
                    alarm_id        INTEGER NOT NULL DEFAULT 0,
                    wheel_code      TEXT NOT NULL DEFAULT '',
                    reason          TEXT NOT NULL DEFAULT 'NORMAL',
                    severity        INTEGER NOT NULL DEFAULT 0,
                    max_temp_c      REAL,
                    max_delta_c     REAL NOT NULL DEFAULT 0.0,
                    hottest_wheel   TEXT NOT NULL DEFAULT '',
                    wheels_json     TEXT NOT NULL DEFAULT '[]',
                    UNIQUE(dev_id, rec_id)
                );

                CREATE INDEX IF NOT EXISTS idx_tel_dev_ts
                    ON telemetry_records(dev_id, id DESC);

                CREATE INDEX IF NOT EXISTS idx_tel_dev_tsutc
                    ON telemetry_records(dev_id, ts_utc DESC, id DESC);

                CREATE TABLE IF NOT EXISTS hitch_history (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    dev_id          TEXT NOT NULL,
                    tractor_id      TEXT NOT NULL,
                    trailer_id      TEXT NOT NULL,
                    from_utc        TEXT NOT NULL,
                    to_utc          TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_hitch_dev
                    ON hitch_history(dev_id, id DESC);

                CREATE TABLE IF NOT EXISTS alerts (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    dev_id          TEXT NOT NULL,
                    rec_id          TEXT NOT NULL,
                    ts_utc          TEXT NOT NULL,
                    received_utc    TEXT NOT NULL,
                    fleet_name      TEXT NOT NULL DEFAULT '',
                    tractor_id      TEXT NOT NULL,
                    trailer_id      TEXT NOT NULL,
                    unbound         INTEGER NOT NULL DEFAULT 0,
                    muted           INTEGER NOT NULL DEFAULT 0,
                    alert_type      TEXT NOT NULL,
                    alarm_id        INTEGER NOT NULL DEFAULT 0,
                    severity        INTEGER NOT NULL DEFAULT 2,
                    wheel_code      TEXT NOT NULL DEFAULT '',
                    reason          TEXT NOT NULL DEFAULT 'NORMAL',
                    max_temp_c      REAL,
                    max_delta_c     REAL NOT NULL DEFAULT 0.0,
                    kmh             INTEGER,
                    lat             REAL,
                    lon             REAL,
                    mechanic_label  TEXT NOT NULL DEFAULT 'unreviewed',
                    mechanic_note   TEXT NOT NULL DEFAULT '',
                    labeled_by      TEXT NOT NULL DEFAULT '',
                    labeled_utc     TEXT NOT NULL DEFAULT '',
                    UNIQUE(dev_id, rec_id)
                );

                CREATE INDEX IF NOT EXISTS idx_alerts_ts
                    ON alerts(id DESC);

                CREATE TABLE IF NOT EXISTS device_keys (
                    dev_id      TEXT PRIMARY KEY,
                    key_sha256  TEXT NOT NULL,
                    key_hint    TEXT NOT NULL DEFAULT '',
                    fleet_name  TEXT NOT NULL DEFAULT 'Default Fleet',
                    label       TEXT NOT NULL DEFAULT '',
                    enabled     INTEGER NOT NULL DEFAULT 1,
                    created_utc TEXT NOT NULL,
                    updated_utc TEXT NOT NULL,
                    driver_phone TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS deleted_devices (
                    dev_id      TEXT PRIMARY KEY,
                    deleted_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS location_erasures (
                    dev_id     TEXT PRIMARY KEY,
                    erased_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ota_releases (
                    version        TEXT PRIMARY KEY,
                    filename       TEXT NOT NULL,
                    size_bytes     INTEGER NOT NULL,
                    sha256         TEXT NOT NULL,
                    sig            TEXT NOT NULL DEFAULT '',
                    notes          TEXT NOT NULL DEFAULT '',
                    is_active      INTEGER NOT NULL DEFAULT 0,
                    uploaded_utc   TEXT NOT NULL,
                    download_count INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            cur.execute("BEGIN IMMEDIATE")  # Of two servers that start together only one may add the column
            columns = {r["name"] for r in cur.execute("PRAGMA table_info(device_keys)")}
            if "driver_phone" not in columns:  # A database from an older version
                cur.execute("ALTER TABLE device_keys ADD COLUMN driver_phone TEXT NOT NULL DEFAULT ''")
            for table, column, definition in ADDED_COLUMNS:
                if column not in {r["name"] for r in cur.execute(f"PRAGMA table_info({table})")}:
                    cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            self._conn.commit()

    def sync_configured_devices(self, devices: Dict[str, DeviceRecord]) -> List[str]:
        """Registers new boards from devices.json / DEMO_DEVICE_KEYS without overwriting UI edits.

        The console has the last word: a board deleted there stays deleted, and a key changed in
        devices.json later is not taken over. Returns notes about such boards for the operator.
        """
        notes: List[str] = []
        public_hashes = {hash_device_key(k) for k in PUBLIC_DEVICE_KEYS}
        now = _utc_now_iso()
        with self._lock:
            cur = self._conn.cursor()
            deleted = {r["dev_id"] for r in cur.execute("SELECT dev_id FROM deleted_devices")}
            for rec in devices.values():
                if rec.dev_id in deleted:
                    notes.append(f"{rec.dev_id}: deleted in the console, so the configured entry is ignored")
                    continue
                digest = hash_device_key(rec.key)
                hint = rec.key[-4:] if len(rec.key) >= 4 else "****"
                cur.execute(
                    """
                    INSERT OR IGNORE INTO device_keys (
                        dev_id, key_sha256, key_hint, fleet_name, label, enabled, created_utc, updated_utc,
                        driver_phone
                    ) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (rec.dev_id, digest, hint, rec.fleet, rec.label, now, now, rec.phone),
                )
                if cur.rowcount > 0:
                    continue
                registered = cur.execute(
                    "SELECT key_sha256 FROM device_keys WHERE dev_id = ?", (rec.dev_id,)
                ).fetchone()["key_sha256"]
                if registered == digest:
                    continue
                if registered in public_hashes:
                    # A demo or example key gives way to the real one
                    cur.execute(
                        "UPDATE device_keys SET key_sha256 = ?, key_hint = ?, updated_utc = ? WHERE dev_id = ?",
                        (digest, hint, now, rec.dev_id),
                    )
                else:
                    notes.append(
                        f"{rec.dev_id}: the configured key differs from the registered one and is ignored, "
                        "the registered one stays valid; to change it, rotate the key in the console"
                    )
            self._conn.commit()
            for row in cur.execute("SELECT dev_id, key_sha256 FROM device_keys ORDER BY dev_id"):
                if row["key_sha256"] in self._rejected_key_hashes:
                    notes.append(f"{row['dev_id']}: has a demo or example key, which this server does not accept")
        return notes

    def verify_device_key(self, dev_id: str, provided_key: str) -> Optional[DeviceRecord]:
        """Constant-time verification against hashed device_keys registry."""
        if not dev_id or not provided_key:
            return None
        provided_hash = hash_device_key(provided_key)
        with self._lock:
            row = self._conn.execute(
                """
                SELECT dev_id, key_sha256, fleet_name, label, enabled
                FROM device_keys
                WHERE dev_id = ?
                """,
                (dev_id,),
            ).fetchone()
        if row is None or not row["enabled"] or row["key_sha256"] in self._rejected_key_hashes:
            return None
        if hmac.compare_digest(row["key_sha256"], provided_hash):
            return DeviceRecord(
                dev_id=row["dev_id"],
                key="",
                fleet=row["fleet_name"],
                label=row["label"],
            )
        return None

    def list_registered_devices(self) -> List[Dict[str, Any]]:
        """Lists all provisioned cab boards joined with their latest live telemetry status."""
        now_epoch = datetime.now(timezone.utc).timestamp()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT k.dev_id, k.key_hint, k.fleet_name, k.label, k.enabled,
                       k.created_utc, k.updated_utc, k.driver_phone,
                       d.fw_version, d.tractor_id, d.trailer_id, d.last_seen_utc,
                       d.total_records, d.severity
                FROM device_keys k
                LEFT JOIN devices d ON d.dev_id = k.dev_id
                ORDER BY k.enabled DESC, k.dev_id ASC
                """
            ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            last_seen = r["last_seen_utc"] or ""
            seen_epoch = _parse_epoch(last_seen) if last_seen else 0.0
            online = seen_epoch > 0 and (now_epoch - seen_epoch) <= self.offline_after_sec
            out.append(
                {
                    "dev_id": r["dev_id"],
                    "key_hint": r["key_hint"],
                    "fleet_name": r["fleet_name"],
                    "label": r["label"],
                    "driver_phone": r["driver_phone"],
                    "enabled": bool(r["enabled"]),
                    "created_utc": r["created_utc"],
                    "updated_utc": r["updated_utc"],
                    "fw": r["fw_version"] or "",
                    "tractor": r["tractor_id"] or "",
                    "trailer": r["trailer_id"] or "",
                    "last_seen_utc": last_seen,
                    "online": online,
                    "total_records": int(r["total_records"] or 0),
                    "severity": int(r["severity"] or 0),
                }
            )
        return out

    def create_device(
        self,
        dev_id: str,
        *,
        fleet_name: str = "Default Fleet",
        label: str = "",
        raw_key: Optional[str] = None,
        driver_phone: str = "",
    ) -> Tuple[Dict[str, Any], str]:
        clean_id = dev_id.strip()
        if not DEV_ID_RE.match(clean_id):
            raise ValueError("Invalid dev_id (use 3-24 chars: A-Z, 0-9, _, -)")
        clean_fleet = (fleet_name or "Default Fleet").strip()[:64] or "Default Fleet"
        clean_label = (label or "").strip()[:80]
        clean_phone = normalize_phone(driver_phone)
        secret_key = raw_key.strip() if raw_key and raw_key.strip() else generate_device_key()
        if len(secret_key) < MIN_DEVICE_KEY_LEN or len(secret_key) > 128:
            raise ValueError(f"Device key length must be between {MIN_DEVICE_KEY_LEN} and 128 characters")
        digest = hash_device_key(secret_key)
        if digest in self._rejected_key_hashes:
            raise ValueError("Demo and example device keys are not accepted")
        hint = secret_key[-4:]
        now = _utc_now_iso()
        with self._lock, self._conn:
            cur = self._conn.cursor()
            exists = cur.execute(
                "SELECT 1 FROM device_keys WHERE dev_id = ?", (clean_id,)
            ).fetchone()
            if exists is not None:
                raise ValueError(f"Device '{clean_id}' already exists")
            cur.execute(
                """
                INSERT INTO device_keys (
                    dev_id, key_sha256, key_hint, fleet_name, label, enabled, created_utc, updated_utc,
                    driver_phone
                ) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (clean_id, digest, hint, clean_fleet, clean_label, now, now, clean_phone),
            )
            cur.execute("DELETE FROM deleted_devices WHERE dev_id = ?", (clean_id,))
            rec = self._get_registered_device_locked(clean_id)
        if rec is None:
            raise RuntimeError(f"Failed to read created device '{clean_id}'")
        return rec, secret_key

    def _get_registered_device_locked(self, dev_id: str) -> Optional[Dict[str, Any]]:
        now_epoch = datetime.now(timezone.utc).timestamp()
        r = self._conn.execute(
            """
            SELECT k.dev_id, k.key_hint, k.fleet_name, k.label, k.enabled,
                   k.created_utc, k.updated_utc, k.driver_phone,
                   d.fw_version, d.tractor_id, d.trailer_id, d.last_seen_utc,
                   d.total_records, d.severity
            FROM device_keys k
            LEFT JOIN devices d ON d.dev_id = k.dev_id
            WHERE k.dev_id = ?
            """,
            (dev_id,),
        ).fetchone()
        if r is None:
            return None
        last_seen = r["last_seen_utc"] or ""
        seen_epoch = _parse_epoch(last_seen) if last_seen else 0.0
        online = seen_epoch > 0 and (now_epoch - seen_epoch) <= self.offline_after_sec
        return {
            "dev_id": r["dev_id"],
            "key_hint": r["key_hint"],
            "fleet_name": r["fleet_name"],
            "label": r["label"],
            "driver_phone": r["driver_phone"],
            "enabled": bool(r["enabled"]),
            "created_utc": r["created_utc"],
            "updated_utc": r["updated_utc"],
            "fw": r["fw_version"] or "",
            "tractor": r["tractor_id"] or "",
            "trailer": r["trailer_id"] or "",
            "last_seen_utc": last_seen,
            "online": online,
            "total_records": int(r["total_records"] or 0),
            "severity": int(r["severity"] or 0),
        }

    def update_device(
        self,
        dev_id: str,
        *,
        fleet_name: Optional[str] = None,
        label: Optional[str] = None,
        enabled: Optional[bool] = None,
        driver_phone: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        clean_phone = normalize_phone(driver_phone) if driver_phone is not None else None
        now = _utc_now_iso()
        with self._lock, self._conn:
            cur = self._conn.cursor()
            row = cur.execute(
                "SELECT fleet_name, label, enabled, driver_phone FROM device_keys WHERE dev_id = ?",
                (dev_id,),
            ).fetchone()
            if row is None:
                return None
            new_fleet = (
                fleet_name.strip()[:64] if fleet_name is not None and fleet_name.strip() else row["fleet_name"]
            )
            new_label = label.strip()[:80] if label is not None else row["label"]
            new_enabled = (1 if enabled else 0) if enabled is not None else row["enabled"]
            new_phone = clean_phone if clean_phone is not None else row["driver_phone"]
            cur.execute(
                """
                UPDATE device_keys
                SET fleet_name = ?, label = ?, enabled = ?, driver_phone = ?, updated_utc = ?
                WHERE dev_id = ?
                """,
                (new_fleet, new_label, new_enabled, new_phone, now, dev_id),
            )
            cur.execute(
                "UPDATE devices SET fleet_name = ?, label = ? WHERE dev_id = ?",
                (new_fleet, new_label, dev_id),
            )
            return self._get_registered_device_locked(dev_id)

    def rotate_device_key(self, dev_id: str) -> Optional[Tuple[Dict[str, Any], str]]:
        new_key = generate_device_key()
        digest = hash_device_key(new_key)
        hint = new_key[-4:]
        now = _utc_now_iso()
        with self._lock, self._conn:
            cur = self._conn.cursor()
            cur.execute(
                """
                UPDATE device_keys
                SET key_sha256 = ?, key_hint = ?, enabled = 1, updated_utc = ?
                WHERE dev_id = ?
                """,
                (digest, hint, now, dev_id),
            )
            if cur.rowcount == 0:
                return None
            rec = self._get_registered_device_locked(dev_id)
        return (rec, new_key) if rec is not None else None

    def delete_device(self, dev_id: str) -> bool:
        with self._lock, self._conn:
            cur = self._conn.cursor()
            cur.execute("DELETE FROM device_keys WHERE dev_id = ?", (dev_id,))
            if cur.rowcount == 0:
                return False
            # Remembered, so that devices.json does not bring the board back at the next start
            cur.execute(
                "INSERT OR REPLACE INTO deleted_devices(dev_id, deleted_utc) VALUES (?, ?)",
                (dev_id, _utc_now_iso()),
            )
        with self._lock:  # Otherwise the phone number of the driver stays in the write-ahead log on the disk
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return True

    def erase_locations(self, dev_id: str) -> Optional[int]:
        """Erases every stored place of one truck. Its temperatures, vibration and alarms stay.

        Returns the number of measurements that had a place, or None for an unknown board.
        """
        with self._lock:
            known = self._conn.execute(
                "SELECT 1 FROM devices WHERE dev_id = ? UNION SELECT 1 FROM device_keys WHERE dev_id = ?",
                (dev_id, dev_id),
            ).fetchone()
            if known is None:
                return None
            with self._conn:
                # The cab keeps unsent records for days: they must not bring the erased places back
                self._conn.execute(
                    "INSERT OR REPLACE INTO location_erasures(dev_id, erased_utc) VALUES (?, ?)",
                    (dev_id, _utc_now_iso()),
                )
            return self._erase_places("dev_id = ?", (dev_id,), lambda entry, _rec: entry.get("dev") == dev_id)

    def erase_locations_before(self, before_utc: str) -> int:
        """Erases the places of all trucks that were measured or received before this moment."""

        def is_old(entry: Dict[str, Any], rec: Dict[str, Any]) -> bool:
            return str(entry.get("received_utc", "")) < before_utc or _parse_iso_utc(rec.get("t")) < before_utc

        with self._lock:
            return self._erase_places("(ts_utc < ? OR received_utc < ?)", (before_utc, before_utc), is_old)

    def _erase_places(
        self, where: str, args: Tuple[str, ...], matches: Callable[[Dict[str, Any], Dict[str, Any]], bool]
    ) -> int:
        has_place = "(lat IS NOT NULL OR lon IS NOT NULL)"
        live_where = where.replace("ts_utc", "last_rec_utc").replace("received_utc", "last_seen_utc")
        with self._lock:
            with self._conn:
                erased = self._conn.execute(
                    f"UPDATE telemetry_records SET lat = NULL, lon = NULL WHERE {where} AND {has_place}", args
                ).rowcount
                self._conn.execute(f"UPDATE alerts SET lat = NULL, lon = NULL WHERE {where} AND {has_place}", args)
                self._conn.execute(f"UPDATE devices SET last_lat = NULL, last_lon = NULL WHERE {live_where}", args)
            self._erase_archive_places(matches)
            with self._read_lock:  # Otherwise the old places stay in the write-ahead log on the disk
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return erased

    def _erase_archive_places(self, matches: Callable[[Dict[str, Any], Dict[str, Any]], bool]) -> None:
        """Writes the archive anew and swaps the files at the end, so a crash cannot damage it."""
        if not self.jsonl_path.exists():
            return
        temp = self.jsonl_path.with_name(self.jsonl_path.name + ".tmp")
        changed = False
        try:
            with self.jsonl_path.open(encoding="utf-8", errors="surrogateescape", newline="\n") as src, temp.open(
                "w", encoding="utf-8", errors="surrogateescape", newline="\n"
            ) as dst:
                for line in src:
                    new_line = self._without_places(line, matches)
                    changed = changed or new_line != line
                    dst.write(new_line)
                dst.flush()
                os.fsync(dst.fileno())
            if changed:
                shutil.copymode(self.jsonl_path, temp)
                os.replace(temp, self.jsonl_path)
        finally:
            temp.unlink(missing_ok=True)

    @staticmethod
    def _without_places(line: str, matches: Callable[[Dict[str, Any], Dict[str, Any]], bool]) -> str:
        try:
            entry = json.loads(line)
            recs = entry["recs"]
            found = [r for r in recs if (r.get("lat"), r.get("lon")) != (None, None) and matches(entry, r)]
        except (ValueError, KeyError, TypeError, AttributeError):
            return BROKEN_LINE_PLACE_RE.sub(r"\1null", line)
        if not found:
            return line
        for rec in found:
            rec.update(lat=None, lon=None)
        return _archive_line(entry)

    def hide_from_chart(self, dev_id: str, *, since_utc: str) -> None:
        """Only for the demo: the heating before an alarm takes the place of the newest measurements.

        The rows stay, because the alarms in the journal read their wheels from them.
        """
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE telemetry_records SET unbound = 1 WHERE dev_id = ? AND ts_utc >= ?", (dev_id, since_utc)
            )

    def save_ota_release(
        self,
        *,
        version: str,
        data: bytes,
        ota_dir: Path,
        notes: str = "",
        sig: str = "",
        activate: bool = False,
        max_bytes: int = 4 * 1024 * 1024,
    ) -> Dict[str, Any]:
        clean_ver = version.strip().lstrip("v")
        if parse_semver(clean_ver) is None:
            raise ValueError("Version must follow MAJOR.MINOR.PATCH (e.g. 3.1.0)")
        if not data:
            raise ValueError("Firmware binary cannot be empty")
        if len(data) > max_bytes:
            raise ValueError(f"Firmware binary exceeds maximum size ({max_bytes} bytes)")
        clean_sig = sig.strip().lower()
        if clean_sig and not OTA_SIG_RE.fullmatch(clean_sig):
            raise ValueError("Signature must be exactly 128 hex characters (the sig line from ota_sign.py)")

        sha256 = hashlib.sha256(data).hexdigest()
        now = _utc_now_iso()
        clean_notes = notes.strip()[:240]
        filename = f"cab_screen_v2_{clean_ver}.bin"

        with self._lock, self._conn:
            ota_dir.mkdir(parents=True, exist_ok=True)
            target = (ota_dir / filename).resolve()
            target.relative_to(ota_dir.resolve())

            tmp_path: Optional[Path] = None
            try:
                with tempfile.NamedTemporaryFile(dir=ota_dir, prefix=".ota_", suffix=".tmp", delete=False) as tf:
                    tmp_path = Path(tf.name)
                    tf.write(data)
                    tf.flush()
                    os.fsync(tf.fileno())
                os.replace(tmp_path, target)
                tmp_path = None
            finally:
                if tmp_path is not None and tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)

            cur = self._conn.cursor()
            if activate:
                cur.execute("UPDATE ota_releases SET is_active = 0")
            cur.execute(
                """
                INSERT INTO ota_releases (
                    version, filename, size_bytes, sha256, sig, notes, is_active, uploaded_utc, download_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
                ON CONFLICT(version) DO UPDATE SET
                    filename = excluded.filename,
                    size_bytes = excluded.size_bytes,
                    sha256 = excluded.sha256,
                    sig = excluded.sig,
                    notes = excluded.notes,
                    is_active = CASE WHEN excluded.is_active = 1 THEN 1 ELSE ota_releases.is_active END,
                    uploaded_utc = excluded.uploaded_utc
                """,
                (clean_ver, filename, len(data), sha256, clean_sig, clean_notes, 1 if activate else 0, now),
            )
            row = cur.execute(
                "SELECT * FROM ota_releases WHERE version = ?", (clean_ver,)
            ).fetchone()
        return self._serialize_ota(row)

    def _serialize_ota(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "version": row["version"],
            "filename": row["filename"],
            "size_bytes": int(row["size_bytes"]),
            "sha256": row["sha256"],
            "sig": row["sig"],
            "notes": row["notes"],
            "is_active": bool(row["is_active"]),
            "uploaded_utc": row["uploaded_utc"],
            "download_count": int(row["download_count"]),
        }

    def list_ota_releases(self) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM ota_releases ORDER BY is_active DESC, uploaded_utc DESC"
            ).fetchall()
        return [self._serialize_ota(r) for r in rows]

    def get_active_ota_release(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM ota_releases WHERE is_active = 1 LIMIT 1"
            ).fetchone()
        return self._serialize_ota(row) if row is not None else None

    def get_ota_release(self, version: str) -> Optional[Dict[str, Any]]:
        clean_ver = version.strip().lstrip("v")
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM ota_releases WHERE version = ?", (clean_ver,)
            ).fetchone()
        return self._serialize_ota(row) if row is not None else None

    def set_active_ota_release(self, version: Optional[str]) -> Optional[Dict[str, Any]]:
        with self._lock:
            cur = self._conn.cursor()
            if version is None or not version.strip():
                cur.execute("UPDATE ota_releases SET is_active = 0")
                self._conn.commit()
                return None
            clean_ver = version.strip().lstrip("v")
            exists = cur.execute(
                "SELECT 1 FROM ota_releases WHERE version = ?", (clean_ver,)
            ).fetchone()
            if exists is None:
                raise KeyError(clean_ver)
            cur.execute("UPDATE ota_releases SET is_active = 0")
            cur.execute("UPDATE ota_releases SET is_active = 1 WHERE version = ?", (clean_ver,))
            self._conn.commit()
            row = cur.execute(
                "SELECT * FROM ota_releases WHERE version = ?", (clean_ver,)
            ).fetchone()
        return self._serialize_ota(row) if row is not None else None

    def increment_ota_downloads(self, version: str) -> None:
        clean_ver = version.strip().lstrip("v")
        with self._lock:
            self._conn.execute(
                "UPDATE ota_releases SET download_count = download_count + 1 WHERE version = ?",
                (clean_ver,),
            )
            self._conn.commit()

    def export_ml_rows(self, *, labeled_only: bool = True, limit: int = 10000) -> List[Dict[str, Any]]:
        """Exports alerts joined with full wheel snapshots for ML training / Excel audits."""
        where_clause = "WHERE a.mechanic_label != 'unreviewed'" if labeled_only else ""
        safe_limit = max(1, min(50000, int(limit)))
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT a.id AS alert_id, a.dev_id, a.rec_id, a.ts_utc, a.fleet_name,
                       a.tractor_id, a.trailer_id, a.unbound, a.alert_type, a.alarm_id,
                       a.severity, a.wheel_code, a.reason, a.max_temp_c, a.max_delta_c,
                       a.kmh, a.lat, a.lon, a.mechanic_label, a.mechanic_note,
                       a.labeled_by, a.labeled_utc,
                       t.vbus, t.wheels_json
                FROM alerts a
                LEFT JOIN telemetry_records t
                    ON t.dev_id = a.dev_id AND t.rec_id = a.rec_id
                {where_clause}
                ORDER BY a.id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            out.append(
                {
                    "alert_id": r["alert_id"],
                    "dev_id": r["dev_id"],
                    "rec_id": r["rec_id"],
                    "ts_utc": r["ts_utc"],
                    "fleet_name": r["fleet_name"],
                    "tractor": r["tractor_id"],
                    "trailer": r["trailer_id"],
                    "unbound": bool(r["unbound"]),
                    "alert_type": r["alert_type"],
                    "alarm_id": r["alarm_id"],
                    "firmware_severity": r["severity"],
                    "wheel_code": r["wheel_code"],
                    "firmware_reason": r["reason"],
                    "max_temp_c": r["max_temp_c"],
                    "max_delta_c": r["max_delta_c"],
                    "kmh": r["kmh"],
                    "vbus": r["vbus"],
                    "lat": r["lat"],
                    "lon": r["lon"],
                    "mechanic_label": r["mechanic_label"],
                    "mechanic_note": r["mechanic_note"],
                    "labeled_by": r["labeled_by"],
                    "labeled_utc": r["labeled_utc"],
                    "wheels": json.loads(r["wheels_json"] or "[]"),
                }
            )
        return out

    def ingest_batch(
        self,
        batch: IngestBatch,
        *,
        fleet_name: str,
        device_label: str,
        raw_payload: Dict[str, Any],
    ) -> Tuple[List[str], List[Dict[str, Any]], int]:
        """Stores a validated batch idempotently.

        Returns:
            (acked_ids, new_alerts_to_notify, duplicate_count)
        """
        received_utc = _utc_now_iso()
        acked_ids: List[str] = []
        new_alerts: List[Dict[str, Any]] = []
        duplicates = 0

        with self._lock, self._conn:
            cur = self._conn.cursor()

            # Ensure device row exists before updating
            cur.execute(
                """
                INSERT INTO devices(dev_id, fleet_name, label, fw_version, last_seen_utc)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(dev_id) DO UPDATE SET
                    fleet_name = excluded.fleet_name,
                    label = CASE WHEN excluded.label != '' THEN excluded.label ELSE devices.label END,
                    fw_version = excluded.fw_version,
                    last_seen_utc = excluded.last_seen_utc
                """,
                (batch.dev_id, fleet_name, device_label, batch.fw, received_utc),
            )

            existing_dev = cur.execute(
                "SELECT tractor_id, trailer_id, severity, last_rec_utc FROM devices WHERE dev_id = ?",
                (batch.dev_id,),
            ).fetchone()
            cur_tractor = existing_dev["tractor_id"] if existing_dev else ""
            cur_trailer = existing_dev["trailer_id"] if existing_dev else ""
            cur_severity = int(existing_dev["severity"]) if existing_dev else 0
            cur_last_rec = existing_dev["last_rec_utc"] if existing_dev else ""

            accepted_raw_recs: List[Dict[str, Any]] = []
            raw_recs_list = raw_payload.get("recs", [])
            erasure = cur.execute(
                "SELECT erased_utc FROM location_erasures WHERE dev_id = ?", (batch.dev_id,)
            ).fetchone()
            erased_utc = erasure["erased_utc"] if erasure else ""

            for idx, rec in enumerate(batch.records):
                place_erased = rec.ts_utc <= erased_utc
                if place_erased:
                    rec = replace(rec, lat=None, lon=None)
                wheels_json = json.dumps(
                    [
                        {
                            "w": w.code,
                            "c": w.temp_c,
                            "vib": w.vib_level,
                            "sev": w.sev,
                            "open": w.sensor_open,
                        }
                        for w in rec.wheels
                    ],
                    ensure_ascii=False,
                    separators=(",", ":"),
                )

                cur.execute(
                    """
                    INSERT OR IGNORE INTO telemetry_records (
                        dev_id, rec_id, ts_utc, received_utc, rec_type,
                        lat, lon, kmh, vbus, tractor_id, trailer_id,
                        unbound, muted, alarm_id, wheel_code, reason,
                        severity, max_temp_c, max_delta_c, hottest_wheel, wheels_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        batch.dev_id,
                        rec.rec_id,
                        rec.ts_utc,
                        received_utc,
                        rec.rec_type,
                        rec.lat,
                        rec.lon,
                        rec.kmh,
                        rec.vbus,
                        rec.tractor,
                        rec.trailer,
                        1 if rec.unbound else 0,
                        1 if rec.muted else 0,
                        rec.alarm_id,
                        rec.wheel,
                        rec.reason,
                        rec.severity,
                        rec.max_temp_c,
                        rec.max_delta_c,
                        rec.hottest_wheel,
                        wheels_json,
                    ),
                )

                # Always ack valid records even if already stored (Spec 9.3/9.4 idempotency!)
                acked_ids.append(rec.rec_id)
                if cur.rowcount == 0:
                    duplicates += 1
                    continue

                if idx < len(raw_recs_list) and isinstance(raw_recs_list[idx], dict):
                    raw_rec = raw_recs_list[idx]
                    accepted_raw_recs.append({**raw_rec, "lat": None, "lon": None} if place_erased else raw_rec)

                # Spec 9.2 backfill guard: older drained history must NOT overwrite live state
                is_fresher = (not cur_last_rec) or (rec.ts_utc >= cur_last_rec)

                # Track trailer hitch changes (only on live/fresher packets)
                if (
                    is_fresher
                    and not rec.unbound
                    and rec.tractor
                    and (rec.trailer != cur_trailer or rec.tractor != cur_tractor or rec.rec_type == "trailer_changed")
                ):
                    cur.execute(
                        """
                        UPDATE hitch_history
                        SET to_utc = ?
                        WHERE dev_id = ? AND to_utc IS NULL
                        """,
                        (rec.ts_utc, batch.dev_id),
                    )
                    if rec.trailer:
                        cur.execute(
                            """
                            INSERT INTO hitch_history(dev_id, tractor_id, trailer_id, from_utc)
                            VALUES (?, ?, ?, ?)
                            """,
                            (batch.dev_id, rec.tractor, rec.trailer, rec.ts_utc),
                        )
                    cur_tractor = rec.tractor
                    cur_trailer = rec.trailer

                # This firmware starts with a "state" record without wheels, number 1, and never sends "boot"
                kind = "boot" if not rec.wheels and rec.rec_id.endswith("-1") else rec.rec_type

                # Update live device snapshot only when fresher and not an unbound foreign trailer
                if is_fresher and not rec.unbound:
                    moving_red = 1 if rec.rec_type == "moving_with_red" else 0
                    # The module with the alarm is silent, but the cab still shows the alarm (alarmId stays)
                    live = {w.code for w in rec.wheels if w.sev not in (-1, 1)}
                    held = rec.alarm_id and cur_severity >= 2 and rec.wheel not in live
                    severity = max(rec.severity, cur_severity) if held else rec.severity
                    # The cab leaves out wheels it does not hear. Only a boot record says nothing about
                    # them; after any other record a missing wheel must not keep its old temperature.
                    keep_wheels = kind == "boot" and not rec.wheels
                    cur.execute(
                        """
                        UPDATE devices SET
                            tractor_id      = CASE WHEN ? != '' THEN ? ELSE tractor_id END,
                            trailer_id      = ?,
                            last_rec_utc    = ?,
                            last_lat        = COALESCE(?, last_lat),
                            last_lon        = COALESCE(?, last_lon),
                            last_kmh        = ?,
                            last_vbus       = COALESCE(?, last_vbus),
                            severity        = CASE WHEN ? = 'boot' THEN severity ELSE ? END,
                            moving_with_red = CASE
                                WHEN ? = 1 THEN 1
                                WHEN ? < 3 THEN 0
                                ELSE moving_with_red
                            END,
                            max_temp_c      = CASE WHEN ? THEN max_temp_c ELSE ? END,
                            max_delta_c     = CASE WHEN ? THEN max_delta_c ELSE ? END,
                            hottest_wheel   = CASE WHEN ? THEN hottest_wheel ELSE ? END,
                            alarm_reason    = CASE WHEN ? = 'boot' THEN alarm_reason ELSE ? END,
                            muted           = CASE WHEN ? = 'boot' THEN muted ELSE ? END,
                            wheels_json     = CASE WHEN ? THEN wheels_json ELSE ? END,
                            total_records   = total_records + 1
                        WHERE dev_id = ?
                        """,
                        (
                            rec.tractor,
                            rec.tractor,
                            rec.trailer,
                            rec.ts_utc,
                            rec.lat,
                            rec.lon,
                            rec.kmh,
                            rec.vbus,
                            kind,
                            severity,
                            moving_red,
                            severity,
                            keep_wheels,
                            rec.max_temp_c,
                            keep_wheels,
                            rec.max_delta_c,
                            keep_wheels,
                            rec.wheel if held else rec.hottest_wheel,
                            kind,
                            rec.reason,
                            kind,
                            1 if rec.muted else 0,
                            keep_wheels,
                            wheels_json,
                            batch.dev_id,
                        ),
                    )
                    cur_last_rec = rec.ts_utc
                else:
                    cur.execute(
                        "UPDATE devices SET total_records = total_records + 1 WHERE dev_id = ?",
                        (batch.dev_id,),
                    )

                # Create persistent alert row for dispatch & Telegram.
                # Avoid spamming on repeated 15-min `state` heartbeats once already elevated.
                should_alert = rec.rec_type in ALERT_TYPES or (
                    rec.rec_type == "state" and rec.severity >= 2 and rec.severity > cur_severity
                )
                if is_fresher and not rec.unbound and kind != "boot":
                    cur_severity = severity
                if should_alert:
                    alert_sev = rec.severity
                    if rec.rec_type == "module_lost" and alert_sev < 2:
                        alert_sev = 2
                    elif rec.rec_type == "trailer_changed":
                        alert_sev = 0
                    cur.execute(
                        """
                        INSERT OR IGNORE INTO alerts (
                            dev_id, rec_id, ts_utc, received_utc, fleet_name,
                            tractor_id, trailer_id, unbound, muted, alert_type, alarm_id,
                            severity, wheel_code, reason, max_temp_c, max_delta_c,
                            kmh, lat, lon
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            batch.dev_id,
                            rec.rec_id,
                            rec.ts_utc,
                            received_utc,
                            fleet_name,
                            rec.tractor or cur_tractor,
                            rec.trailer,
                            1 if rec.unbound else 0,
                            1 if rec.muted else 0,
                            rec.rec_type,
                            rec.alarm_id,
                            alert_sev,
                            rec.hottest_wheel if rec.wheel in ("", "OK") and not rec.unbound else rec.wheel,
                            rec.reason,
                            rec.max_temp_c,
                            rec.max_delta_c,
                            rec.kmh,
                            rec.lat,
                            rec.lon,
                        ),
                    )
                    if cur.rowcount > 0:
                        alert_row = cur.execute(
                            ALERT_WITH_WHEELS_SQL + " WHERE a.id = ?",
                            (cur.lastrowid,),
                        ).fetchone()
                        if alert_row is not None:
                            new_alerts.append(self._serialize_alert(alert_row))

            # Spec 9.4: Append raw accepted records to JSON Lines archive before committing DB
            if accepted_raw_recs:
                line = _archive_line(
                    {
                        "received_utc": received_utc,
                        "dev": batch.dev_id,
                        "fw": batch.fw,
                        "fleet": fleet_name,
                        "recs": accepted_raw_recs,
                    }
                )
                with self.jsonl_path.open("a", encoding="utf-8") as fh:
                    fh.write(line)

        return acked_ids, new_alerts, duplicates

    def _serialize_alert(self, row: sqlite3.Row) -> Dict[str, Any]:
        wheel = row["wheel_code"] or ""
        # An alarm of another truck nearby comes with the wheels of the truck that heard it
        wheels = {} if row["unbound"] else {w["w"]: w for w in json.loads(row["wheels_json"] or "[]")}
        pair = wheel[:-1] + ("R" if wheel.endswith("L") else "L")
        reason = _reason_shown(row["reason"] or "NORMAL", wheels.get(wheel, {}))
        label = row["mechanic_label"] or "unreviewed"
        alert_type = row["alert_type"]
        return {
            "id": row["id"],
            "dev_id": row["dev_id"],
            "rec_id": row["rec_id"],
            "ts_utc": row["ts_utc"],
            "received_utc": row["received_utc"],
            "fleet_name": row["fleet_name"],
            "tractor": row["tractor_id"],
            "trailer": row["trailer_id"],
            "unbound": bool(row["unbound"]),
            "muted": bool(row["muted"]),
            "type": alert_type,
            "type_uk": EVENT_TYPE_UK.get(alert_type, alert_type),
            "alarm_id": row["alarm_id"],
            "severity": row["severity"],
            "wheel": wheel,
            "wheel_uk": format_wheel_uk(wheel),
            "reason": reason,
            "reason_uk": translate_reason_uk(reason),
            "max_temp_c": row["max_temp_c"],
            "max_delta_c": row["max_delta_c"],
            "wheel_c": wheels.get(wheel, {}).get("c"),
            "pair_c": wheels.get(pair, {}).get("c"),
            "kmh": row["kmh"],
            "lat": row["lat"],
            "lon": row["lon"],
            "mechanic_label": label,
            "mechanic_label_uk": LABEL_UK.get(label, label),
            "mechanic_note": row["mechanic_note"],
            "labeled_by": row["labeled_by"],
            "labeled_utc": row["labeled_utc"],
        }

    def _serialize_device(self, row: sqlite3.Row, now_epoch: float) -> Dict[str, Any]:
        seen_epoch = _parse_epoch(row["last_seen_utc"])
        age_sec = max(0, int(now_epoch - seen_epoch)) if seen_epoch > 0 else 999999
        online = age_sec <= self.offline_after_sec
        wheels = json.loads(row["wheels_json"] or "[]")
        own = next((w for w in wheels if w["w"] == row["hottest_wheel"]), {})
        reason = _reason_shown(row["alarm_reason"], own)
        low_vbus = row["last_vbus"] is not None and float(row["last_vbus"]) < 4.6
        sev = int(row["severity"])
        moving_red = bool(row["moving_with_red"])

        # Priority order: moving_with_red > RED > YELLOW > online GREEN > offline
        if moving_red:
            priority = 0
            status_code = "moving_red"
        elif sev >= 3:
            priority = 1
            status_code = "red"
        elif sev == 2:
            priority = 2
            status_code = "yellow"
        elif not online:
            priority = 4
            status_code = "offline"
        else:
            priority = 3
            status_code = "ok"

        return {
            "dev_id": row["dev_id"],
            "fleet_name": row["fleet_name"],
            "label": row["label"],
            "driver_phone": row["driver_phone"] or "",
            "fw": row["fw_version"],
            "tractor": row["tractor_id"] or row["dev_id"],
            "trailer": row["trailer_id"],
            "last_seen_utc": row["last_seen_utc"],
            "last_rec_utc": row["last_rec_utc"],
            "age_sec": age_sec,
            "online": online,
            "lat": row["last_lat"],
            "lon": row["last_lon"],
            "kmh": row["last_kmh"],
            "vbus": row["last_vbus"],
            "low_vbus": low_vbus,
            "severity": sev,
            "moving_with_red": moving_red,
            "status_code": status_code,
            "priority": priority,
            "max_temp_c": row["max_temp_c"],
            "max_delta_c": row["max_delta_c"],
            "hottest_wheel": row["hottest_wheel"],
            "hottest_wheel_uk": format_wheel_uk(row["hottest_wheel"]),
            "reason": reason,
            "reason_uk": translate_reason_uk(reason),
            "muted": bool(row["muted"]),
            "wheels": wheels,
            "total_records": row["total_records"],
        }

    def get_fleet_overview(self) -> Dict[str, Any]:
        now_epoch = datetime.now(timezone.utc).timestamp()
        with self._lock:
            # A deleted truck cannot report any more: its last red alarm would ask to stop it forever
            rows = self._conn.execute(
                DEVICE_WITH_PHONE_SQL + " WHERE d.dev_id NOT IN (SELECT dev_id FROM deleted_devices)"
            ).fetchall()
            unreviewed_alerts = self._conn.execute(
                "SELECT COUNT(*) AS c FROM alerts WHERE severity >= 2 AND mechanic_label = 'unreviewed'"
            ).fetchone()["c"]
            labeled_alerts = self._conn.execute(
                "SELECT COUNT(*) AS c FROM alerts WHERE mechanic_label != 'unreviewed'"
            ).fetchone()["c"]
            registered_devices = self._conn.execute(
                "SELECT COUNT(*) AS c FROM device_keys WHERE enabled = 1"
            ).fetchone()["c"]

        vehicles = [self._serialize_device(r, now_epoch) for r in rows]
        vehicles.sort(key=lambda v: (v["priority"], -(v["max_temp_c"] or -999.0), v["tractor"]))

        counts = {"red": 0, "yellow": 0, "ok": 0, "offline": 0, "total": len(vehicles)}
        for v in vehicles:
            if v["status_code"] in ("red", "moving_red"):
                counts["red"] += 1
            elif v["status_code"] == "yellow":
                counts["yellow"] += 1
            elif v["status_code"] == "offline":
                counts["offline"] += 1
            else:
                counts["ok"] += 1

        return {
            "generated_utc": _utc_now_iso(),
            "counts": counts,
            "unreviewed_alerts": int(unreviewed_alerts),
            "labeled_alerts": int(labeled_alerts),
            "registered_devices": int(registered_devices),
            "vehicles": vehicles,
        }

    def _history_rows(self, dev_id: str, cutoff_iso: str, limit: int) -> List[sqlite3.Row]:
        """At most `limit` records that cover the whole period, oldest first.

        A cab sends a record every minute, so a day does not fit into the chart. The period is cut into
        equal slots and each slot gives its hottest record: a short peak must not disappear.
        """
        where = "FROM telemetry_records WHERE dev_id = ? AND unbound = 0 AND ts_utc >= ?"
        args = (dev_id, cutoff_iso)
        span = self._read_conn.execute(
            f"SELECT COUNT(*) AS n, julianday(MIN(ts_utc)) AS first, julianday(MAX(ts_utc)) AS last {where}", args
        ).fetchone()
        if span["n"] <= limit:
            return self._read_conn.execute(f"SELECT * {where} ORDER BY ts_utc, id", args).fetchall()
        rows = self._read_conn.execute(
            f"SELECT *, MAX((alarm_id > 0) * severity * 1000 + COALESCE(max_temp_c, -999) + max_delta_c) FROM (SELECT *,"
            f" (ROW_NUMBER() OVER (ORDER BY ts_utc, id) - 1) * ? / ? AS slot {where}) GROUP BY slot ORDER BY ts_utc, id",
            (limit - 1, span["n"], *args),
        ).fetchall()
        newest = self._read_conn.execute(f"SELECT * {where} ORDER BY ts_utc DESC, id DESC LIMIT 1", args).fetchone()
        return ([r for r in rows if r["id"] != newest["id"]] + [newest])[-limit:]

    def get_vehicle_detail(
        self, dev_id: str, history_limit: int = 120, hours: int = 0
    ) -> Optional[Dict[str, Any]]:
        now_dt = datetime.now(timezone.utc)
        now_epoch = now_dt.timestamp()
        cutoff_iso = (
            (now_dt - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ") if hours > 0 else ""
        )
        with self._read_lock:
            hist_rows = self._history_rows(dev_id, cutoff_iso, history_limit)
        with self._lock:
            dev_row = self._conn.execute(
                DEVICE_WITH_PHONE_SQL + " WHERE d.dev_id = ?", (dev_id,)
            ).fetchone()
            if dev_row is None:
                return None

            hitch_rows = self._conn.execute(
                """
                SELECT id, tractor_id, trailer_id, from_utc, to_utc
                FROM hitch_history
                WHERE dev_id = ?
                ORDER BY id DESC
                LIMIT 20
                """,
                (dev_id,),
            ).fetchall()

            alert_rows = self._conn.execute(
                ALERT_WITH_WHEELS_SQL + " WHERE a.dev_id = ? ORDER BY a.id DESC LIMIT 30",
                (dev_id,),
            ).fetchall()

        history = []
        for r in hist_rows:
            history.append(
                {
                    "rec_id": r["rec_id"],
                    "ts_utc": r["ts_utc"],
                    "type": r["rec_type"],
                    "lat": r["lat"],
                    "lon": r["lon"],
                    "kmh": r["kmh"],
                    "vbus": r["vbus"],
                    "severity": r["severity"],
                    "max_temp_c": r["max_temp_c"],
                    "max_delta_c": r["max_delta_c"],
                    "hottest_wheel": r["hottest_wheel"],
                    "wheels": json.loads(r["wheels_json"] or "[]"),
                }
            )

        hitches = [
            {
                "id": r["id"],
                "tractor": r["tractor_id"],
                "trailer": r["trailer_id"],
                "from_utc": r["from_utc"],
                "to_utc": r["to_utc"],
            }
            for r in hitch_rows
        ]

        return {
            "vehicle": self._serialize_device(dev_row, now_epoch),
            "history": history,
            "hitch_history": hitches,
            "alerts": [self._serialize_alert(a) for a in alert_rows],
        }

    def list_alerts(self, limit: int = 80, only_unreviewed: bool = False) -> List[Dict[str, Any]]:
        where = " WHERE a.severity >= 2 AND a.mechanic_label = 'unreviewed'" if only_unreviewed else ""
        with self._lock:
            rows = self._conn.execute(
                ALERT_WITH_WHEELS_SQL + where + " ORDER BY a.id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._serialize_alert(r) for r in rows]

    def set_alert_label(
        self,
        alert_id: int,
        label: str,
        *,
        note: str = "",
        labeled_by: str = "dispatcher",
    ) -> Optional[Dict[str, Any]]:
        if label not in VALID_MECHANIC_LABELS:
            raise ValueError(f"Unsupported mechanic label: {label!r}")
        now_utc = _utc_now_iso()
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(
                """
                UPDATE alerts
                SET mechanic_label = ?, mechanic_note = ?, labeled_by = ?, labeled_utc = ?
                WHERE id = ?
                """,
                (label, note[:240], labeled_by[:64], now_utc, alert_id),
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return None
            row = cur.execute(ALERT_WITH_WHEELS_SQL + " WHERE a.id = ?", (alert_id,)).fetchone()
            return self._serialize_alert(row) if row is not None else None
