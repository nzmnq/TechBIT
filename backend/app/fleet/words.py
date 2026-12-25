"""Ukrainian words for codes from the cab. The driver has his own ones in TechBitCabUi/strings_uk.h."""

REASON_UK: dict[str, str] = {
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

# What a mechanic can answer. The words for these are in web/words.js and on the buttons of the bot.
LABELS = frozenset({"brake_caliper", "bearing", "sensor_cable", "false_alarm", "unreviewed"})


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
