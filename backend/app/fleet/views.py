"""What the panel shows, in the shape that its scripts (web/*.js) read."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import array
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.fleet.models import Cab, CabAlert, CabHitch, CabRecord, Firmware
from app.fleet.packets import is_first
from app.fleet.words import format_wheel_uk, translate_reason_uk

OFFLINE_AFTER = timedelta(minutes=30)
LOW_VBUS = 4.6
NEVER_SEEN = 999_999


def iso(moment: datetime | None) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if moment else ""


def _is_online(cab: Cab) -> bool:
    return cab.seen_at is not None and datetime.now(UTC) - cab.seen_at <= OFFLINE_AFTER


def is_named(record: CabRecord, wheel: str) -> bool:
    """Whether the alarm of a record is about this wheel. A broken sensor can be news beside another alarm."""
    return record.wheel in ("", "OK", wheel)


def shown_reason(reason: str, wheel: dict[str, Any], *, named: bool = True) -> str:
    """The cab only marks a broken temperature sensor in its records and gives no reason for it."""
    return "SENSOR_WEAK_SIGNAL" if wheel.get("open") and (reason == "NORMAL" or not named) else reason


def is_heard(wheels: list[dict[str, Any]], unit: str) -> bool:
    """Whether the tractor ("T") or the trailer ("P") sends data: firmware 3.0 also lists empty wheels."""
    return any(wheel["w"][0] == unit and (wheel["sev"] >= 0 or wheel.get("open")) for wheel in wheels)


def knows_trailer(trailer: str, rec_type: str, wheels: list[dict[str, Any]]) -> bool:
    """A cab makes up a name for a trailer that it has not heard yet, and that name looks like a real one.

    An empty name is not made up: the cab has no trailer.
    """
    return not trailer or rec_type == "trailer_changed" or is_heard(wheels, "P")


def vehicle(cab: Cab) -> dict[str, Any]:
    online = _is_online(cab)
    if cab.moving_with_red:
        priority, status = 0, "moving_red"
    elif cab.severity >= 3:
        priority, status = 1, "red"
    elif cab.severity == 2:
        priority, status = 2, "yellow"
    elif online:
        priority, status = 3, "ok"
    else:
        priority, status = 4, "offline"
    reason = shown_reason(cab.reason, next((w for w in cab.wheels if w["w"] == cab.hottest_wheel), {}))
    age = int((datetime.now(UTC) - cab.seen_at).total_seconds()) if cab.seen_at else NEVER_SEEN
    return {
        "dev_id": cab.dev_id,
        "fleet_name": cab.fleet_name,
        "label": cab.label,
        "driver_phone": cab.driver_phone,
        "fw": cab.fw,
        "tractor": cab.tractor or cab.dev_id,
        "trailer": cab.trailer,
        "last_seen_utc": iso(cab.seen_at),
        "last_rec_utc": iso(cab.measured_at),
        "age_sec": max(0, age),
        "online": online,
        "waiting": online and cab.measured_at is None,
        "lat": cab.lat,
        "lon": cab.lon,
        "kmh": cab.kmh,
        "vbus": cab.vbus,
        "low_vbus": cab.vbus is not None and cab.vbus < LOW_VBUS,
        "severity": cab.severity,
        "moving_with_red": cab.moving_with_red,
        "status_code": status,
        "priority": priority,
        "max_temp_c": cab.max_temp,
        "max_delta_c": cab.max_delta,
        "hottest_wheel": cab.hottest_wheel,
        "reason": reason,
        "reason_uk": translate_reason_uk(reason),
        "muted": cab.muted,
        # Without the notes of service.py about broken sensors
        "wheels": [
            {name: value for name, value in wheel.items() if name != "told"}
            for wheel in cab.wheels
            if "sev" in wheel
        ],
        "total_records": cab.total_records,
        "enabled": cab.enabled,
        "simulated": cab.simulated,
    }


def registered(cab: Cab) -> dict[str, Any]:
    return {
        "dev_id": cab.dev_id,
        "key_hint": cab.key_hint,
        "fleet_name": cab.fleet_name,
        "label": cab.label,
        "driver_phone": cab.driver_phone,
        "enabled": cab.enabled,
        "simulated": cab.simulated,
        "created_utc": iso(cab.created_at),
        "updated_utc": iso(cab.updated_at),
        "fw": cab.fw,
        "tractor": cab.tractor,
        "trailer": cab.trailer,
        "last_seen_utc": iso(cab.seen_at),
        "online": _is_online(cab),
        "total_records": cab.total_records,
        "severity": cab.severity,
    }


def alert(item: CabAlert) -> dict[str, Any]:
    record = item.record
    # An alarm of another truck nearby comes with the wheels of the truck that heard it.
    wheels = {} if record.unbound else {w["w"]: w for w in record.wheels}
    pair = item.wheel[:-1] + ("R" if item.wheel.endswith("L") else "L")
    named = is_named(record, item.wheel)
    reason = shown_reason(record.reason, wheels.get(item.wheel, {}), named=named)
    return {
        "id": item.id,
        "dev_id": item.dev_id,
        "rec_id": record.rec_id,
        "ts_utc": iso(record.measured_at),
        "received_utc": iso(record.received_at),
        "fleet_name": item.fleet_name,
        "tractor": item.tractor,
        "trailer": item.trailer,
        "unbound": record.unbound,
        "simulated": item.cab.simulated,
        "muted": record.muted,
        "type": record.type,
        "alarm_id": record.alarm_id if named else 0,
        "severity": item.severity,
        "wheel": item.wheel,
        "wheel_uk": format_wheel_uk(item.wheel),
        "reason": reason,
        "reason_uk": translate_reason_uk(reason),
        "max_temp_c": record.max_temp,
        "max_delta_c": record.max_delta,
        "wheel_c": wheels.get(item.wheel, {}).get("c"),
        "pair_c": wheels.get(pair, {}).get("c"),
        "kmh": record.kmh,
        "lat": record.lat,
        "lon": record.lon,
        "mechanic_label": item.label,
        "mechanic_note": item.note,
        "labeled_by": item.labeled_by,
        "labeled_utc": iso(item.labeled_at),
    }


def firmware(item: Firmware | None) -> dict[str, Any] | None:
    if item is None:
        return None
    return {
        "version": item.version,
        "size_bytes": item.size,
        "sha256": item.sha256,
        "sig": item.sig,
        "notes": item.notes,
        "is_active": item.active,
        "uploaded_utc": iso(item.uploaded_at),
        "download_count": item.downloads,
    }


def _alerts():
    known = joinedload(CabAlert.record), joinedload(CabAlert.cab)
    return select(CabAlert).options(*known).order_by(CabAlert.id.desc())


async def get_alerts(
    session: AsyncSession,
    limit: int,
    *,
    unreviewed: bool = False,
    reviewed: bool = False,
    dev_id: str | None = None,
) -> list[CabAlert]:
    query = _alerts().limit(limit)
    if unreviewed:
        query = query.where(CabAlert.severity >= 2, CabAlert.label == "unreviewed")
    if reviewed:
        query = query.where(CabAlert.label != "unreviewed")
    if dev_id is not None:
        query = query.where(CabAlert.dev_id == dev_id)
    return list(await session.scalars(query))


async def get_messages(session: AsyncSession) -> list[CabAlert]:
    """Alarms that went to the Telegram chat, the newest first."""
    return list(await session.scalars(_alerts().where(CabAlert.message.is_not(None)).limit(10)))


async def get_cabs(session: AsyncSession) -> list[dict[str, Any]]:
    query = select(Cab).where(Cab.deleted_at.is_(None)).order_by(Cab.enabled.desc(), Cab.dev_id)
    return [registered(cab) for cab in await session.scalars(query)]


async def get_fleet(session: AsyncSession) -> dict[str, Any]:
    # A deleted truck cannot report any more: its last red alarm would ask to stop it for ever.
    # Ordered, because every update moves a row in the table and equal trucks would change places.
    cabs = list(await session.scalars(select(Cab).where(Cab.deleted_at.is_(None)).order_by(Cab.dev_id)))
    vehicles = [vehicle(cab) for cab in cabs if cab.seen_at]
    vehicles.sort(key=lambda v: (v["priority"], -(v["max_temp_c"] or -999.0), v["tractor"]))
    states = [v["status_code"] for v in vehicles]
    unreviewed = CabAlert.label == "unreviewed"
    counts = await session.execute(
        select(
            func.count().filter(unreviewed, CabAlert.severity >= 2),
            func.count().filter(~unreviewed, ~Cab.simulated),  # as many as the export gives
        )
        .select_from(CabAlert)
        .join(CabAlert.cab)
    )
    waiting, labeled = counts.one()
    return {
        "generated_utc": iso(datetime.now(UTC)),
        "counts": {
            "red": states.count("red") + states.count("moving_red"),
            "yellow": states.count("yellow"),
            "ok": states.count("ok"),
            "offline": states.count("offline"),
            "total": len(vehicles),
        },
        "unreviewed_alerts": waiting,
        "labeled_alerts": labeled,
        "registered_devices": sum(cab.enabled for cab in cabs),
        "vehicles": vehicles,
    }


async def _history(session: AsyncSession, dev_id: str, since: datetime | None, limit: int) -> list[CabRecord]:
    """At most `limit` records that cover the whole period, oldest first.

    A cab sends a record every minute, so a day does not fit into the chart. The period is cut into
    equal slots and each slot gives its hottest record: a short peak must not disappear.
    """
    wanted = [CabRecord.dev_id == dev_id, ~CabRecord.unbound]
    if since:
        wanted.append(CabRecord.measured_at >= since)
    order = (CabRecord.measured_at, CabRecord.id)
    query = select(CabRecord).order_by(*order)
    total = await session.scalar(select(func.count()).select_from(CabRecord).where(*wanted))
    if total <= limit:
        return list(await session.scalars(query.where(*wanted)))
    place = func.row_number().over(order_by=order) - 1
    alarm = case((CabRecord.alarm_id > 0, CabRecord.severity * 1000), else_=0)
    heat = alarm + func.coalesce(CabRecord.max_temp, -999) + CabRecord.max_delta
    points = select(CabRecord.id, place.label("place"), heat.label("heat")).where(*wanted).subquery()
    # The greatest array belongs to the hottest record, of equal ones to the earliest. DISTINCT ON would
    # say it plainer, but it sorts the whole period once more.
    hottest = select(func.max(array([points.c.heat, -points.c.place, points.c.id]))).group_by(
        points.c.place * (limit - 1) // total
    )
    newest = (
        select(CabRecord.id)
        .where(*wanted)
        .order_by(CabRecord.measured_at.desc(), CabRecord.id.desc())
        .limit(1)
    )
    ids = {int(best[-1]) for best in await session.scalars(hottest)} | {await session.scalar(newest)}
    return list(await session.scalars(query.where(CabRecord.id.in_(ids))))[-limit:]


async def get_vehicle(session: AsyncSession, dev_id: str, hours: int, limit: int) -> dict[str, Any] | None:
    cab = await session.get(Cab, dev_id)
    if cab is None or cab.seen_at is None:
        return None
    since = datetime.now(UTC) - timedelta(hours=hours) if hours else None
    # The first record after power on has 0 km/h, but that does not mean that the truck stood.
    history = [
        record
        for record in await _history(session, dev_id, since, limit)
        if record.wheels or not is_first(record.rec_id, record.type)
    ]
    hitches = await session.scalars(
        select(CabHitch).where(CabHitch.dev_id == dev_id).order_by(CabHitch.id.desc()).limit(20)
    )
    return {
        "vehicle": vehicle(cab),
        "history": [
            {
                "rec_id": record.rec_id,
                "ts_utc": iso(record.measured_at),
                "type": record.type,
                "lat": record.lat,
                "lon": record.lon,
                "kmh": record.kmh,
                "vbus": record.vbus,
                "severity": record.severity,
                "max_temp_c": record.max_temp,
                "max_delta_c": record.max_delta,
                "hottest_wheel": record.hottest_wheel,
                "wheels": record.wheels,
            }
            for record in history
        ],
        "hitch_history": [
            {
                "id": hitch.id,
                "tractor": hitch.tractor,
                "trailer": hitch.trailer,
                "from_utc": iso(hitch.since),
                "to_utc": iso(hitch.until) or None,
            }
            for hitch in hitches
        ],
        "alerts": [alert(item) for item in await get_alerts(session, 30, dev_id=dev_id)],
    }
