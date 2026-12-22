"""Strict Spec 9.3 payload validator and Ukrainian human-readable formatters.

Matches `firmware/lib/TechBitCabLogic/QueueCodec.cpp`, `CabState.cpp`, and
`firmware/lib/TechBitCabUi/strings_uk.h`. Includes defensive normalization for
v3.0.0 `WheelVisualState` (`0..6`) as well as canonical Spec 9.3 `sev` (`0..3`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Tuple


VALID_REC_TYPES = frozenset(
    {"state", "alarm", "module_lost", "trailer_changed", "moving_with_red", "boot"}
)
VALID_MECHANIC_LABELS = frozenset(
    {"brake_caliper", "bearing", "sensor_cable", "false_alarm", "unreviewed"}
)
DEV_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,24}$")
REC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
ASSET_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{0,16}$")
# Record-level wheel code also allows module-level "P0" / "T0" emitted by module_lost
RECORD_WHEEL_RE = re.compile(r"^(?:[TP][1-4]-[LR]|[TP]0|OK|)$")
# Individual wheel sample must be an actual wheel position (never "OK" or "P0")
SAMPLE_WHEEL_RE = re.compile(r"^[TP][1-4]-[LR]$")
REASON_RE = re.compile(r"^[A-Z0-9_]{1,40}$")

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


def translate_reason_uk(reason: str) -> str:
    return REASON_UK.get(reason, reason or "Аномалія")


def _parse_iso_utc(raw: Any) -> str:
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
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
        if dt_utc.year < 2020:
            return now_iso
        return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise ValidationError(f"Invalid ISO-8601 timestamp: {raw!r}") from exc


def _num(val: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValidationError(f"Field '{name}' must be numeric")
    f = float(val)
    if not (lo <= f <= hi):
        raise ValidationError(f"Field '{name}'={f} outside physical range [{lo}, {hi}]")
    return f


def _normalize_raw_wheels(
    raw_parsed: List[Tuple[str, float, int, int]],
    rec_type: str,
    reason: str,
    alarm_id: int,
) -> List[WheelSample]:
    """Normalizes both canonical Spec 9.3 sev (0..3) and CabState v3.0.0 WheelVisualState (0..6)."""
    if not raw_parsed:
        return []

    has_visual_enum = any(sev >= 4 for _, _, _, sev in raw_parsed)
    if not has_visual_enum:
        # Detect healthy v3.0.0 boards sending WHL_OK=3 across calm state records
        max_raw_t = max(t for _, t, _, _ in raw_parsed)
        if (
            rec_type in ("state", "boot", "trailer_changed")
            and reason == "NORMAL"
            and alarm_id == 0
            and max_raw_t < 70.0
            and any(sev == 3 for _, _, _, sev in raw_parsed)
            and all(sev in (0, 1, 2, 3) for _, _, _, sev in raw_parsed)
        ):
            has_visual_enum = True

    out: List[WheelSample] = []
    if has_visual_enum:
        # Map CabState.h WheelVisualState:
        # 0=NO_SENSOR, 1=NO_DATA, 2=STALE, 3=OK, 4=WARN, 5=DANGER, 6=SENSOR_OPEN
        for code, temp_c, vib_i, vis in raw_parsed:
            if vis in (0, 1):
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

    # Canonical Spec 9.3: 0=green, 1=shadow/stale, 2=yellow, 3=red
    for code, temp_c, vib_i, sev in raw_parsed:
        out.append(WheelSample(code=code, temp_c=temp_c, vib_level=vib_i, sev=sev))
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

    if alarm_wheel and alarm_wheel != "OK" and highest_sev >= 2:
        hottest = alarm_wheel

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

    fw = str(payload.get("fw", "unknown")).strip()[:24]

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

        lat_raw = item.get("lat")
        lon_raw = item.get("lon")
        lat: Optional[float] = None
        lon: Optional[float] = None
        if lat_raw is not None and lon_raw is not None:
            lat_f = _num(lat_raw, "lat", -90.0, 90.0)
            lon_f = _num(lon_raw, "lon", -180.0, 180.0)
            if not (abs(lat_f) < 1e-6 and abs(lon_f) < 1e-6):
                lat = round(lat_f, 5)
                lon = round(lon_f, 5)

        kmh_raw = item.get("kmh")
        kmh: Optional[int] = None
        if kmh_raw is not None:
            kmh_f = _num(kmh_raw, "kmh", -1.0, 220.0)
            kmh = None if kmh_f < 0 else int(round(kmh_f))

        vbus_raw = item.get("vbus")
        vbus: Optional[float] = None
        if vbus_raw is not None:
            vbus = round(_num(vbus_raw, "vbus", 0.0, 65.0), 2)

        tractor = str(item.get("tractor", "")).strip()
        trailer = str(item.get("trailer", "")).strip()
        if not ASSET_ID_RE.match(tractor) or not ASSET_ID_RE.match(trailer):
            raise ValidationError(f"recs[{idx}] invalid asset identifier")

        unbound = bool(item.get("unbound", False))

        alarm_id_raw = item.get("alarmId", 0)
        if (
            isinstance(alarm_id_raw, bool)
            or not isinstance(alarm_id_raw, int)
            or not (0 <= alarm_id_raw <= 65535)
        ):
            raise ValidationError(f"recs[{idx}].alarmId out of range")

        wheel = str(item.get("wheel", "")).strip()
        if not RECORD_WHEEL_RE.match(wheel):
            raise ValidationError(f"recs[{idx}].wheel invalid: {wheel!r}")

        reason = str(item.get("reason", "NORMAL")).strip().upper()
        if not reason:
            reason = "NORMAL"
        if not REASON_RE.match(reason):
            raise ValidationError(f"recs[{idx}].reason invalid: {reason!r}")

        raw_wheels = item.get("wheels", [])
        if not isinstance(raw_wheels, list) or len(raw_wheels) > 16:
            raise ValidationError(f"recs[{idx}].wheels must be a list of <= 16 items")

        raw_parsed: List[Tuple[str, float, int, int]] = []
        for w_idx, w_item in enumerate(raw_wheels):
            if not isinstance(w_item, dict):
                raise ValidationError(f"recs[{idx}].wheels[{w_idx}] must be an object")
            w_code = str(w_item.get("w", "")).strip()
            if not SAMPLE_WHEEL_RE.match(w_code):
                raise ValidationError(f"recs[{idx}].wheels[{w_idx}].w invalid: {w_code!r}")
            temp_c = round(_num(w_item.get("c", 0.0), "c", -55.0, 650.0), 1)
            vib_val = w_item.get("vib", w_item.get("v", 0))
            sev_val = w_item.get("sev", w_item.get("s", 0))
            vib_i = int(_num(vib_val, "vib", 0, 3))
            sev_i = int(_num(sev_val, "sev", 0, 6))
            raw_parsed.append((w_code, temp_c, vib_i, sev_i))

        wheels = _normalize_raw_wheels(raw_parsed, rec_type, reason, alarm_id_raw)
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
                alarm_id=alarm_id_raw,
                wheel=wheel,
                reason=reason,
                wheels=tuple(wheels),
                max_temp_c=max_temp,
                max_delta_c=max_delta,
                hottest_wheel=hottest,
                severity=sev,
            )
        )

    return IngestBatch(version=version, dev_id=dev_id, fw=fw, records=tuple(parsed_recs))
