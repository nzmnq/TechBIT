"""Alarms with the answers of mechanics, for Excel and for training a model."""

import csv
import io
import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.fleet.models import Cab, CabAlert, CabRecord
from app.fleet.views import is_named, iso

MAX_ROWS = 50_000
FORMULA_RE = re.compile(r"^[\s]*[=+\-@\t\r]")
# A spreadsheet that splits at ";" ignores the quotes written for ",", so a cell can start inside a text.
INNER_FORMULA_RE = re.compile(r'[;\t\r\n][\s"]*(?=[=+\-@])')
# JSON may hold these characters as they are, but a terminal obeys some and others break a line in two.
ESCAPES = {code: f"\\u{code:04x}" for code in (*range(0x7F, 0xA0), 0x2028, 0x2029)}


async def get_rows(session: AsyncSession, *, labeled_only: bool) -> list[dict[str, Any]]:
    record = joinedload(CabAlert.record).defer(CabRecord.raw)  # the biggest column, and nobody asks for it
    query = select(CabAlert).options(record).order_by(CabAlert.id.desc()).limit(MAX_ROWS)
    query = query.join(CabAlert.cab).where(~Cab.simulated)  # a model must not learn from a model
    if labeled_only:
        query = query.where(CabAlert.label != "unreviewed")
    return [
        {
            "alert_id": alert.id,
            "dev_id": alert.dev_id,
            "rec_id": alert.record.rec_id,
            "ts_utc": iso(alert.record.measured_at),
            "fleet_name": alert.fleet_name,
            "tractor": alert.tractor,
            "trailer": alert.trailer,
            "unbound": alert.record.unbound,
            "alert_type": alert.record.type,
            "alarm_id": alert.record.alarm_id if is_named(alert.record, alert.wheel) else 0,
            "firmware_severity": alert.severity,
            "wheel_code": alert.wheel,
            "firmware_reason": alert.record.reason if is_named(alert.record, alert.wheel) else "NORMAL",
            "max_temp_c": alert.record.max_temp,
            "max_delta_c": alert.record.max_delta,
            "kmh": alert.record.kmh,
            "vbus": alert.record.vbus,
            "lat": alert.record.lat,
            "lon": alert.record.lon,
            "mechanic_label": alert.label,
            "mechanic_note": alert.note,
            "labeled_by": alert.labeled_by,
            "labeled_utc": iso(alert.labeled_at),
            "wheels": alert.record.wheels,
        }
        for alert in await session.scalars(query)
    ]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def to_jsonl(rows: list[dict[str, Any]]) -> bytes:
    return "".join(_json(row).translate(ESCAPES) + "\n" for row in rows).encode()


def _cell(value: Any) -> Any:
    """Text from people and cabs must not become a formula when the file is opened."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int | float):
        return value
    text = _json(value) if isinstance(value, list) else str(value)
    safe = INNER_FORMULA_RE.sub(r"\g<0>'", text)
    return "'" + safe if FORMULA_RE.match(text) else safe


COLUMNS = (
    "alert_id dev_id rec_id ts_utc fleet_name tractor trailer unbound alert_type alarm_id firmware_severity "
    "wheel_code firmware_reason max_temp_c max_delta_c kmh vbus lat lon mechanic_label mechanic_note "
    "labeled_by labeled_utc"
).split()


def to_csv(rows: list[dict[str, Any]]) -> bytes:
    file = io.StringIO()
    writer = csv.writer(file)
    writer.writerow([*COLUMNS, "wheels_json"])
    writer.writerows([_cell(row[name]) for name in (*COLUMNS, "wheels")] for row in rows)
    return file.getvalue().encode("utf-8-sig")  # Excel needs the mark at the start to see UTF-8
