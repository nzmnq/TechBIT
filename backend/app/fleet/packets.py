"""Reads what a cab screen sends to POST /api/ingest (firmware/lib/TechBitCabLogic/QueueCodec.cpp).

Strict only about what identifies the board and the record (`v`, `dev`, `recs`, `id`, `type`). A cab removes
a record from its queue only after an ack and sends the oldest alarm first, so a rejected record would hold
back every later alarm. Any other impossible value is dropped, `raw` keeps what the cab sent.
"""

import json
import math
import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

VALID_REC_TYPES = frozenset({"state", "alarm", "module_lost", "trailer_changed", "moving_with_red", "boot"})
DEV_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,24}\Z")  # Not "$", which lets a line break through at the end
REC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}\Z")
ASSET_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{0,16}$")
# Record-level wheel code also allows module-level "P0" / "T0" emitted by module_lost
RECORD_WHEEL_RE = re.compile(r"^(?:[TP][1-4]-[LR]|[TP]0|OK|)$")
# Individual wheel sample must be an actual wheel position (never "OK" or "P0")
SAMPLE_WHEEL_RE = re.compile(r"^[TP][1-4]-[LR]$")
REASON_RE = re.compile(r"^[A-Z0-9_]{1,40}$")
# A cab counts its records from 1 after every start. service.py adds a mark when its memory was erased
FIRST_ID_RE = re.compile(r"-1(?:_[0-9a-f]{8})?\Z")

# A batch has 6 levels. Something nested by the thousand would only use up the stack
MAX_JSON_DEPTH = 32

# "" would mean "no trailer", which is a different statement
UNKNOWN_TRAILER = "?"

# The only texts that QueueCodec.cpp copies into the JSON byte for byte as they came over the radio.
# The layout around them is fixed, and none of them is long enough to imitate it.
CAB_TEXTS_RE = re.compile(
    rb'("tractor":")(.{0,8}?)(","trailer":")(.{0,8}?)'
    rb'(","unbound":(?:true|false),"alarmId":\d{1,5},"wheel":")(.{0,8}?)(","reason":")',
    re.DOTALL,
)
CAB_TEXT_RE = re.compile(rb"[A-Za-z0-9_.-]*")


class ValidationError(ValueError):
    """The body cannot be read, or it does not say which cab and which record it is about."""


@dataclass(frozen=True)
class WheelSample:
    code: str
    temp_c: float | None  # None when sensor open / no data
    vib_level: int  # 0=norm, 1=elevated, 2=high
    sev: int  # -1=no_data, 0=green, 1=stale/shadow, 2=yellow, 3=red
    sensor_open: bool = False
    silent: bool = False  # The knock sensor is not heard, so `vib` says nothing


@dataclass(frozen=True)
class IngestRecord:
    rec_id: str
    measured_at: datetime
    undated: bool  # The cab did not know the time: `measured_at` is the time of receipt
    rec_type: str
    lat: float | None
    lon: float | None
    kmh: int | None
    vbus: float | None
    tractor: str
    trailer: str
    unbound: bool
    alarm_id: int
    alarm_sev: int | None  # Of the alarm named here: 2=yellow, 3=red. None: no alarm, or an older firmware
    wheel: str
    reason: str
    wheels: tuple[WheelSample, ...]
    max_temp_c: float | None
    max_delta_c: float
    hottest_wheel: str
    severity: int  # 0=green, 2=yellow, 3=red
    muted: bool  # A module of this truck only records its alarms (silent pilot)
    raw: dict[str, Any]  # As the cab sent it, without the place: that one is stored where it can be erased


@dataclass(frozen=True)
class IngestBatch:
    dev_id: str
    fw: str
    records: tuple[IngestRecord, ...]


def clean_ingest_body(raw: bytes) -> bytes:
    """Replaces radio texts that would break the JSON (quotes, control bytes) with "?".

    A body in any other layout, or with normal texts, comes back unchanged. Without this the
    whole body would be unreadable, together with the id that the cab waits for in the ack.
    """

    def fix(m: re.Match[bytes]) -> bytes:
        parts = list(m.groups())
        for i in (1, 3, 5):
            if not CAB_TEXT_RE.fullmatch(parts[i]):
                parts[i] = b"?"
        return b"".join(parts)

    return CAB_TEXTS_RE.sub(fix, raw)


def _parse_time(raw: Any, now: datetime) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        dt_utc = dt.astimezone(UTC)
        # Firmware emits 1970-01-01T00:00:00Z before first GNSS/AT+CCLK fix;
        # the caller then takes the time of receipt so that time-windowed charts stay accurate.
        # A date from the future would hide all later records from the live state.
        if dt_utc.year < 2020 or dt_utc > now + timedelta(minutes=5):
            return None
        return dt_utc.replace(microsecond=0)
    except (ValueError, OverflowError):
        return None


def read_json(body: bytes) -> Any:
    """Raises ValidationError("invalid_json") for a body that is not JSON or is nested too deeply."""
    try:
        value = json.loads(clean_ingest_body(body))
    except (ValueError, RecursionError):  # A plain ValueError: an integer with thousands of digits
        raise ValidationError("invalid_json") from None
    level = [value]
    for _ in range(MAX_JSON_DEPTH):
        level = [
            v
            for x in level
            if isinstance(x, (dict, list))
            for v in (x.values() if isinstance(x, dict) else x)
        ]
    if level:
        raise ValidationError("invalid_json")
    return value


def _storable(value: Any) -> Any:
    """Without what PostgreSQL cannot keep in JSON: NUL, halves of surrogate pairs and infinite numbers."""
    if isinstance(value, dict):
        return {_storable(key): _storable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_storable(item) for item in value]
    if isinstance(value, str):
        return value.encode("utf-8", "replace").decode().replace("\0", "?")
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _num(val: Any, lo: float, hi: float) -> float | None:
    """The number if it is physically possible, else None."""
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not (lo <= val <= hi):
        return None
    return float(val)


def _text(val: Any, pattern: re.Pattern[str], fallback: str) -> str:
    text = str(val).strip() if val is not None else ""
    return text if pattern.match(text) else fallback


def is_first(rec_id: str, rec_type: str) -> bool:
    """Whether the cab made this record right after power on, before it could hear any module.

    This firmware never sends "boot": it starts with a "state" that has the number 1.
    """
    return rec_type == "boot" or (rec_type == "state" and FIRST_ID_RE.search(rec_id) is not None)


def _normalize_raw_wheels(
    raw_parsed: list[tuple[str, float | None, int, int, bool, bool]],
    rec_type: str,
    reason: str,
    alarm_id: int,
) -> list[WheelSample]:
    """Normalizes both canonical Spec 9.3 sev (0..3) and CabState v3.0.0 WheelVisualState (0..6)."""
    has_visual_enum = any(sev >= 4 for _, _, _, sev, *_ in raw_parsed)
    if not has_visual_enum:
        # Detect healthy v3.0.0 boards sending WHL_OK=3 across calm state records
        max_raw_t = max((t for _, t, *_ in raw_parsed if t is not None), default=0.0)
        if (
            rec_type in ("state", "boot", "trailer_changed")
            and reason == "NORMAL"
            and alarm_id == 0
            and max_raw_t < 70.0
            and any(sev == 3 for _, _, _, sev, *_ in raw_parsed)
            # An open sensor with 3 is a real red alarm
            and not any(is_open and sev == 3 for _, _, _, sev, is_open, _ in raw_parsed)
        ):
            has_visual_enum = True

    out: list[WheelSample] = []
    if has_visual_enum:
        # Map CabState.h WheelVisualState:
        # 0=NO_SENSOR, 1=NO_DATA, 2=STALE, 3=OK, 4=WARN, 5=DANGER, 6=SENSOR_OPEN
        for code, temp_c, vib_i, vis, *_ in raw_parsed:
            if vis in (-1, 0, 1):  # -1: the board sent an unknown state
                out.append(WheelSample(code=code, temp_c=None, vib_level=0, sev=-1))
            elif vis == 2:
                out.append(WheelSample(code=code, temp_c=temp_c, vib_level=vib_i, sev=1))
            elif vis == 3:
                out.append(WheelSample(code=code, temp_c=temp_c, vib_level=vib_i, sev=0))
            elif vis == 4:
                out.append(WheelSample(code=code, temp_c=temp_c, vib_level=vib_i, sev=2))
            elif vis == 5:
                out.append(WheelSample(code=code, temp_c=temp_c, vib_level=vib_i, sev=3))
            else:  # 6 = WHL_SENSOR_OPEN
                out.append(WheelSample(code=code, temp_c=None, vib_level=vib_i, sev=2, sensor_open=True))
        return [replace(wheel, silent=raw[-1]) for wheel, raw in zip(out, raw_parsed, strict=True)]

    # Canonical Spec 9.3: 0=green, 1=shadow/stale, 2=yellow, 3=red. "open" marks a broken temperature sensor
    return [WheelSample(*wheel) for wheel in raw_parsed]


def _severity_of(wheel: WheelSample) -> int:
    """A broken sensor stays broken while its module is silent for some seconds."""
    return 2 if wheel.sensor_open and wheel.sev == 1 else wheel.sev


def _compute_wheel_metrics(
    wheels: list[WheelSample],
    rec_type: str,
    alarm_wheel: str,
    reason: str,
) -> tuple[float | None, float, str, int]:
    max_temp: float | None = None
    hottest = ""
    highest_sev = 0
    axle_temps: dict[str, list[float]] = {}

    for w in wheels:
        highest_sev = max(highest_sev, _severity_of(w))
        if w.temp_c is not None:
            if max_temp is None or w.temp_c > max_temp:
                max_temp = w.temp_c
                hottest = w.code
            axle_key = w.code[:2]  # e.g. T1, P3
            axle_temps.setdefault(axle_key, []).append(w.temp_c)

    max_delta = 0.0
    for temps in axle_temps.values():
        if len(temps) >= 2:
            d = abs(temps[0] - temps[1])
            if d > max_delta:
                max_delta = round(d, 1)

    # Both wheels of one axle are hot: the number that matters is how far the axle is above the others
    alarm_axle = alarm_wheel[:2]
    others = [t for k, ts in axle_temps.items() if k[0] == alarm_axle[:1] and k != alarm_axle for t in ts]
    if reason == "AXLE_TEMP_HIGH" and axle_temps.get(alarm_axle) and others:
        own = axle_temps[alarm_axle]
        max_delta = round(max(max_delta, sum(own) / len(own) - sum(others) / len(others)), 1)

    if rec_type == "moving_with_red":
        highest_sev = 3
    elif rec_type == "alarm" and highest_sev < 2:
        highest_sev = 3 if reason == "TEMP_CRITICAL_BRAKE" else 2
    elif rec_type == "module_lost" and highest_sev < 2:
        highest_sev = 2

    if highest_sev >= 2:
        # The cab raises no alarm for a broken sensor, so its record names no wheel
        worst = max(wheels, key=lambda w: (_severity_of(w), w.sev), default=None)
        if alarm_wheel and alarm_wheel != "OK":
            hottest = alarm_wheel
        elif worst is not None and _severity_of(worst) >= 2:
            hottest = worst.code

    return (
        round(max_temp, 1) if max_temp is not None else None,
        max_delta,
        hottest,
        highest_sev,
    )


def validate_ingest_batch(payload: Any) -> IngestBatch:
    """Validates a raw decoded JSON object and takes only the values that make sense."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object")

    version = payload.get("v", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version != 1:
        raise ValidationError(f"Unsupported protocol version: {version!r}")

    dev_id = payload.get("dev")
    if not isinstance(dev_id, str) or not DEV_ID_RE.match(dev_id):
        raise ValidationError("Invalid or missing 'dev' identifier")

    fw = (
        str(payload.get("fw", "unknown"))
        .encode("ascii", "replace")
        .decode("ascii")
        .replace("\0", "")
        .strip()[:24]
    )

    raw_recs = payload.get("recs")
    if not isinstance(raw_recs, list) or len(raw_recs) == 0:
        raise ValidationError("'recs' must be a non-empty list")
    if len(raw_recs) > 64:
        raise ValidationError("Batch exceeds maximum 64 records")

    now = datetime.now(UTC).replace(microsecond=0)
    parsed_recs: list[IngestRecord] = []
    for idx, item in enumerate(raw_recs):
        if not isinstance(item, dict):
            raise ValidationError(f"recs[{idx}] must be an object")

        rec_id = item.get("id")
        if not isinstance(rec_id, str) or not REC_ID_RE.match(rec_id):
            raise ValidationError(f"recs[{idx}].id invalid")

        rec_type = item.get("type", "state")
        if not isinstance(rec_type, str) or rec_type not in VALID_REC_TYPES:
            raise ValidationError(f"recs[{idx}].type unsupported: {rec_type!r}")

        measured_at = _parse_time(item.get("t"), now)

        lat = _num(item.get("lat"), -90.0, 90.0)
        lon = _num(item.get("lon"), -180.0, 180.0)
        if lat is None or lon is None or (abs(lat) < 1e-6 and abs(lon) < 1e-6):
            lat = lon = None
        else:
            lat = round(lat, 5)
            lon = round(lon, 5)

        kmh_f = _num(item.get("kmh"), 0.0, 220.0)  # the cab sends -1 for "unknown"
        kmh = None if kmh_f is None else round(kmh_f)

        vbus_f = _num(item.get("vbus"), 0.0, 65.0)
        vbus = None if vbus_f is None else round(vbus_f, 2)

        tractor = _text(item.get("tractor"), ASSET_ID_RE, "")
        trailer = _text(item.get("trailer"), ASSET_ID_RE, UNKNOWN_TRAILER)

        unbound = bool(item.get("unbound", False))

        alarm_id = int(_num(item.get("alarmId", 0), 0, 65535) or 0)
        alarm_sev = item.get("alarmSev")

        wheel = _text(item.get("wheel"), RECORD_WHEEL_RE, "")

        reason = str(item.get("reason") or "").strip().upper() or "NORMAL"
        if not REASON_RE.match(reason):
            reason = "UNKNOWN"

        raw_wheels = item.get("wheels", [])
        if not isinstance(raw_wheels, list):
            raw_wheels = []

        raw_parsed: list[tuple[str, float | None, int, int, bool, bool]] = []
        for w_item in raw_wheels[:16]:
            w_code = _text(w_item.get("w"), SAMPLE_WHEEL_RE, "") if isinstance(w_item, dict) else ""
            if not w_code:
                continue
            is_open = w_item.get("open") is True
            temp_f = _num(w_item.get("c", 0.0), -55.0, 650.0)
            # The cab sends 0.0 for a broken sensor
            temp_c = None if temp_f is None or is_open else round(temp_f, 1)
            vib_f = _num(w_item.get("vib", w_item.get("v", 0)), 0, 3)
            sev_f = _num(w_item.get("sev", w_item.get("s", 0)), 0, 6)
            sev = -1 if sev_f is None else int(sev_f)
            silent = w_item.get("silent") is True
            raw_parsed.append((w_code, temp_c, int(vib_f or 0), sev, is_open, silent))

        wheels = _normalize_raw_wheels(raw_parsed, rec_type, reason, alarm_id)
        max_temp, max_delta, hottest, sev = _compute_wheel_metrics(wheels, rec_type, wheel, reason)

        parsed_recs.append(
            IngestRecord(
                rec_id=rec_id,
                measured_at=measured_at or now,
                undated=measured_at is None,
                rec_type=rec_type,
                lat=lat,
                lon=lon,
                kmh=kmh,
                vbus=vbus,
                tractor=tractor,
                trailer=trailer,
                unbound=unbound,
                alarm_id=alarm_id,
                alarm_sev=int(alarm_sev) if alarm_sev in (2, 3) else None,
                wheel=wheel,
                reason=reason,
                wheels=tuple(wheels),
                max_temp_c=max_temp,
                max_delta_c=max_delta,
                hottest_wheel=hottest,
                severity=sev,
                muted=item.get("muted") is True,
                raw=_storable({key: value for key, value in item.items() if key not in ("lat", "lon")}),
            )
        )

    return IngestBatch(dev_id=dev_id, fw=fw, records=tuple(parsed_recs))
