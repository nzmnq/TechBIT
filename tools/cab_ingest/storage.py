"""Thread-safe SQLite WAL + JSONL storage engine for TechBIT cab_ingest.

Implements:
- Idempotent ingestion keyed by UNIQUE(dev_id, rec_id)
- Spec 9.4 raw JSON Lines archive (`ingest.jsonl`)
- Automatic hitch history tracking (`hitch_history`) on trailer changes
- Priority-sorted fleet "traffic light" overview
- Per-vehicle telemetry trend history & mechanic ML feedback labels
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

from .validator import (
    EVENT_TYPE_UK,
    IngestBatch,
    IngestRecord,
    LABEL_UK,
    VALID_MECHANIC_LABELS,
    format_wheel_uk,
    translate_reason_uk,
)


ALERT_TYPES = frozenset({"alarm", "moving_with_red", "module_lost", "trailer_changed"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_epoch(ts_utc: str) -> float:
    try:
        return datetime.fromisoformat(ts_utc.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


class FleetStorage:
    """SQLite (WAL) + JSONL repository with clean schema matching schema_postgres.sql."""

    def __init__(self, db_path: Path, jsonl_path: Path, offline_after_sec: int = 1800) -> None:
        self.db_path = db_path
        self.jsonl_path = jsonl_path
        self.offline_after_sec = offline_after_sec
        self._lock = threading.RLock()

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA foreign_keys=ON;")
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
                """
            )
            self._conn.commit()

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

        with self._lock:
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
                "SELECT tractor_id, trailer_id, severity FROM devices WHERE dev_id = ?",
                (batch.dev_id,),
            ).fetchone()
            cur_tractor = existing_dev["tractor_id"] if existing_dev else ""
            cur_trailer = existing_dev["trailer_id"] if existing_dev else ""
            cur_severity = int(existing_dev["severity"]) if existing_dev else 0

            accepted_raw_recs: List[Dict[str, Any]] = []
            raw_recs_list = raw_payload.get("recs", [])

            for idx, rec in enumerate(batch.records):
                wheels_json = json.dumps(
                    [
                        {"w": w.code, "c": w.temp_c, "vib": w.vib_level, "sev": w.sev}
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
                        unbound, alarm_id, wheel_code, reason,
                        severity, max_temp_c, max_delta_c, hottest_wheel, wheels_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    accepted_raw_recs.append(raw_recs_list[idx])

                # Track trailer hitch changes
                if (
                    not rec.unbound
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

                # Update live device snapshot (unbound alarms must NOT overwrite own truck's wheels)
                if not rec.unbound:
                    moving_red = 1 if rec.rec_type == "moving_with_red" else 0
                    cur.execute(
                        """
                        UPDATE devices SET
                            tractor_id      = CASE WHEN ? != '' THEN ? ELSE tractor_id END,
                            trailer_id      = ?,
                            last_rec_utc    = ?,
                            last_lat        = COALESCE(?, last_lat),
                            last_lon        = COALESCE(?, last_lon),
                            last_kmh        = COALESCE(?, last_kmh),
                            last_vbus       = COALESCE(?, last_vbus),
                            severity        = CASE WHEN ? = 'boot' THEN severity ELSE ? END,
                            moving_with_red = CASE
                                WHEN ? = 1 THEN 1
                                WHEN ? < 3 THEN 0
                                ELSE moving_with_red
                            END,
                            max_temp_c      = COALESCE(?, max_temp_c),
                            max_delta_c     = CASE WHEN ? != '[]' THEN ? ELSE max_delta_c END,
                            hottest_wheel   = CASE WHEN ? != '' THEN ? ELSE hottest_wheel END,
                            alarm_reason    = CASE WHEN ? = 'boot' THEN alarm_reason ELSE ? END,
                            wheels_json     = CASE WHEN ? != '[]' THEN ? ELSE wheels_json END,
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
                            rec.rec_type,
                            rec.severity,
                            moving_red,
                            rec.severity,
                            rec.max_temp_c,
                            wheels_json,
                            rec.max_delta_c,
                            rec.hottest_wheel,
                            rec.hottest_wheel,
                            rec.rec_type,
                            rec.reason,
                            wheels_json,
                            wheels_json,
                            batch.dev_id,
                        ),
                    )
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
                if not rec.unbound and rec.rec_type != "boot":
                    cur_severity = rec.severity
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
                            tractor_id, trailer_id, unbound, alert_type, alarm_id,
                            severity, wheel_code, reason, max_temp_c, max_delta_c,
                            kmh, lat, lon
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                            rec.rec_type,
                            rec.alarm_id,
                            alert_sev,
                            rec.wheel or rec.hottest_wheel,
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
                            "SELECT * FROM alerts WHERE id = ?",
                            (cur.lastrowid,),
                        ).fetchone()
                        if alert_row is not None:
                            new_alerts.append(self._serialize_alert(alert_row))

            self._conn.commit()

            # Spec 9.4: Append raw accepted records to JSON Lines archive
            if accepted_raw_recs:
                line = json.dumps(
                    {
                        "received_utc": received_utc,
                        "dev": batch.dev_id,
                        "fw": batch.fw,
                        "fleet": fleet_name,
                        "recs": accepted_raw_recs,
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                with self.jsonl_path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")

        return acked_ids, new_alerts, duplicates

    def _serialize_alert(self, row: sqlite3.Row) -> Dict[str, Any]:
        wheel = row["wheel_code"] or ""
        reason = row["reason"] or "NORMAL"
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
            "reason": row["alarm_reason"],
            "reason_uk": translate_reason_uk(row["alarm_reason"]),
            "wheels": wheels,
            "total_records": row["total_records"],
        }

    def get_fleet_overview(self) -> Dict[str, Any]:
        now_epoch = datetime.now(timezone.utc).timestamp()
        with self._lock:
            rows = self._conn.execute("SELECT * FROM devices").fetchall()
            unreviewed_alerts = self._conn.execute(
                "SELECT COUNT(*) AS c FROM alerts WHERE severity >= 2 AND mechanic_label = 'unreviewed'"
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
            "vehicles": vehicles,
        }

    def get_vehicle_detail(self, dev_id: str, history_limit: int = 48) -> Optional[Dict[str, Any]]:
        now_epoch = datetime.now(timezone.utc).timestamp()
        with self._lock:
            dev_row = self._conn.execute(
                "SELECT * FROM devices WHERE dev_id = ?", (dev_id,)
            ).fetchone()
            if dev_row is None:
                return None

            hist_rows = self._conn.execute(
                """
                SELECT rec_id, ts_utc, rec_type, kmh, vbus, severity,
                       max_temp_c, max_delta_c, hottest_wheel, wheels_json
                FROM telemetry_records
                WHERE dev_id = ? AND unbound = 0
                ORDER BY id DESC
                LIMIT ?
                """,
                (dev_id, history_limit),
            ).fetchall()

            hitch_rows = self._conn.execute(
                """
                SELECT id, tractor_id, trailer_id, from_utc, to_utc
                FROM hitch_history
                WHERE dev_id = ?
                ORDER BY id DESC
                LIMIT 15
                """,
                (dev_id,),
            ).fetchall()

            alert_rows = self._conn.execute(
                """
                SELECT * FROM alerts
                WHERE dev_id = ?
                ORDER BY id DESC
                LIMIT 25
                """,
                (dev_id,),
            ).fetchall()

        history = []
        for r in reversed(hist_rows):
            history.append(
                {
                    "rec_id": r["rec_id"],
                    "ts_utc": r["ts_utc"],
                    "type": r["rec_type"],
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
        with self._lock:
            if only_unreviewed:
                rows = self._conn.execute(
                    """
                    SELECT * FROM alerts
                    WHERE severity >= 2 AND mechanic_label = 'unreviewed'
                    ORDER BY id DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)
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
            row = cur.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
            return self._serialize_alert(row) if row is not None else None
