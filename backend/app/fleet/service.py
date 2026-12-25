"""Everything that changes the fleet: records and registry of cabs, answers of mechanics, firmware."""

import hashlib
import hmac
import json
import re
import secrets
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from sqlalchemy import ARRAY, BigInteger, case, cast, delete, exists, func, or_, select, true, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.fleet import events
from app.fleet.auth import sha256
from app.fleet.models import Cab, CabAlert, CabHitch, CabRecord, Firmware
from app.fleet.packets import DEV_ID_RE, IngestBatch, IngestRecord
from app.fleet.views import shown_reason
from app.fleet.words import LABELS

ALERT_TYPES = frozenset({"alarm", "moving_with_red", "module_lost", "trailer_changed"})
MAX_FIRMWARE = 3 * 1024 * 1024  # a slot in partitions_cab_screen_8mb.csv, the cab ignores a larger one
ESP32_IMAGE = 0xE9  # the first byte of every image that esptool makes
VERSION_RE = re.compile(r"v?(\d{1,3})\.(\d{1,3})\.(\d{1,3})")
SIMULATOR = "Симулятор"
NOTHING_MEASURED = {
    "seen_at": None, "measured_at": None, "tractor": "", "trailer": "", "lat": None, "lon": None,
    "kmh": None, "vbus": None, "severity": 0, "moving_with_red": False, "max_temp": None, "max_delta": 0.0,
    "hottest_wheel": "", "reason": "NORMAL", "muted": False, "wheels": [], "total_records": 0,
}  # fmt: skip
NUMBERED_RE = re.compile(r"^[0-9]{1,10}-[0-9]{1,10}$")
# Two numbers of a record id, which PostgreSQL compares like (start, number)
NUMBER = case(
    (
        CabRecord.rec_id.regexp_match(NUMBERED_RE.pattern),
        cast(func.string_to_array(CabRecord.rec_id, "-"), ARRAY(BigInteger)),
    )
)
SIG_RE = re.compile(r"[0-9a-f]{128}")
# A Ukrainian number has exactly 9 digits after +380, so a missed or extra digit is caught.
PHONE_RE = re.compile(r"\+(?:380[0-9]{9}|(?!380)[1-9][0-9]{7,14})")
PHONE_SEPARATORS_RE = re.compile(
    r"[\s().\-\u00ad\u200b-\u200f\u2010-\u2015\u202a-\u202e\u2060-\u2069\u2212\ufeff]+"
)


class FleetError(Exception):
    """A refusal. The panel looks up its text in web/words.js."""

    def __init__(self, status: int, error: str) -> None:
        super().__init__(error)
        self.status = status


# Records from cabs


async def authenticate(session: AsyncSession, dev_id: str, key: str) -> Cab | None:
    if not DEV_ID_RE.match(dev_id):
        return None
    cab = await session.get(Cab, dev_id)
    if cab is None or not cab.enabled or cab.key_hash is None:
        return None
    return cab if hmac.compare_digest(cab.key_hash, sha256(key)) else None


async def take_batch(
    session: AsyncSession, cab: Cab, batch: IngestBatch, *, telegram: bool, clock: datetime | None = None
) -> list[str]:
    """Stores a batch and returns the ids that the cab may forget.

    The cab repeats a record until its id comes back, so a record that is already here is confirmed too.
    `clock` is the time on the made-up road of a simulator: its trips start in the past.
    """
    key_hash = cab.key_hash
    await session.refresh(cab, with_for_update=True)  # batches of one cab go one after another
    if not cab.enabled or cab.key_hash != key_hash:  # changed in the panel while this batch waited
        raise FleetError(401, "invalid_device_key")
    now = datetime.now(UTC)
    cab.seen_at = now
    cab.fw = batch.fw
    for record in batch.records:
        if record.undated and cab.simulated and clock is not None:
            record = replace(record, measured_at=min(clock, now))
        await _take(session, cab, record, now, telegram)
    await events.announce(session, events.FLEET)
    return [record.rec_id for record in batch.records]


async def _take(session: AsyncSession, cab: Cab, record: IngestRecord, now: datetime, telegram: bool) -> None:
    has_place = cab.places_erased_at is None or record.measured_at > cab.places_erased_at
    lat, lon = (record.lat, record.lon) if has_place else (None, None)
    wheels = [
        {"w": w.code, "c": w.temp_c, "vib": w.vib_level, "sev": w.sev, "open": w.sensor_open}
        for w in record.wheels
    ]
    record_id = await session.scalar(
        insert(CabRecord)
        .values(
            dev_id=cab.dev_id,
            rec_id=record.rec_id,
            measured_at=record.measured_at,
            received_at=now,
            type=record.rec_type,
            lat=lat,
            lon=lon,
            kmh=record.kmh,
            vbus=record.vbus,
            tractor=record.tractor,
            trailer=record.trailer,
            unbound=record.unbound,
            muted=record.muted,
            alarm_id=record.alarm_id,
            wheel=record.wheel,
            reason=record.reason,
            severity=record.severity,
            max_temp=record.max_temp_c,
            max_delta=record.max_delta_c,
            hottest_wheel=record.hottest_wheel,
            wheels=wheels,
            raw=record.raw,
        )
        .on_conflict_do_nothing()
        .returning(CabRecord.id)
    )
    if record_id is None:
        same = select(CabRecord.raw).where(CabRecord.dev_id == cab.dev_id, CabRecord.rec_id == record.rec_id)
        if NUMBERED_RE.fullmatch(record.rec_id) and await session.scalar(same) != record.raw:
            # Not a repeat: the memory of the cab was erased and it counts from 1-1 again.
            mark = sha256(json.dumps(record.raw, sort_keys=True))[:8]
            await _take(session, cab, replace(record, rec_id=f"{record.rec_id}_{mark}"), now, telegram)
        return

    cab.total_records += 1
    severity_before = cab.severity
    # The cab also sends old records from its queue: they must not replace the live state.
    # A record about another truck's trailer says nothing about this one.
    late = cab.measured_at is not None and record.measured_at < cab.measured_at
    if cab.measured_at is not None and NUMBERED_RE.fullmatch(record.rec_id):
        # A cab numbers its records in order, but its clock can be missing or wrong.
        later = not record.undated and record.measured_at > cab.measured_at
        late = await _has_newer(session, cab.dev_id, record, same_start=later)
    if not record.unbound and not late:
        await _note_hitch(session, cab, record)
        _update_state(cab, record, wheels, (lat, lon))

    # The cab repeats "state" every minute, so only a change for the worse is news.
    worse = record.rec_type == "state" and record.severity >= 2 and record.severity > severity_before
    if worse and late and not record.unbound:
        worse = record.severity > await _severity_around(session, cab.dev_id, record_id, record)
    if record.rec_type not in ALERT_TYPES and not worse:
        return
    severity = record.severity
    if record.rec_type == "module_lost":
        severity = max(severity, 2)
    elif record.rec_type == "trailer_changed":
        severity = 0
    message = None
    if (severity >= 2 or record.rec_type == "trailer_changed") and not cab.simulated:
        message = "queued" if telegram else "dry_run"
    own_wheel_unknown = record.wheel in ("", "OK") and not record.unbound
    session.add(
        CabAlert(
            dev_id=cab.dev_id,
            record_id=record_id,
            fleet_name=cab.fleet_name,
            tractor=record.tractor or cab.tractor,
            severity=severity,
            wheel=record.hottest_wheel if own_wheel_unknown else record.wheel,
            message=message,
        )
    )
    await session.flush()  # keeps the order of the journal the same as in the batch


async def _has_newer(session: AsyncSession, dev_id: str, record: IngestRecord, *, same_start: bool) -> bool:
    """By the number: ids of a cab are <start>-<number>.

    A lower start with a later time is a cab whose memory was erased, so then only the same start counts.
    """
    return await session.scalar(
        select(
            exists().where(
                CabRecord.dev_id == dev_id,
                CabRecord.measured_at > record.measured_at - timedelta(days=1),
                ~CabRecord.unbound,
                NUMBER > [int(part) for part in record.rec_id.split("-")],
                CabRecord.rec_id.startswith(record.rec_id.split("-")[0] + "-") if same_start else true(),
            )
        )
    )


async def _severity_around(session: AsyncSession, dev_id: str, record_id: int, record: IngestRecord) -> int:
    """The worse of the two records next to this one in time.

    After a time without signal the cab sends its states newest first. An hour of yellow that is already over
    would be an alarm for every minute if each state were compared only with the live one.
    """
    own = select(CabRecord.severity).where(
        CabRecord.dev_id == dev_id, CabRecord.id != record_id, ~CabRecord.unbound
    )
    place = tuple_(CabRecord.measured_at, CabRecord.id)
    here = tuple_(record.measured_at, record_id)
    if NUMBERED_RE.fullmatch(record.rec_id):  # the numbers are right also when the cab has no clock
        day = timedelta(days=1)
        own = own.where(CabRecord.measured_at.between(record.measured_at - day, record.measured_at + day))
        place, here = NUMBER, [int(part) for part in record.rec_id.split("-")]
    before = own.where(place < here).order_by(place.desc()).limit(1)
    after = own.where(place > here).order_by(place).limit(1)
    return max(await session.scalar(before) or 0, await session.scalar(after) or 0)


async def _note_hitch(session: AsyncSession, cab: Cab, record: IngestRecord) -> None:
    same = (record.tractor, record.trailer) == (cab.tractor, cab.trailer)
    if not record.tractor or (same and record.rec_type != "trailer_changed"):
        return
    await session.execute(
        update(CabHitch)
        .where(CabHitch.dev_id == cab.dev_id, CabHitch.until.is_(None))
        .values(until=record.measured_at)
    )
    if record.trailer:
        session.add(
            CabHitch(
                dev_id=cab.dev_id, tractor=record.tractor, trailer=record.trailer, since=record.measured_at
            )
        )
        await session.flush()


def _update_state(
    cab: Cab, record: IngestRecord, wheels: list[dict], place: tuple[float | None, float | None]
) -> None:
    # This firmware starts with a "state" record without wheels, number 1, and never sends "boot".
    # Such a record says nothing about the wheels, so the last known picture stays.
    boot = record.rec_type == "boot" or (not record.wheels and record.rec_id.endswith("-1"))
    # The module with the alarm is silent, but the cab still shows the alarm (alarmId stays).
    heard = {wheel.code for wheel in record.wheels if wheel.sev not in (-1, 1)}
    # An "alarm" names the wheel of its own module. A worse one of the other module may be silent.
    other = record.rec_type == "alarm" and cab.severity > record.severity
    other = other and not any(code[0] == cab.hottest_wheel[:1] for code in heard)
    held = bool(record.alarm_id) and (other or record.wheel not in heard)
    severity = max(record.severity, cab.severity, 2) if held else record.severity

    cab.measured_at = record.measured_at
    cab.tractor = record.tractor or cab.tractor
    cab.trailer = record.trailer
    cab.kmh = record.kmh
    if place != (None, None):
        cab.lat, cab.lon = place
    if record.vbus is not None:
        cab.vbus = record.vbus
    if record.rec_type == "moving_with_red":
        cab.moving_with_red = True
    elif severity < 3:
        cab.moving_with_red = False
    if not boot:
        cab.severity, cab.reason, cab.muted = severity, record.reason, record.muted
    # After any other record a wheel that is missing must not keep its old temperature.
    if not boot or record.wheels:
        cab.wheels, cab.max_temp, cab.max_delta = wheels, record.max_temp_c, record.max_delta_c
        if not other:
            cab.hottest_wheel = record.wheel if held else record.hottest_wheel


# Registry of cabs


def normalize_phone(raw: str) -> str:
    """Brings a phone typed by a person to "+380671234567". An empty text means "no phone".

    Accepts the usual Ukrainian ways to write it (067 123-45-67, 8 067 ..., 380 67 ..., 00380 ...)
    and any other country's number with a plus.
    """
    text = PHONE_SEPARATORS_RE.sub("", raw)
    if not text:
        return ""
    if re.fullmatch(r"0[0-9]{9}", text):  # before the 00 prefix: a code can start with 00 too
        text = "+38" + text
    elif text.startswith("00"):
        text = "+" + text[2:]
    elif re.fullmatch(r"80[0-9]{9}", text):
        text = "+3" + text
    elif re.fullmatch(r"380[0-9]{9}", text):
        text = "+" + text
    if not PHONE_RE.fullmatch(text):
        raise FleetError(400, "invalid_phone")
    return text


async def get_cab(session: AsyncSession, dev_id: str) -> Cab:
    """A cab from the registry, locked for a change."""
    cab = await session.get(Cab, dev_id, with_for_update=True)
    if cab is None or cab.deleted_at:
        raise FleetError(404, "device_not_found")
    return cab


def _give_key(cab: Cab, key: str | None = None) -> str:
    key = key or secrets.token_hex(16)
    cab.key_hash, cab.key_hint, cab.enabled = sha256(key), key[-4:], True
    cab.updated_at = datetime.now(UTC)
    return key


async def add_cab(
    session: AsyncSession, dev_id: str, fleet_name: str, label: str, phone: str, key: str | None = None
) -> tuple[Cab, str]:
    """Registers a cab and returns its key. A cab that was deleted comes back with its history."""
    if not DEV_ID_RE.match(dev_id):
        raise FleetError(400, "Invalid dev_id (use 3-24 chars: A-Z, 0-9, _, -)")
    phone = normalize_phone(phone)
    now = datetime.now(UTC)
    # Of two requests at the same moment one makes the row, the other waits for it here.
    await session.execute(
        insert(Cab)
        .values(dev_id=dev_id, key_hint="", fleet_name=fleet_name, deleted_at=now)
        .on_conflict_do_nothing()
    )
    cab = await session.get(Cab, dev_id, with_for_update=True)
    if cab.deleted_at is None:
        raise FleetError(400, f"Device '{dev_id}' already exists")
    cab.fleet_name, cab.label, cab.driver_phone = fleet_name, label, phone
    cab.deleted_at, cab.created_at, cab.simulated = None, now, False
    key = _give_key(cab, key)
    await events.announce(session, events.CABS)
    return cab, key


async def change_cab(
    session: AsyncSession,
    dev_id: str,
    *,
    fleet_name: str | None = None,
    label: str | None = None,
    enabled: bool | None = None,
    driver_phone: str | None = None,
) -> Cab:
    """None leaves the value as it is."""
    cab = await get_cab(session, dev_id)
    if driver_phone is not None:
        cab.driver_phone = normalize_phone(driver_phone)
    if label is not None:
        cab.label = label
    if enabled is not None:
        cab.enabled = enabled
    cab.fleet_name = fleet_name or cab.fleet_name
    cab.updated_at = datetime.now(UTC)
    await events.announce(session, events.CABS)
    return cab


async def rotate_key(session: AsyncSession, dev_id: str) -> tuple[Cab, str]:
    cab = await get_cab(session, dev_id)
    key = _give_key(cab)
    await events.announce(session, events.CABS)
    return cab, key


async def delete_cab(session: AsyncSession, dev_id: str) -> None:
    """The truck leaves the fleet together with its key and the driver's phone. Its history stays."""
    cab = await get_cab(session, dev_id)
    cab.deleted_at = datetime.now(UTC)
    cab.key_hash, cab.key_hint, cab.driver_phone = None, "", ""
    await events.announce(session, events.CABS)


async def add_simulator(session: AsyncSession, dev_id: str, key: str) -> None:
    """The made-up truck of tools/device_sim: its alarms never go to Telegram, its trips can be erased."""
    cab = await session.get(Cab, dev_id, with_for_update=True)
    if cab is not None and not cab.simulated:
        raise FleetError(409, "not_a_simulator")
    if cab is None or cab.deleted_at:
        cab, _ = await add_cab(session, dev_id, SIMULATOR, SIMULATOR, "", key)
        cab.simulated = True
    else:
        _give_key(cab, key)
        await events.announce(session, events.CABS)


async def erase_trip(session: AsyncSession, cab: Cab) -> int:
    """Everything that a simulator has sent. A real cab is refused. Returns the number of records."""
    await session.refresh(cab, with_for_update=True)
    if not cab.simulated:
        raise FleetError(403, "not_a_simulator")
    await session.execute(delete(CabAlert).where(CabAlert.dev_id == cab.dev_id))
    await session.execute(delete(CabHitch).where(CabHitch.dev_id == cab.dev_id))
    erased = await session.execute(delete(CabRecord).where(CabRecord.dev_id == cab.dev_id))
    for name, value in NOTHING_MEASURED.items():
        setattr(cab, name, value)
    await events.announce(session, events.FLEET)
    return erased.rowcount


async def erase_places(session: AsyncSession, dev_id: str) -> int:
    """Erases where one truck has been. Temperatures and alarms stay. Returns the number of records."""
    cab = await session.get(Cab, dev_id, with_for_update=True)
    if cab is None:
        raise FleetError(404, "device_not_found")
    cab.places_erased_at = datetime.now(UTC)
    cab.lat = cab.lon = None
    erased = await session.execute(
        update(CabRecord)
        .where(CabRecord.dev_id == dev_id, CabRecord.lat.is_not(None))
        .values(lat=None, lon=None)
    )
    await events.announce(session, events.CABS)
    return erased.rowcount


async def erase_old_places(session: AsyncSession, days: int) -> int:
    """Erases the places of all trucks that were measured or received more than `days` ago."""
    before = datetime.now(UTC) - timedelta(days=days)
    erased = await session.execute(
        update(CabRecord)
        .where(
            CabRecord.lat.is_not(None), or_(CabRecord.measured_at < before, CabRecord.received_at < before)
        )
        .values(lat=None, lon=None)
    )
    # Ends the locks: erase_places() takes the cab first and its records after it.
    await session.commit()
    # The live place can be older than the live state: without GNSS the cab sends no place.
    known = select(CabRecord.id).where(
        CabRecord.dev_id == Cab.dev_id, CabRecord.lat == Cab.lat, CabRecord.lon == Cab.lon
    )
    place = tuple_(Cab.dev_id, Cab.lat, Cab.lon)
    gone = await session.execute(
        select(Cab.dev_id, Cab.lat, Cab.lon).where(Cab.lat.is_not(None), ~known.exists())
    )
    # By value: a truck can get a new place meanwhile.
    await session.execute(
        update(Cab).where(place.in_([tuple(row) for row in gone])).values(lat=None, lon=None)
    )
    return erased.rowcount


# Journal of alarms


BREAKDOWN = timedelta(hours=12)


def _breakdown_of(alert: CabAlert) -> tuple:
    record, wheel = alert.record, next((w for w in alert.record.wheels if w["w"] == alert.wheel), {})
    broken_sensor = shown_reason(record.reason, wheel) == "SENSOR_WEAK_SIGNAL"
    return record.unbound, record.trailer, broken_sensor, alert.label


async def label_alert(
    session: AsyncSession, alert_id: int, label: str, *, note: str = "", actor: str
) -> CabAlert:
    """What a mechanic found on the wheel. "unreviewed" takes the answer back.

    One breakdown raises several alarms: a warning, a red one, "drove on". The mechanic looks at the wheel
    once, so all of them get the answer together. breakdowns() in web/words.js joins them by the same rule.
    """
    if label not in LABELS:
        raise FleetError(400, f"Unsupported mechanic label: {label!r}")
    asked = await session.get(CabAlert, alert_id)
    if asked is None:
        raise FleetError(404, "alert_not_found")
    query = (
        select(CabAlert)
        .options(joinedload(CabAlert.record), joinedload(CabAlert.cab))
        .where(CabAlert.dev_id == asked.dev_id, CabAlert.wheel == asked.wheel, CabAlert.severity >= 2)
        .order_by(CabAlert.id)
        .with_for_update(of=CabAlert)  # in the same order for everybody, so two answers cannot mix
        .execution_options(populate_existing=True)
    )
    near = {alert.id: alert for alert in await session.scalars(query)}
    alert = near.get(alert_id)
    if alert is None:  # calm news, for example another trailer, or erased meanwhile
        await session.refresh(asked, ["record", "cab"])
        together = [asked]
    else:
        same = [item for item in near.values() if _breakdown_of(item) == _breakdown_of(alert)]
        same.sort(key=lambda item: (item.record.measured_at, item.id))
        first = last = same.index(alert)
        while first and same[first].record.measured_at - same[first - 1].record.measured_at < BREAKDOWN:
            first -= 1
        while last + 1 < len(same) and (
            same[last + 1].record.measured_at - same[last].record.measured_at < BREAKDOWN
        ):
            last += 1
        together = same[first : last + 1]
    for item in together:
        item.label, item.note, item.labeled_by = label, note[:240], actor[:80]
        item.labeled_at = datetime.now(UTC)
    await events.announce(session, events.LABEL)
    return alert or asked


# Firmware


def parse_version(version: str) -> tuple[int, ...] | None:
    found = VERSION_RE.fullmatch(version.strip())
    return tuple(int(part) for part in found.groups()) if found else None


async def _one_at_a_time(session: AsyncSession) -> None:
    """Two changes of firmware at the same moment would break the rule that only one version is active."""
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext("cab_firmware"))))


async def save_firmware(
    session: AsyncSession, version: str, image: bytes, *, notes: str = "", sig: str = "", active: bool = False
) -> Firmware:
    """Stores an image. The same version again replaces the image together with its signature."""
    if parse_version(version) is None:
        raise FleetError(400, "Version must follow MAJOR.MINOR.PATCH (e.g. 3.1.0)")
    version = version.strip().removeprefix("v")
    if not image:
        raise FleetError(400, "Firmware file cannot be empty")
    if len(image) > MAX_FIRMWARE:
        raise FleetError(413, "payload_too_large")
    if image[0] != ESP32_IMAGE:
        raise FleetError(400, "This is not an ESP32 image")
    sig = sig.strip().lower()
    if sig and not SIG_RE.fullmatch(sig):
        raise FleetError(400, "Signature must be exactly 128 hex characters (the sig line from ota_sign.py)")
    await _one_at_a_time(session)
    firmware = await session.get(Firmware, version, with_for_update=True)
    if firmware is None:
        firmware = Firmware(version=version)
        session.add(firmware)
    firmware.image, firmware.size, firmware.sig = image, len(image), sig
    firmware.sha256 = hashlib.sha256(image).hexdigest()
    firmware.notes, firmware.uploaded_at = notes[:240], datetime.now(UTC)
    firmware.active = False  # another image under the same version: nobody has agreed to send it out yet
    await session.flush()
    if active:
        await offer_firmware(session, version)
    await events.announce(session, events.FIRMWARE)
    return firmware


async def active_firmware(session: AsyncSession) -> Firmware | None:
    return await session.scalar(select(Firmware).where(Firmware.active))


async def offer_firmware(session: AsyncSession, version: str | None) -> Firmware | None:
    """Cabs get this version from now on, or none."""
    await _one_at_a_time(session)
    chosen = None
    if version is not None:
        chosen = await session.get(Firmware, version.strip().removeprefix("v"))
        if chosen is None:
            raise FleetError(404, "ota_release_not_found")
    await session.execute(update(Firmware).where(Firmware.active).values(active=False))
    if chosen is not None:
        chosen.active = True
        await session.flush()
    await events.announce(session, events.FIRMWARE)
    return chosen


async def is_offered(session: AsyncSession, current: str) -> Firmware | None:
    """The active firmware if it is newer than what the cab has. An unknown version is left alone."""
    firmware = await active_firmware(session)
    installed = parse_version(current)
    if firmware is None or installed is None or parse_version(firmware.version) <= installed:
        return None
    return firmware
