"""Everything that changes the fleet: records and registry of cabs, answers of mechanics, firmware."""

import hashlib
import hmac
import json
import re
import secrets
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    ARRAY,
    BigInteger,
    and_,
    case,
    cast,
    delete,
    exists,
    func,
    or_,
    select,
    true,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager, joinedload

from app.fleet import events
from app.fleet.auth import sha256
from app.fleet.models import Cab, CabAlert, CabHitch, CabRecord, Firmware
from app.fleet.packets import DEV_ID_RE, FIRST_ID_RE, UNKNOWN_TRAILER, IngestBatch, IngestRecord, is_first
from app.fleet.views import OFFLINE_AFTER, is_heard, is_named, knows_trailer, shown_reason
from app.fleet.words import LABELS

ALERT_TYPES = frozenset({"alarm", "moving_with_red", "module_lost", "trailer_changed"})
MAX_FIRMWARE = 3 * 1024 * 1024  # a slot in partitions_cab_screen_8mb.csv, the cab ignores a larger one
ESP32_IMAGE = 0xE9  # the first byte of every image that esptool makes
VERSION_RE = re.compile(r"v?(\d{1,3})\.(\d{1,3})\.(\d{1,3})")
SIMULATOR = "Симулятор"
NO_PICTURE = {
    "measured_at": None, "kmh": None, "vbus": None, "severity": 0, "max_temp": None, "max_delta": 0.0,
    "hottest_wheel": "", "reason": "NORMAL", "wheels": [],
}  # fmt: skip
NOTHING_MEASURED = NO_PICTURE | {
    "seen_at": None, "tractor": "", "trailer": "", "lat": None, "lon": None, "moving_with_red": False,
    "muted": False, "total_records": 0,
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
        {
            "w": w.code,
            "c": w.temp_c,
            "vib": w.vib_level,
            "sev": w.sev,
            "open": w.sensor_open,
            "silent": w.silent,
        }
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
            marked = replace(record, rec_id=f"{record.rec_id}_{mark}")
            await _take(session, cab, marked, now, telegram)
        return

    cab.total_records += 1
    severity_before = cab.severity
    tractor, trailer = _names(cab, record, wheels)
    # The cab also sends old records from its queue: they must not replace the live state.
    # A record about another truck's trailer says nothing about this one.
    late = cab.measured_at is not None and record.measured_at < cab.measured_at
    if NUMBERED_RE.fullmatch(record.rec_id):
        # A cab numbers its records in order, but its clock can be missing or wrong.
        later = cab.measured_at is None or (not record.undated and record.measured_at > cab.measured_at)
        late = await _has_newer(session, cab.dev_id, record, same_start=later)
    live = not record.unbound and not late
    if live and _says_nothing(cab, record):
        await _forget(session, cab, now)
    elif live:
        # An unknown trailer that gets its name is still the same one.
        another = cab.trailer not in (trailer, UNKNOWN_TRAILER)
        trailer_left = another or not trailer or record.rec_type == "trailer_changed"
        red_goes_on = await _red_goes_on(session, cab, record, trailer_left)
        await _note_hitch(session, cab, record, wheels, tractor, trailer)
        if trailer_left:  # the notes about its sensors leave with it
            cab.wheels = [wheel for wheel in cab.wheels if wheel["w"][0] == "T"]
        cab.tractor, cab.trailer = tractor, trailer
        # The driver can choose a trailer before anything is measured.
        if cab.measured_at or record.wheels or record.rec_type != "trailer_changed":
            _update_state(cab, record, wheels, (lat, lon), red_goes_on)
    elif not record.unbound and await _gives_first_name(session, cab, record, wheels):
        await _note_hitch(session, cab, record, wheels, tractor, trailer)
        cab.trailer = trailer

    # The cab repeats "state" every minute, so only a change for the worse is news, and a broken sensor once.
    worse = record.rec_type == "state" and record.severity >= 2 and record.severity > severity_before
    if worse and late and not record.unbound:
        worse = record.severity > await _severity_around(session, cab.dev_id, record_id, record)
    broken = _untold_sensors(cab, record) if live else []
    if record.rec_type not in ALERT_TYPES and not worse and not broken:
        return
    if late and not knows_trailer(record.trailer, record.rec_type, wheels):
        trailer = await _trailer_at(session, cab.dev_id, record.measured_at)
    own_wheel_unknown = record.wheel in ("", "OK") and not record.unbound
    alert = CabAlert(
        dev_id=cab.dev_id,
        record=await session.get(CabRecord, record_id),
        fleet_name=cab.fleet_name,
        tractor=tractor,
        trailer=trailer,
        severity=_alert_severity(record),
        wheel=record.hottest_wheel if own_wheel_unknown else record.wheel,
        label="unreviewed",
    )
    if record.rec_type == "state" and (not worse or (alert.severity == 2 and _has_broken_sensor(alert))):
        news = await _unreported(session, alert, broken if live else [alert.wheel])
        if live:  # a record makes one alarm, so the next broken sensor waits for the next record
            cab.wheels = _with_notes(cab.wheels, set(broken) - set(news[1:]))
        if not news:
            return
        alert.wheel, alert.severity = news[0], 2
    if (alert.severity >= 2 or record.rec_type == "trailer_changed") and not cab.simulated:
        alert.message = "queued" if telegram else "dry_run"
    session.add(alert)
    await session.flush()  # keeps the order of the journal the same as in the batch


async def _has_newer(session: AsyncSession, dev_id: str, record: IngestRecord, *, same_start: bool) -> bool:
    """By the number: ids of a cab are <start>-<number>.

    A lower start with a later time is a cab whose memory was erased, so then only the same start counts, and
    the last start that the server has heard of, for what was measured before it: such a record has waited in
    the queue of the cab.
    """
    recent = CabRecord.measured_at > record.measured_at - timedelta(days=1)
    last_start = select(func.max(CabRecord.id)).where(
        CabRecord.dev_id == dev_id, recent, CabRecord.rec_id.regexp_match(FIRST_ID_RE.pattern)
    )
    own_start = CabRecord.rec_id.startswith(record.rec_id.split("-")[0] + "-")
    began_later = and_(
        CabRecord.id == last_start.scalar_subquery(), CabRecord.measured_at >= record.measured_at
    )
    return await session.scalar(
        select(
            exists().where(
                CabRecord.dev_id == dev_id,
                recent,
                ~CabRecord.unbound,
                NUMBER > [int(part) for part in record.rec_id.split("-")],
                or_(own_start, began_later) if same_start else true(),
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


def _alert_severity(record: IngestRecord) -> int:
    """How bad the news is. Another wheel of the record can be worse than the one that it names."""
    if record.rec_type == "trailer_changed":
        return 0
    if record.rec_type == "module_lost":
        return 2
    if record.rec_type != "alarm":
        return record.severity
    # An alarm of another truck comes with our own wheels.
    named = [] if record.unbound else [w.sev for w in record.wheels if w.code == record.wheel and w.sev >= 2]
    return record.alarm_sev or max(named, default=record.severity)


def _untold_sensors(cab: Cab, record: IngestRecord) -> list[str]:
    """Broken sensors that are not in the journal yet. A wheel in alarm waits until its alarm is over."""
    if record.rec_type != "state":
        return []
    told = _told(cab.wheels) | {record.wheel}
    return [w.code for w in record.wheels if w.sensor_open and w.sev < 3 and w.code not in told]


def _told(wheels: list[dict]) -> set[str]:
    return {wheel["w"] for wheel in wheels if wheel.get("told")}


def _with_notes(wheels: list[dict], told: set[str]) -> list[dict]:
    """Notes in the live state whose broken sensor is in the journal: an answered alarm must not come back.

    A note stays until the sensor works again, also while its module is silent. The panel does not see it.
    """
    silent = told - {wheel["w"] for wheel in wheels}
    noted = [wheel | {"told": True} if wheel["w"] in told else wheel for wheel in wheels]
    return noted + [{"w": code, "told": True} for code in sorted(silent)]


def _says_nothing(cab: Cab, record: IngestRecord) -> bool:
    """The cab has just started or has not heard a module yet: it makes up their names and knows no speed."""
    if record.wheels:
        return False
    waiting = cab.measured_at is None and record.rec_type == "state" and not record.alarm_id
    return waiting or is_first(record.rec_id, record.rec_type)


async def _forget(session: AsyncSession, cab: Cab, now: datetime) -> None:
    """The cab has started again, so nobody knows the speed, and after a long silence the temperatures either.

    An alarm stays until a measurement says that it is over.
    """
    cab.kmh = None
    # Not `seen_at`: an alarm of another truck renews it too.
    measured = select(CabRecord.received_at).where(
        CabRecord.dev_id == cab.dev_id, CabRecord.measured_at == cab.measured_at, ~CabRecord.unbound
    )
    received_at = await session.scalar(measured.order_by(CabRecord.id.desc()).limit(1))
    if cab.severity < 2 and received_at is not None and now - received_at > OFFLINE_AFTER:
        told = _told(cab.wheels)
        for name, value in NO_PICTURE.items():
            setattr(cab, name, value)
        cab.wheels = _with_notes([], told)


def _names(cab: Cab, record: IngestRecord, wheels: list[dict]) -> tuple[str, str]:
    """The tractor and the trailer that the server believes: a new name counts only with data of that unit."""
    tractor = record.tractor if is_heard(wheels, "T") else ""
    trailer = record.trailer
    if not knows_trailer(trailer, record.rec_type, wheels):
        trailer = cab.trailer or UNKNOWN_TRAILER
    return tractor or cab.tractor, trailer


async def _trailer_at(session: AsyncSession, dev_id: str, moment: datetime) -> str:
    """From the journal: a record from the queue can be older than the trailer of today."""
    hitched = select(CabHitch.trailer).where(
        CabHitch.dev_id == dev_id,
        CabHitch.since <= moment,
        or_(CabHitch.until.is_(None), CabHitch.until > moment),
    )
    return await session.scalar(hitched.order_by(CabHitch.id.desc()).limit(1)) or UNKNOWN_TRAILER


async def _gives_first_name(
    session: AsyncSession, cab: Cab, record: IngestRecord, wheels: list[dict]
) -> bool:
    """On the first trip the trailer can fall silent before there is a signal: only the queue has its name."""
    if cab.trailer != UNKNOWN_TRAILER or not is_heard(wheels, "P"):
        return False
    hitched = select(CabHitch.id).where(
        CabHitch.dev_id == cab.dev_id, or_(CabHitch.until.is_(None), CabHitch.until > record.measured_at)
    )
    return await session.scalar(hitched.limit(1)) is None


async def _note_hitch(
    session: AsyncSession, cab: Cab, record: IngestRecord, wheels: list[dict], tractor: str, trailer: str
) -> None:
    now_hitched = update(CabHitch).where(CabHitch.dev_id == cab.dev_id, CabHitch.until.is_(None))
    if record.rec_type != "trailer_changed" and trailer == cab.trailer and cab.tractor in ("", tractor):
        if tractor != cab.tractor:  # it was silent until now, the trailer is the same
            await session.execute(now_hitched.values(tractor=tractor))
        return
    await session.execute(now_hitched.values(until=record.measured_at))
    # A trailer that has not been heard yet gets into the journal later, together with its name.
    if trailer and (trailer != UNKNOWN_TRAILER or knows_trailer(trailer, record.rec_type, wheels)):
        session.add(CabHitch(dev_id=cab.dev_id, tractor=tractor, trailer=trailer, since=record.measured_at))
        await session.flush()


def _measured(record: IngestRecord) -> dict[str, int]:
    """The wheels with fresh data. 1 is a wheel of a module that has been silent for some seconds."""
    return {wheel.code: wheel.sev for wheel in record.wheels if wheel.sev not in (-1, 1)}


async def _red_goes_on(session: AsyncSession, cab: Cab, record: IngestRecord, trailer_left: bool) -> bool:
    """Whether the red alarm of the truck goes on beside the milder news of this record.

    While its module is silent, the cab says whether it still shows the alarm. A cab that has started again
    does not remember it: then the wheel has to be measured, or a person has to answer the alarm.
    """
    if cab.severity < 3 or _alert_severity(record) >= 3:
        return False
    measured, unit = _measured(record), cab.hottest_wheel[:1]
    if any(code[0] == unit for code in measured):
        return measured.get(cab.hottest_wheel) == 3
    if unit == "P" and trailer_left:
        return False
    newest = (
        select(CabAlert.label, CabRecord.rec_id, CabRecord.measured_at)
        .join(CabAlert.record)
        .where(
            CabAlert.dev_id == cab.dev_id,
            CabAlert.wheel == cab.hottest_wheel,
            CabAlert.severity >= 3,
            ~CabRecord.unbound,
        )
        .order_by(CabAlert.id.desc())
        .limit(1)
    )
    alarm = (await session.execute(newest)).first()
    if alarm is not None and alarm.rec_id.split("-")[0] != record.rec_id.split("-")[0]:
        if alarm.label != "unreviewed":
            return False
        return not await _has_ended(session, cab, alarm.rec_id, alarm.measured_at)
    # An "alarm" is about a wheel of its own. A lost module comes with the alarm that the driver sees (0 is
    # none), and after his answer that one is yellow (2).
    lost = record.rec_type == "module_lost" and record.alarm_id != 0 and record.alarm_sev != 2
    return lost or record.rec_type == "alarm"


async def _has_ended(session: AsyncSession, cab: Cab, rec_id: str, measured_at: datetime) -> bool:
    """Whether the cab ended an alarm before it started again. The state that says so can come later."""
    if not NUMBERED_RE.fullmatch(rec_id):
        return False
    return await session.scalar(
        select(
            exists().where(
                CabRecord.dev_id == cab.dev_id,
                CabRecord.measured_at > measured_at - timedelta(days=1),
                CabRecord.rec_id.startswith(rec_id.split("-")[0] + "-"),
                NUMBER > [int(part) for part in rec_id.split("-")],
                CabRecord.type == "state",
                ~CabRecord.unbound,
                CabRecord.severity < 3,
                or_(CabRecord.alarm_id == 0, CabRecord.wheel != cab.hottest_wheel),
            )
        )
    )


def _update_state(
    cab: Cab,
    record: IngestRecord,
    wheels: list[dict],
    place: tuple[float | None, float | None],
    red_goes_on: bool,
) -> None:
    cab.measured_at = record.measured_at
    cab.kmh = record.kmh
    if place != (None, None):
        cab.lat, cab.lon = place
    if record.vbus is not None:
        cab.vbus = record.vbus
    # A wheel that is missing must not keep its old temperature.
    works = {wheel["w"] for wheel in wheels if wheel["sev"] not in (-1, 1) and not wheel["open"]}
    cab.wheels = _with_notes(wheels, _told(cab.wheels) - works)
    cab.max_temp, cab.max_delta = record.max_temp_c, record.max_delta_c
    if record.rec_type != "boot":
        cab.muted = record.muted
    if red_goes_on:
        return
    # The module with the alarm is silent, but the cab still shows the alarm (alarmId stays).
    held = bool(record.alarm_id) and record.wheel not in _measured(record)
    severity = max(record.severity, record.alarm_sev or 0)
    if held and not record.alarm_sev:  # an older firmware does not say how bad the alarm is now
        severity = max(severity, cab.severity, 2)
    cab.hottest_wheel = record.wheel if held else record.hottest_wheel
    if record.rec_type == "moving_with_red":
        cab.moving_with_red = True
    elif severity < 3:
        cab.moving_with_red = False
    if record.rec_type != "boot":
        cab.severity, cab.reason = severity, record.reason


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


def _has_broken_sensor(alert: CabAlert) -> bool:
    wheel = next((w for w in alert.record.wheels if w["w"] == alert.wheel), {})
    named = is_named(alert.record, alert.wheel)
    return shown_reason(alert.record.reason, wheel, named=named) == "SENSOR_WEAK_SIGNAL"


def _breakdown_of(alert: CabAlert) -> tuple:
    # A loose wire of the tractor stays the same one behind another trailer.
    trailer = alert.trailer if alert.wheel.startswith("P") else ""
    return alert.record.unbound, trailer, _has_broken_sensor(alert), alert.label


async def _unreported(session: AsyncSession, alert: CabAlert, broken: list[str]) -> list[str]:
    news = []
    for wheel in broken:
        alert.wheel = wheel
        if not await _is_reported(session, alert):
            news.append(wheel)
    return news


async def _is_reported(session: AsyncSession, alert: CabAlert) -> bool:
    """Whether another alarm about the same breakdown still waits for an answer.

    A loose contact breaks many times in one trip, and its records can come in any order.
    """
    measured_at = alert.record.measured_at
    near = (
        select(CabAlert)
        .join(CabAlert.record)
        .options(contains_eager(CabAlert.record))
        .where(
            CabAlert.dev_id == alert.dev_id,
            CabAlert.wheel == alert.wheel,
            CabAlert.severity >= 2,
            CabRecord.measured_at > measured_at - BREAKDOWN,
            CabRecord.measured_at < measured_at + BREAKDOWN,
        )
    )
    return any(_breakdown_of(item) == _breakdown_of(alert) for item in await session.scalars(near))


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
