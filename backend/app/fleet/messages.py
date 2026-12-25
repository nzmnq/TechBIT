"""Texts of alarms for the Telegram group. The panel shows the same ones."""

from datetime import UTC, datetime, timedelta
from typing import Any

from app.config import Settings
from app.fleet import views
from app.fleet.models import CabAlert
from app.fleet.words import REASON_UK

LATE = timedelta(minutes=5)


def _header(alert: dict[str, Any], late: str) -> str:
    if alert["unbound"]:  # must not stop the truck that only heard it
        return "ЧЕРВОНА ТРИВОГА ПОРУЧ" if alert["severity"] >= 3 else "ПОПЕРЕДЖЕННЯ ПОРУЧ"
    if late:  # old news must not order anybody to stop now
        if alert["type"] == "moving_with_red":
            return f"ВОДІЙ ЇХАВ ІЗ ЧЕРВОНОЮ ТРИВОГОЮ {late}"
        if alert["severity"] >= 3:
            return f"ЧЕРВОНА ТРИВОГА БУЛА {late}"
        if alert["type"] not in ("module_lost", "trailer_changed"):
            return f"ПОПЕРЕДЖЕННЯ БУЛО {late}"
    if alert["type"] == "moving_with_red":
        return "ЗУПИНІТЬ ВОДІЯ: ЇДЕ ДАЛІ З ЧЕРВОНОЮ ТРИВОГОЮ"
    if alert["severity"] >= 3:
        return "ЧЕРВОНА ТРИВОГА: НЕГАЙНО ЗУПИНИТИСЯ"
    if alert["type"] == "module_lost":
        return "ДАТЧИКИ МОВЧАТЬ"
    if alert["type"] == "trailer_changed":
        return "ІНШИЙ ПРИЧІП" if alert["trailer"] else "ПРИЧІП ВІДЧЕПЛЕНО"
    return "УВАГА: РАННЄ ПОПЕРЕДЖЕННЯ"


def text_of(item: CabAlert, settings: Settings) -> str:
    """No place here: it can be erased from the database, but not from the chat."""
    alert, record = views.alert(item), item.record
    name = alert["tractor"] or alert["dev_id"]
    if item.cab.label:  # people know the truck by it, and the panel shows it
        name = f"{item.cab.label} ({name})"
    late, moment = "", record.measured_at.astimezone(settings.tz)
    waits = item.message == "queued" and datetime.now(UTC) - record.received_at > LATE
    if waits or record.received_at - record.measured_at > LATE:
        late = f"{moment:%d.%m} {'ОБ' if moment.hour == 11 else 'О'} {moment:%H:%M}"
    if alert["unbound"]:
        # The record names the truck that heard the alarm, not the one in trouble.
        truck = f"Почув екран {name}: це інша машина або ще не прив'язаний причіп"
    else:
        trailer = {"": "без причепа", "?": "причіп без номера"}.get(alert["trailer"], alert["trailer"])
        truck = f"Машина: {name} · {trailer}"
    header = _header(alert, late)
    lines = [f"[{header}]", truck]
    if late:
        if late not in header:
            lines.append(f"Час: {moment:%d.%m %H:%M}")
        lines.append("Повідомлення запізнилося. Що з машиною зараз, видно в панелі")
    if alert["type"] == "module_lost":
        unit = "тягача" if alert["wheel"].startswith("T") else "причепа"
        now = "замовкли" if late else "мовчать, температури його коліс зараз не видно"
        lines.append(f"Датчики {unit} {now}")
    elif alert["type"] != "trailer_changed":
        known = alert["reason"] in REASON_UK and alert["reason"] not in ("NORMAL", "UNKNOWN")
        reason = alert["reason_uk"] if known else "невідома, огляньте колесо"
        if alert["reason"] != "ALL_WHEELS_HOT":
            lines.append(f"Колесо: {alert['wheel_uk']}")
        lines.append(f"Причина: {reason}")
        # An alarm about another truck carries the numbers of the truck that heard it.
        own, pair, kmh = (
            (None,) * 3 if alert["unbound"] else (alert["wheel_c"], alert["pair_c"], alert["kmh"])
        )
        numbers = [f"{own:.1f}°C"] if own is not None else []
        if own is not None and pair is not None and own != pair:
            numbers.append(f"різниця на осі {abs(own - pair):.1f}°C")
        if kmh is not None:
            numbers.append(f"{kmh} км/год")
        if numbers:
            lines.append("Показники: " + " · ".join(numbers))
    if alert["muted"] and not alert["unbound"] and alert["type"] != "trailer_changed":
        lines.append("Тривоги вимкнено (пробний режим): екран у кабіні міг не попередити водія")
    lines.append(f"Панель: {settings.panel_url.rstrip('/')}/panel/#vehicle={alert['dev_id']}")
    return "\n".join(lines)


def message_of(item: CabAlert, settings: Settings) -> dict[str, Any]:
    """The same message for the page of the panel."""
    return {
        "ts_utc": views.iso(item.record.received_at),
        "alert_id": item.id,
        "severity": item.severity,
        "status": item.message,
        "text": text_of(item, settings),
    }
