"""Telegram Bot notifier and inline ML-feedback callback listener.

Uses only Python's standard library (`urllib.request`) so it works with zero
third-party installs. When TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID are empty,
operates in safe dry-run mode and retains a preview ring buffer of formatted
messages for inspection in the dispatcher console.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import json
import queue
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple
import urllib.error
import urllib.request

from .validator import LABEL_UK, VALID_MECHANIC_LABELS


def format_telegram_alert(alert: Dict[str, Any], public_base_url: str = "") -> Tuple[str, Dict[str, Any]]:
    """Builds plain-Ukrainian Telegram text + inline keyboard for ML labeling."""
    alert_type = alert.get("type", "alarm")
    sev = int(alert.get("severity", 2))
    tractor = alert.get("tractor") or alert.get("dev_id", "—")
    trailer = alert.get("trailer") or "без причепа"
    wheel_uk = alert.get("wheel_uk") or alert.get("wheel") or "—"
    reason_uk = alert.get("reason_uk") or alert.get("reason") or "Аномалія"
    temp = alert.get("wheel_c", alert.get("max_temp_c"))
    # The difference on the axle of this wheel. The largest one of the truck can belong to another axle.
    pair = alert.get("pair_c")
    delta = abs(temp - pair) if temp is not None and pair is not None else None
    kmh = alert.get("kmh")
    unbound = bool(alert.get("unbound", False))
    if unbound:  # Only the wheel and the reason belong to the other truck, the numbers are of the one that heard it
        temp = delta = kmh = None

    if alert_type == "moving_with_red":
        header = "СТІЙ — ВОДІЙ ПРОДОВЖУЄ РУХ ІЗ ЧЕРВОНОЮ ТРИВОГОЮ"
    elif sev >= 3:
        header = "ЧЕРВОНА ТРИВОГА — НЕГАЙНА ЗУПИНКА"
    elif alert_type == "module_lost":
        header = "ВТРАТА ЗВ'ЯЗКУ З МОДУЛЕМ"
    elif alert_type == "trailer_changed":
        header = "ЗМІНА ПРИЧЕПА"
    else:
        header = "УВАГА — РАННЄ ПОПЕРЕДЖЕННЯ"

    lines = [
        f"[{header}]",
        f"Зчіпка: {tractor} · {trailer}" + (" (чужий/неприв'язаний причіп парку)" if unbound else ""),
    ]
    if alert_type not in ("trailer_changed", "module_lost"):
        lines.append(f"Колесо: {wheel_uk}")
        lines.append(f"Причина: {reason_uk}")
        metrics: List[str] = []
        if temp is not None:
            metrics.append(f"{temp:.1f}°C")
        if delta is not None and float(delta) > 0.0:
            metrics.append(f"Δ +{float(delta):.1f}°C")
        if kmh is not None:
            metrics.append(f"{kmh} км/год")
        if metrics:
            lines.append("Показники: " + " · ".join(metrics))

    # The flag is about the modules of this truck, so it says nothing about another truck's trailer
    if alert.get("muted") and not unbound and alert_type != "trailer_changed":
        lines.append("Тривоги вимкнено (пробний режим): прилад міг не попередити водія")

    # No place here: the server can erase it from its own files, but not from the chat
    if public_base_url:
        lines.append(f"Кабінет: {public_base_url}/#vehicle={alert.get('dev_id', '')}")

    alert_id = alert["id"]
    reply_markup: Dict[str, Any] = {}
    if sev >= 2 and alert_type != "trailer_changed":
        reply_markup = {
            "inline_keyboard": [
                [
                    {"text": "Супорт / гальмо", "callback_data": f"lbl:{alert_id}:brake_caliper"},
                    {"text": "Підшипник", "callback_data": f"lbl:{alert_id}:bearing"},
                ],
                [
                    {"text": "Датчик / кабель", "callback_data": f"lbl:{alert_id}:sensor_cable"},
                    {"text": "Хибна тривога", "callback_data": f"lbl:{alert_id}:false_alarm"},
                ],
            ]
        }

    return "\n".join(lines), reply_markup


def parse_callback_data(data: str) -> Optional[Tuple[int, str]]:
    """Parses 'lbl:<alert_id>:<label>' callback data from Telegram buttons."""
    if not isinstance(data, str) or not data.startswith("lbl:"):
        return None
    parts = data.split(":")
    if len(parts) != 3:
        return None
    try:
        alert_id = int(parts[1])
    except ValueError:
        return None
    label = parts[2]
    if alert_id <= 0 or label not in VALID_MECHANIC_LABELS:
        return None
    return alert_id, label


class TelegramNotifier:
    """Sends alert messages to Telegram and optionally polls mechanic button clicks."""

    def __init__(
        self,
        bot_token: str,
        chat_id: str,
        public_base_url: str = "",
        on_label_callback: Optional[Callable[[int, str, str], None]] = None,
    ) -> None:
        self.bot_token = bot_token.strip()
        self.chat_id = chat_id.strip()
        self.public_base_url = public_base_url.strip().rstrip("/")
        self.on_label_callback = on_label_callback
        self._lock = threading.Lock()
        self._log: Deque[Dict[str, Any]] = deque(maxlen=30)
        self._send_q: queue.Queue[Optional[Tuple[Dict[str, Any], Dict[str, Any]]]] = queue.Queue(maxsize=128)
        self._stop = threading.Event()
        self._poll_thread: Optional[threading.Thread] = None
        self._send_thread: Optional[threading.Thread] = None
        self._update_offset = 0
        if self.is_live:
            self._send_thread = threading.Thread(target=self._send_loop, name="tg-send", daemon=True)
            self._send_thread.start()

    @property
    def is_live(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def recent_messages(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._log)

    def _api_call(self, method: str, payload: Dict[str, Any], timeout: float = 8.0) -> Optional[Dict[str, Any]]:
        url = f"https://api.telegram.org/bot{self.bot_token}/{method}"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            return None

    def _send_loop(self) -> None:
        while not self._stop.is_set():
            try:
                item = self._send_q.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            payload, entry = item
            res = self._api_call("sendMessage", payload)
            with self._lock:
                entry["status"] = "sent" if (res and res.get("ok")) else "error"

    def notify_alert(self, alert: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatches an alert asynchronously (never blocks POST /api/ingest)."""
        text, markup = format_telegram_alert(alert, self.public_base_url)
        entry = {
            "ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "alert_id": alert.get("id"),
            "severity": alert.get("severity", 0),
            "status": "queued" if self.is_live else "dry_run",
            "text": text,
        }
        with self._lock:
            self._log.appendleft(entry)

        if self.is_live:
            payload: Dict[str, Any] = {
                "chat_id": self.chat_id,
                "text": text,
                "disable_web_page_preview": True,
            }
            if markup:
                payload["reply_markup"] = markup
            try:
                self._send_q.put_nowait((payload, entry))
            except queue.Full:
                with self._lock:
                    entry["status"] = "dropped_queue_full"
        return entry

    def start_polling(self) -> None:
        if not self.is_live or self._poll_thread is not None:
            return
        self._stop.clear()
        self._poll_thread = threading.Thread(target=self._poll_loop, name="tg-poll", daemon=True)
        self._poll_thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._send_q.put_nowait(None)
        except queue.Full:
            pass
        if self._send_thread is not None:
            self._send_thread.join(timeout=2.0)
            self._send_thread = None
        if self._poll_thread is not None:
            self._poll_thread.join(timeout=2.0)
            self._poll_thread = None

    def _poll_loop(self) -> None:
        while not self._stop.is_set():
            res = self._api_call(
                "getUpdates",
                {"offset": self._update_offset, "timeout": 15, "allowed_updates": ["callback_query"]},
                timeout=20.0,
            )
            if not res or not res.get("ok"):
                self._stop.wait(5.0)
                continue
            for upd in res.get("result", []):
                uid = int(upd.get("update_id", 0))
                if uid >= self._update_offset:
                    self._update_offset = uid + 1
                cq = upd.get("callback_query")
                if not isinstance(cq, dict):
                    continue
                msg_chat_id = str(((cq.get("message") or {}).get("chat") or {}).get("id", ""))
                if msg_chat_id != self.chat_id:
                    continue
                parsed = parse_callback_data(str(cq.get("data", "")))
                if parsed is None:
                    continue
                alert_id, label = parsed
                user = cq.get("from") or {}
                who = str(user.get("username") or user.get("first_name") or "telegram")
                if self.on_label_callback is not None:
                    self.on_label_callback(alert_id, label, f"tg:{who}")
                self._api_call(
                    "answerCallbackQuery",
                    {
                        "callback_query_id": cq.get("id"),
                        "text": f"Збережено: {LABEL_UK.get(label, label)}",
                    },
                )
            time.sleep(0.2)
