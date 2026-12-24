"""Strict Spec 9.3 payload validator and Ukrainian human-readable formatters.

Matches `firmware/lib/TechBitCabLogic/QueueCodec.cpp`, `CabState.cpp`, and
`firmware/lib/TechBitCabUi/strings_uk.h`. Includes defensive normalization for
v3.0.0 `WheelVisualState` (`0..6`) as well as canonical Spec 9.3 `sev` (`0..3`).

Strict only about the envelope and what identifies the board and the record (`v`, `dev`,
`recs`, `id`, `type`). A cab removes a record from its queue only after an ack and sends the
oldest alarm first, so a rejected record would hold back every later alarm. Any other
impossible value is dropped and the record is stored without it; `ingest.jsonl` keeps the original.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from typing import Any, Dict, List, Optional, Pattern, Tuple


VALID_REC_TYPES = frozenset(
    {"state", "alarm", "module_lost", "trailer_changed", "moving_with_red", "boot"}
)
VALID_MECHANIC_LABELS = frozenset(
    {"brake_caliper", "bearing", "sensor_cable", "false_alarm", "unreviewed"}
)
DEV_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,24}\Z")  # Not "$", which lets a line break through at the end
REC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}\Z")
ASSET_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{0,16}$")
# Record-level wheel code also allows module-level "P0" / "T0" emitted by module_lost
RECORD_WHEEL_RE = re.compile(r"^(?:[TP][1-4]-[LR]|[TP]0|OK|)$")
# Individual wheel sample must be an actual wheel position (never "OK" or "P0")
SAMPLE_WHEEL_RE = re.compile(r"^[TP][1-4]-[LR]$")
REASON_RE = re.compile(r"^[A-Z0-9_]{1,40}$")
# A Ukrainian number has exactly 9 digits after +380, so a missed or extra digit is caught
PHONE_RE = re.compile(r"\+(?:380[0-9]{9}|(?!380)[1-9][0-9]{7,14})")
PHONE_SEPARATORS_RE = re.compile(r"[\s().\-\u00ad\u200b-\u200f\u2010-\u2015\u202a-\u202e\u2060-\u2069\u2212\ufeff]+")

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

# Exact Ukrainian wording aligned with firmware/lib/TechBitCabUi/strings_uk.h
REASON_UK: Dict[str, str] = {
    "TEMP_CRITICAL_BRAKE": "Колесо перегріте. Можливо, заклинило гальмо",
    "TEMP_DELTA_HIGH": "Колесо гарячіше за сусіднє на осі",
    "ML_BEARING_IMPULSE": "Удари в підшипнику",
    "BASELINE_ZSCORE_DRIFT": "Вібрація вища, ніж зазвичай",
    "VIB_SPIKE": "Сильна вібрація",
    "SENSOR_WEAK_SIGNAL": "Датчик не чути. Перевірте кабель",
    "AXLE_TEMP_HIGH": "Уся вісь гарячіша за іншу. Перевірте гальма",
    "ALL_WHEELS_HOT": "Усі колеса гарячі. Дайте гальмам охолонути",
    "COBBLESTONE_FILTERED": "Бруківка / нерівна дорога (відфільтровано)",
    "POTHOLE_GUARD": "Одиночний удар об яму (відфільтровано)",
    "NORMAL": "Норма",
    "UNKNOWN": "Причина невідома",
}

LABEL_UK: Dict[str, str] = {
    "brake_caliper": "Підтверджено: супорт / гальмо",
    "bearing": "Підтверджено: підшипник",
    "sensor_cable": "Датчик / кабель",
    "false_alarm": "Хибна тривога",
    "unreviewed": "Очікує огляду",
}

EVENT_TYPE_UK: Dict[str, str] = {
    "alarm": "Тривога колеса",
    "moving_with_red": "Рух із червоною тривогою",
    "module_lost": "Втрата зв'язку з модулем",
    "trailer_changed": "Зміна причепа",
    "boot": "Запуск кабінного блока",
    "state": "Стан парку",
}


class ValidationError(ValueError):
    """Raised when an ingest payload violates protocol schema or physical bounds."""


@dataclass(frozen=True)
class WheelSample:
    code: str
    temp_c: Optional[float]  # None when sensor open / no data
    vib_level: int  # 0=norm, 1=elevated, 2=high
    sev: int  # -1=no_data, 0=green, 1=stale/shadow, 2=yellow, 3=red
    sensor_open: bool = False


@dataclass(frozen=True)
class IngestRecord:
    rec_id: str
    ts_utc: str
    rec_type: str
    lat: Optional[float]
    lon: Optional[float]
    kmh: Optional[int]
    vbus: Optional[float]
    tractor: str
    trailer: str
    unbound: bool
    alarm_id: int
    wheel: str
    reason: str
    wheels: Tuple[WheelSample, ...]
    max_temp_c: Optional[float]
    max_delta_c: float
    hottest_wheel: str
    severity: int  # 0=green, 2=yellow, 3=red
    muted: bool = False  # A module of this truck only records its alarms (silent pilot)


@dataclass(frozen=True)
class IngestBatch:
    version: int
    dev_id: str
    fw: str
    records: Tuple[IngestRecord, ...]


def format_wheel_uk(code: str) -> str:
    """Formats e.g. 'P3-L' -> 'Причіп · вісь 3 · ліве (P3-L)', 'P0' -> 'Причіп (модуль)'."""
    if not code or code == "OK":
        return code or "—"
    if code == "P0":
        return "Причіп (модуль)"
    if code == "T0":
        return "Тягач (модуль)"
    if len(code) < 4:
        return code
    unit = "Причіп" if code[0] == "P" else "Тягач"
    axle = code[1]
    side = "праве" if code[3] == "R" else "ліве"
    return f"{unit} · вісь {axle} · {side} ({code})"


def normalize_phone(raw: str) -> str:
    """Brings a phone typed by a person to "+380671234567". An empty text means "no phone".

    Accepts the usual Ukrainian ways to write it (067 123-45-67, 8 067 ..., 380 67 ..., 00380 ...)
    and any other country's number with a plus. Raises ValueError for everything else.
    """
    text = PHONE_SEPARATORS_RE.sub("", raw)
    if not text:
        return ""
    if re.fullmatch(r"0[0-9]{9}", text):  # Before the 00 prefix, because the demo phones have the made-up code 00
        text = "+38" + text
    elif text.startswith("00"):
        text = "+" + text[2:]
    elif re.fullmatch(r"80[0-9]{9}", text):
        text = "+3" + text
    elif re.fullmatch(r"380[0-9]{9}", text):
        text = "+" + text
    if not PHONE_RE.fullmatch(text):
        raise ValueError("invalid_phone")
    return text


def translate_reason_uk(reason: str) -> str:
    return REASON_UK.get(reason, reason or "Аномалія")


def clean_ingest_body(raw: bytes) -> bytes:
    """Replaces radio texts that would break the JSON (quotes, control bytes) with "?".

    A body in any other layout, or with normal texts, comes back unchanged. Without this the
    whole body would be unreadable, together with the id that the cab waits for in the ack.
    """

    def fix(m: "re.Match[bytes]") -> bytes:
        parts = list(m.groups())
        for i in (1, 3, 5):
            if not CAB_TEXT_RE.fullmatch(parts[i]):
                parts[i] = b"?"
        return b"".join(parts)

    return CAB_TEXTS_RE.sub(fix, raw)


def _parse_iso_utc(raw: Any) -> str:
    now = datetime.now(timezone.utc)
    now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    if not isinstance(raw, str) or not raw.strip():
        return now_iso
    text = raw.strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_utc = dt.astimezone(timezone.utc)
        # Firmware emits 1970-01-01T00:00:00Z before first GNSS/AT+CCLK fix;
        # substitute server receive time so time-windowed charts stay accurate.
        # A date from the future would hide all later records from the live state.
        if dt_utc.year < 2020 or dt_utc > now + timedelta(minutes=5):
            return now_iso
        return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError):
        return now_iso


def _num(val: Any, lo: float, hi: float) -> Optional[float]:
    """The number if it is physically possible, else None."""
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not (lo <= val <= hi):
        return None
    return float(val)


def _text(val: Any, pattern: Pattern[str], fallback: str) -> str:
    text = str(val).strip() if val is not None else ""
    return text if pattern.match(text) else fallback


def _normalize_raw_wheels(
    raw_parsed: List[Tuple[str, Optional[float], int, int, bool]],
    rec_type: str,
    reason: str,
    alarm_id: int,
) -> List[WheelSample]:
    """Normalizes both canonical Spec 9.3 sev (0..3) and CabState v3.0.0 WheelVisualState (0..6)."""
    if not raw_parsed:
        return []

    has_visual_enum = any(sev >= 4 for _, _, _, sev, _ in raw_parsed)
    if not has_visual_enum:
        # Detect healthy v3.0.0 boards sending WHL_OK=3 across calm state records
        max_raw_t = max((t for _, t, _, _, _ in raw_parsed if t is not None), default=0.0)
        if (
            rec_type in ("state", "boot", "trailer_changed")
            and reason == "NORMAL"
            and alarm_id == 0
            and max_raw_t < 70.0
            and any(sev == 3 for _, _, _, sev, _ in raw_parsed)
            and not any(is_open and sev == 3 for _, _, _, sev, is_open in raw_parsed)  # That is a real red alarm
            and all(sev in (-1, 0, 1, 2, 3) for _, _, _, sev, _ in raw_parsed)
        ):
            has_visual_enum = True

    out: List[WheelSample] = []
    if has_visual_enum:
        # Map CabState.h WheelVisualState:
        # 0=NO_SENSOR, 1=NO_DATA, 2=STALE, 3=OK, 4=WARN, 5=DANGER, 6=SENSOR_OPEN
        for code, temp_c, vib_i, vis, _ in raw_parsed:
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
                out.append(
                    WheelSample(code=code, temp_c=None, vib_level=vib_i, sev=2, sensor_open=True)
                )
        return out

    # Canonical Spec 9.3: 0=green, 1=shadow/stale, 2=yellow, 3=red. "open" marks a broken temperature sensor
    for code, temp_c, vib_i, sev, is_open in raw_parsed:
        out.append(WheelSample(code=code, temp_c=temp_c, vib_level=vib_i, sev=sev, sensor_open=is_open))
    return out


def _compute_wheel_metrics(
    wheels: List[WheelSample],
    rec_type: str,
    alarm_wheel: str,
    reason: str,
) -> Tuple[Optional[float], float, str, int]:
    max_temp: Optional[float] = None
    hottest = ""
    highest_sev = 0
    axle_temps: Dict[str, List[float]] = {}

    for w in wheels:
        if w.sev > highest_sev:
            highest_sev = w.sev
        if w.temp_c is not None and not w.sensor_open and (-55.0 <= w.temp_c <= 650.0):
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
        worst = max(wheels, key=lambda w: w.sev, default=None)
        if alarm_wheel and alarm_wheel != "OK":
            hottest = alarm_wheel
        elif worst is not None and worst.sev >= 2:
            hottest = worst.code

    return (
        round(max_temp, 1) if max_temp is not None else None,
        max_delta,
        hottest,
        highest_sev,
    )


def validate_ingest_batch(payload: Any) -> IngestBatch:
    """Validates a raw decoded JSON object against Spec Section 9.3."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object")

    version = payload.get("v", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version != 1:
        raise ValidationError(f"Unsupported protocol version: {version!r}")

    dev_id = payload.get("dev")
    if not isinstance(dev_id, str) or not DEV_ID_RE.match(dev_id):
        raise ValidationError("Invalid or missing 'dev' identifier")

    fw = str(payload.get("fw", "unknown")).encode("ascii", "replace").decode("ascii").strip()[:24]

    raw_recs = payload.get("recs")
    if not isinstance(raw_recs, list) or len(raw_recs) == 0:
        raise ValidationError("'recs' must be a non-empty list")
    if len(raw_recs) > 64:
        raise ValidationError("Batch exceeds maximum 64 records")

    parsed_recs: List[IngestRecord] = []
    for idx, item in enumerate(raw_recs):
        if not isinstance(item, dict):
            raise ValidationError(f"recs[{idx}] must be an object")

        rec_id = item.get("id")
        if not isinstance(rec_id, str) or not REC_ID_RE.match(rec_id):
            raise ValidationError(f"recs[{idx}].id invalid")

        rec_type = item.get("type", "state")
        if not isinstance(rec_type, str) or rec_type not in VALID_REC_TYPES:
            raise ValidationError(f"recs[{idx}].type unsupported: {rec_type!r}")

        ts_utc = _parse_iso_utc(item.get("t"))

        lat = _num(item.get("lat"), -90.0, 90.0)
        lon = _num(item.get("lon"), -180.0, 180.0)
        if lat is None or lon is None or (abs(lat) < 1e-6 and abs(lon) < 1e-6):
            lat = lon = None
        else:
            lat = round(lat, 5)
            lon = round(lon, 5)

        kmh_f = _num(item.get("kmh"), 0.0, 220.0)  # the cab sends -1 for "unknown"
        kmh = None if kmh_f is None else int(round(kmh_f))

        vbus_f = _num(item.get("vbus"), 0.0, 65.0)
        vbus = None if vbus_f is None else round(vbus_f, 2)

        tractor = _text(item.get("tractor"), ASSET_ID_RE, "")
        trailer = _text(item.get("trailer"), ASSET_ID_RE, UNKNOWN_TRAILER)

        unbound = bool(item.get("unbound", False))

        alarm_id = int(_num(item.get("alarmId", 0), 0, 65535) or 0)

        wheel = _text(item.get("wheel"), RECORD_WHEEL_RE, "")

        reason = str(item.get("reason") or "").strip().upper() or "NORMAL"
        if not REASON_RE.match(reason):
            reason = "UNKNOWN"

        raw_wheels = item.get("wheels", [])
        if not isinstance(raw_wheels, list):
            raw_wheels = []

        raw_parsed: List[Tuple[str, Optional[float], int, int, bool]] = []
        for w_item in raw_wheels[:16]:
            w_code = _text(w_item.get("w"), SAMPLE_WHEEL_RE, "") if isinstance(w_item, dict) else ""
            if not w_code:
                continue
            is_open = w_item.get("open") is True
            temp_f = _num(w_item.get("c", 0.0), -55.0, 650.0)
            temp_c = None if temp_f is None or is_open else round(temp_f, 1)  # the cab sends 0.0 for a broken sensor
            vib_f = _num(w_item.get("vib", w_item.get("v", 0)), 0, 3)
            sev_f = _num(w_item.get("sev", w_item.get("s", 0)), 0, 6)
            raw_parsed.append((w_code, temp_c, int(vib_f or 0), -1 if sev_f is None else int(sev_f), is_open))

        wheels = _normalize_raw_wheels(raw_parsed, rec_type, reason, alarm_id)
        max_temp, max_delta, hottest, sev = _compute_wheel_metrics(wheels, rec_type, wheel, reason)

        parsed_recs.append(
            IngestRecord(
                rec_id=rec_id,
                ts_utc=ts_utc,
                rec_type=rec_type,
                lat=lat,
                lon=lon,
                kmh=kmh,
                vbus=vbus,
                tractor=tractor,
                trailer=trailer,
                unbound=unbound,
                alarm_id=alarm_id,
                wheel=wheel,
                reason=reason,
                wheels=tuple(wheels),
                max_temp_c=max_temp,
                max_delta_c=max_delta,
                hottest_wheel=hottest,
                severity=sev,
                muted=item.get("muted") is True,
            )
        )

    return IngestBatch(version=version, dev_id=dev_id, fw=fw, records=tuple(parsed_recs))
