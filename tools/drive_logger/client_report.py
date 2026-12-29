"""One-page client-facing HTML/PDF trip report generator for WheelGuard (TechBIT).

Produces a standalone, offline-ready A4 datasheet (`client_report.html`) in plain Ukrainian
fleet/garage language suitable for printing or saving as PDF and sending to a fleet owner
or chief mechanic. Follows WheelGuard brand and communication rules (`PRODUCT.md`,
`website/PRODUCT.md`, `website/DESIGN.md`):
- White paper, black ink rules, square corners, one Heat Orange header band (#c2410c).
- Plain garage language without internal DSP/firmware/protocol jargon.
- Honest disclosure of what was actually measured (e.g. vibration-only runs without temperature).
- Pure Python standard library (zero external dependencies).
"""

from datetime import datetime
import html
import os

try:
    from . import report as report_mod
except ImportError:
    import report as report_mod


AXLE_LABELS = {
    "T1": "Тягач · 1-ша вісь (кермова)",
    "T2": "Тягач · 2-га вісь (ведуча)",
    "P1": "Причіп · 1-ша вісь",
    "P2": "Причіп · 2-га вісь",
    "P3": "Причіп · 3-тя вісь",
}

AXLE_SHORT_UA = {
    "T1": "Т1",
    "T2": "Т2",
    "P1": "П1",
    "P2": "П2",
    "P3": "П3",
}

SIDE_UA = {"L": "ліве", "R": "праве"}
SIDE_SHORT_UA = {"L": "Л", "R": "П"}

# Internal firmware reason codes -> plain garage Ukrainian descriptions.
# Road-filter codes (POTHOLE_GUARD / COBBLESTONE_FILTER) are handled separately as filtered bumps.
REASON_PLAIN_UA = {
    "TEMP_CRITICAL_BRAKE": "критичний перегрів гальма або ступиці",
    "TEMP_ABS_RED": "критична температура колеса",
    "TEMP_DELTA_RED": "різкий перегрів колеса порівняно з парою на осі",
    "TEMP_ASYMMETRY_RED": "різкий перегрів колеса порівняно з парою на осі",
    "TEMP_DELTA_YELLOW": "підвищений нагрів колеса порівняно з парою",
    "TEMP_ASYMMETRY_YELLOW": "підвищений нагрів колеса порівняно з парою",
    "AXLE_HOT_RED": "сильний перегрів осі відносно інших осей",
    "AXLE_HOT_YELLOW": "підвищений нагрів осі відносно інших осей",
    "ALL_WHEELS_HOT": "високий нагрів усіх контрольованих коліс одночасно",
    "ML_BEARING_IMPULSE": "підвищена ударна вібрація, характерна для зносу підшипника",
    "BEARING_IMPULSE": "підвищена ударна вібрація, характерна для зносу підшипника",
    "BEARING_WEAR": "ознаки підвищеного зносу підшипника",
    "VIB_BEARING": "підвищена ударна вібрація колеса",
    "VIB_ASYMMETRY": "стійка різниця вібрації між лівим і правим колесом осі",
    "VIB_SIDE_RATIO": "стійка різниця вібрації між лівим і правим колесом осі",
    "VIB_Z_HIGH": "помітне зростання вібрації колеса відносно його звичної норми",
    "VIB_RMS_HIGH": "підвищений рівень вібрації колеса",
    "SENSOR_WEAK_SIGNAL": "ослаблення контакту датчика — варто перевірити кріплення",
    "SENSOR_SILENT": "ослаблення контакту датчика — варто перевірити кріплення",
    "PIEZO_OPEN": "втрата сигналу датчика вібрації — перевірити кабель або кріплення",
    "TC_OPEN": "обрив датчика температури — перевірити кабель",
    "TEMP_SENSOR_FAULT": "несправність датчика температури",
}

FILTER_REASONS = frozenset({"POTHOLE_GUARD", "COBBLESTONE_FILTER"})

STATUS_RANK = {"OFFLINE": 0, "OK": 1, "YELLOW": 2, "RED": 3}

STATUS_STYLE = {
    "OK": {
        "label": "Норма",
        "text": "#047857",
        "fill": "#ecfdf5",
        "border": "#047857",
        "symbol": "✓",
    },
    "YELLOW": {
        "label": "Звернути увагу",
        "text": "#b45309",
        "fill": "#fffbeb",
        "border": "#d97706",
        "symbol": "!",
    },
    "RED": {
        "label": "Потрібен огляд",
        "text": "#b91c1c",
        "fill": "#fef2f2",
        "border": "#dc2626",
        "symbol": "✕",
    },
    "OFFLINE": {
        "label": "Немає даних",
        "text": "#64748b",
        "fill": "#f8fafc",
        "border": "#94a3b8",
        "symbol": "—",
    },
}


def _esc(text):
    return html.escape(str(text if text is not None else ""), quote=True)


def _plural_uk(n, form1, form2, form5):
    """Ukrainian pluralization: 1 епізод, 2 епізоди, 5 епізодів."""
    val = abs(int(n))
    if 11 <= (val % 100) <= 14:
        return form5
    rem = val % 10
    if rem == 1:
        return form1
    if 2 <= rem <= 4:
        return form2
    return form5


def _format_date_ua(iso_str):
    if not iso_str:
        return "—"
    s = str(iso_str).strip()
    if s.startswith("1970-01-01"):
        return "—"
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.year < 2020:
            return "—"
        return dt.strftime("%d.%m.%Y")
    except (ValueError, TypeError):
        return s[:10]


def _format_time_hm(iso_str):
    if not iso_str:
        return "—"
    s = str(iso_str).strip()
    if s.startswith("+"):
        return s
    if s.startswith("1970-01-01"):
        return "—"
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.strftime("%H:%M")
    except (ValueError, TypeError):
        return s[11:16] or "—"


def _format_duration_plain(seconds):
    if seconds is None or seconds < 0:
        return "—"
    total = int(round(seconds))
    if total < 60:
        return f"{total} с"
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h} год {m:02d} хв"
    if m >= 10 or s == 0:
        return f"{m} хв"
    return f"{m} хв {s:02d} с"


def _doc_code(data):
    date_part = "00000000"
    src_date = data.get("started") or data.get("file_date")
    if src_date:
        try:
            dt = datetime.fromisoformat(str(src_date).replace("Z", "+00:00"))
            if dt.year >= 2020:
                date_part = dt.strftime("%Y%m%d")
        except (ValueError, TypeError):
            pass
    boot = data.get("boot")
    suffix = f"{int(boot):04d}" if isinstance(boot, int) else "TEST"
    return f"WG-RPT-{date_part}-{suffix}"


AXLE_SHORT_NAMES = {
    "T1": "Тягач, 1-ша вісь",
    "T2": "Тягач, 2-га вісь",
    "P1": "Причіп, 1-ша вісь",
    "P2": "Причіп, 2-га вісь",
    "P3": "Причіп, 3-тя вісь",
}


def _wheel_name_ua(wheel_code):
    code = str(wheel_code or "").strip()
    if code.upper() in ("ALL", "ALL_HOT", "ALL_WHEELS"):
        return "усі контрольовані колеса"
    if "-" in code:
        ax, side = code.rsplit("-", 1)
        ax_label = AXLE_SHORT_NAMES.get(ax, f"Вісь {ax}" if ax != "U" else "Датчик без прив'язки")
        side_label = SIDE_UA.get(side)
        if side_label:
            return f"{ax_label}, {side_label} колесо"
        return ax_label
    return AXLE_SHORT_NAMES.get(code, code or "—")


def _wheel_short_ua(wheel_code):
    if "-" in wheel_code:
        ax, side = wheel_code.rsplit("-", 1)
        ax_s = AXLE_SHORT_UA.get(ax, ax)
        sd_s = SIDE_SHORT_UA.get(side, side)
        return f"{ax_s}-{sd_s}"
    return AXLE_SHORT_UA.get(wheel_code, wheel_code)


def _reason_plain_ua(reason_code):
    code = str(reason_code or "").strip().upper()
    if code in REASON_PLAIN_UA:
        return REASON_PLAIN_UA[code]
    return "зафіксовано відхилення в роботі колеса"


def _evaluate_trip(data):
    """Turn raw session statistics into plain-language wheel, axle, and trip verdicts."""
    wheels = data.get("wheels") or {}
    axles_stats = data.get("axles") or {}
    wheel_worst = data.get("wheel_worst_severity") or {}
    wheel_reasons = data.get("wheel_reasons") or {}
    temp_active = bool(data.get("temp_active"))

    # Per-wheel evaluation
    wheel_eval = {}
    for wh, w in wheels.items():
        if w["rows_online"] <= 0:
            wheel_eval[wh] = {
                "status": "OFFLINE",
                "pct_online": 0.0,
                "silent_issue": False,
                "temp_max": None,
                "reasons": [],
            }
            continue

        status = "OK"
        sev = wheel_worst.get(wh, "GREEN")
        if sev == "RED":
            status = "RED"
        elif sev == "YELLOW":
            status = "YELLOW"

        silent_frac = w["silent_rows"] / float(w["rows_online"])
        silent_issue = w["silent_rows"] > 0 and silent_frac >= 0.10
        if silent_issue and STATUS_RANK[status] < STATUS_RANK["YELLOW"]:
            status = "YELLOW"

        if w["pct_online"] < 85.0 and STATUS_RANK[status] < STATUS_RANK["YELLOW"]:
            status = "YELLOW"

        non_filter_reasons = [
            r for r in (wheel_reasons.get(wh) or {}).keys()
            if r not in FILTER_REASONS
        ]
        temp_max = w["temp_c"]["max"] if (temp_active and w["temp_c"]["count"] > 0) else None

        wheel_eval[wh] = {
            "status": status,
            "pct_online": w["pct_online"],
            "silent_issue": silent_issue,
            "temp_max": temp_max,
            "reasons": non_filter_reasons,
        }

    # Group wheels by axle code in standard chassis order (T1, T2, P1, P2, P3, U...)
    axle_codes_set = set()
    for wh in wheels:
        ax = wh.rsplit("-", 1)[0] if "-" in wh else wh
        axle_codes_set.add(ax)
    axle_codes = sorted(axle_codes_set, key=report_mod._axle_sort_key)

    axle_rows = []
    for ax in axle_codes:
        w_l_key = f"{ax}-L"
        w_r_key = f"{ax}-R"
        present_keys = [k for k in wheels if (k.rsplit("-", 1)[0] if "-" in k else k) == ax]
        left_eval = wheel_eval.get(w_l_key)
        right_eval = wheel_eval.get(w_r_key)

        ax_stat = axles_stats.get(ax)
        status = "OFFLINE"
        for k in present_keys:
            st = wheel_eval[k]["status"]
            if STATUS_RANK[st] > STATUS_RANK[status]:
                status = st

        # Evaluate vibration L/R balance (prefer moving-only when available)
        balance_text = "Одиночний датчик"
        ratio_eval = None
        louder_side = "balanced"
        if ax_stat:
            vrm = ax_stat["vib_ratio_moving"]
            vr = ax_stat["vib_ratio"]
            dist = vrm if vrm["count"] >= 5 else vr
            ratio_p50 = dist["p50"]
            ratio_p95 = dist["p95"]
            ratio_eval = ratio_p95 if ratio_p95 is not None else ratio_p50
            louder_side = ax_stat.get("louder_side", "balanced")
            side_hint = ""
            if louder_side == "L":
                side_hint = " (ліве сильніше)"
            elif louder_side == "R":
                side_hint = " (праве сильніше)"

            if ratio_eval is None:
                balance_text = "Недостатньо даних"
            elif ratio_eval <= 1.50:
                balance_text = f"Рівномірно ({ratio_p50:.1f}×)" if ratio_p50 is not None else "Рівномірно"
            elif ratio_eval < 2.20:
                balance_text = f"Легка різниця (до {ratio_eval:.1f}×){side_hint}"
            else:
                balance_text = f"Помітний перекіс (до {ratio_eval:.1f}×){side_hint}"
                if STATUS_RANK[status] < STATUS_RANK["YELLOW"]:
                    status = "YELLOW"

        # Temperature summary (only when sensors actually active)
        temp_text = None
        if temp_active:
            t_parts = []
            if left_eval and left_eval["temp_max"] is not None:
                t_parts.append(f"Л: {left_eval['temp_max']:.0f} °C")
            if right_eval and right_eval["temp_max"] is not None:
                t_parts.append(f"П: {right_eval['temp_max']:.0f} °C")
            dt_str = ""
            if ax_stat and ax_stat["delta_temp_c"]["count"] > 0:
                dt_p95 = ax_stat["delta_temp_c"]["p95"]
                dt_max = ax_stat["delta_temp_c"]["max"]
                if dt_max is not None:
                    dt_str = f" · Δ до {dt_max:.0f} °C"
                if dt_p95 is not None and dt_p95 >= 20.0 and STATUS_RANK[status] < STATUS_RANK["YELLOW"]:
                    status = "YELLOW"
            temp_text = (" / ".join(t_parts) + dt_str) if t_parts else "—"

        online_vals = [wheel_eval[k]["pct_online"] for k in present_keys]
        min_online = min(online_vals) if online_vals else 0.0

        # Short side indicator text
        sides_str = "Ліве + Праве" if (left_eval and right_eval) else (
            "Лише ліве" if left_eval else ("Лише праве" if right_eval else "1 датчик")
        )

        axle_rows.append({
            "code": ax,
            "label": AXLE_LABELS.get(ax, f"Вісь {ax}" if ax != "U" else "Датчик без прив'язки"),
            "sides": sides_str,
            "balance_text": balance_text,
            "temp_text": temp_text,
            "min_online": min_online,
            "status": status,
            "left": left_eval,
            "right": right_eval,
            "ratio_eval": ratio_eval,
            "louder_side": louder_side,
        })

    # Overall verdict
    monitored_wheels = [wh for wh, we in wheel_eval.items() if we["status"] != "OFFLINE"]
    if not monitored_wheels:
        overall = {
            "status": "OFFLINE",
            "title": "НЕДОСТАТНЬО ДАНИХ",
            "summary": "У цьому записі немає активних вимірювань із датчиків коліс.",
        }
    else:
        worst_status = "OK"
        for ar in axle_rows:
            if STATUS_RANK[ar["status"]] > STATUS_RANK[worst_status]:
                worst_status = ar["status"]
        if worst_status == "RED":
            overall = {
                "status": "RED",
                "title": "ПОТРІБНА ПЕРЕВІРКА",
                "summary": "За час заїзду система зафіксувала критичне відхилення — рекомендовано оглянути вказане колесо на ямі.",
            }
        elif worst_status == "YELLOW":
            overall = {
                "status": "YELLOW",
                "title": "Є КОЛЕСА ДЛЯ ОГЛЯДУ",
                "summary": "Зафіксовано відхилення або нерівномірність роботи — варто перевірити вказану вісь під час найближчого ТО.",
            }
        else:
            overall = {
                "status": "OK",
                "title": "УСІ КОЛЕСА В НОРМІ",
                "summary": "Контрольовані осі відпрацювали рівномірно, ознак заклинювання чи несправності підшипників не виявлено.",
            }

    # Count moving seconds & percentage across wheels if moving flag is tracked
    moving_secs = max(
        (w["rows_moving"] for w in wheels.values() if w.get("has_moving_flag")),
        default=None,
    )
    max_online_rows = max((w["rows_online"] for w in wheels.values()), default=0)
    moving_pct = (
        round(100.0 * moving_secs / max_online_rows)
        if (moving_secs is not None and max_online_rows > 0)
        else None
    )

    # Active alarm transitions (YELLOW / RED only)
    active_alarms = [
        al for al in (data.get("alarms") or [])
        if isinstance(al, dict) and str(al.get("severity") or "").upper() in ("YELLOW", "RED")
    ]

    return {
        "wheel_eval": wheel_eval,
        "axle_rows": axle_rows,
        "overall": overall,
        "monitored_wheel_count": len(monitored_wheels),
        "monitored_axle_count": len([a for a in axle_rows if a["status"] != "OFFLINE"]),
        "moving_secs": moving_secs,
        "moving_pct": moving_pct,
        "max_online_rows": max_online_rows,
        "active_alarms": active_alarms,
        "temp_active": temp_active,
    }


def _render_rig_svg(eval_info):
    """Render a crisp, flat, datasheet-style horizontal top-down SVG of tractor & trailer axles."""
    wheel_eval = eval_info["wheel_eval"]
    present_axles = {a["code"] for a in eval_info["axle_rows"]}
    has_tractor = any(ax in present_axles for ax in ("T1", "T2"))
    has_trailer = any(ax in present_axles for ax in ("P1", "P2", "P3"))

    # Default to tractor layout if only unmapped sensors exist
    if not has_tractor and not has_trailer:
        has_tractor = True

    def _wheel_tile(cx, cy, wh_code, is_lift_unmonitored=False):
        we = wheel_eval.get(wh_code)
        label = _wheel_short_ua(wh_code)
        if we is None:
            fill = "#ffffff"
            stroke = "#94a3b8"
            dash = ' stroke-dasharray="3,2"'
            txt_col = "#94a3b8"
            sym = "·" if is_lift_unmonitored else ""
        else:
            st = STATUS_STYLE[we["status"]]
            fill = st["fill"]
            stroke = st["border"]
            dash = "" if we["status"] != "OFFLINE" else ' stroke-dasharray="3,2"'
            txt_col = st["text"]
            sym = st["symbol"]

        w_box, h_box = 58, 22
        x = cx - w_box / 2
        y = cy - h_box / 2
        sub = ""
        if we is not None and we.get("temp_max") is not None:
            sub = f"{we['temp_max']:.0f}°"
        elif sym:
            sub = sym

        parts = [
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w_box}" height="{h_box}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"{dash}/>',
            f'<text x="{cx:.1f}" y="{cy + 3.5:.1f}" text-anchor="middle" '
            f'font-family="JetBrains Mono, Consolas, monospace" font-size="9" '
            f'font-weight="700" fill="{txt_col}">{_esc(label)}{(" " + _esc(sub)) if sub else ""}</text>',
        ]
        return "\n".join(parts)

    def _draw_axle(cx, ax_code, is_lift=False):
        y_top = 34
        y_bot = 98
        monitored = any(f"{ax_code}-{s}" in wheel_eval for s in ("L", "R"))
        line_col = "#121212" if monitored else "#cbd5e1"
        line_w = "2" if monitored else "1.2"
        dash = "" if monitored else ' stroke-dasharray="3,2"'
        out = [
            f'<line x1="{cx}" y1="{y_top + 11}" x2="{cx}" y2="{y_bot - 11}" '
            f'stroke="{line_col}" stroke-width="{line_w}"{dash}/>',
            f'<circle cx="{cx}" cy="66" r="3" fill="{("#c2410c" if monitored else "#cbd5e1")}"/>',
            _wheel_tile(cx, y_top, f"{ax_code}-L", is_lift_unmonitored=(is_lift and not monitored)),
            _wheel_tile(cx, y_bot, f"{ax_code}-R", is_lift_unmonitored=(is_lift and not monitored)),
        ]
        if is_lift and not monitored:
            out.append(
                f'<text x="{cx}" y="121" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
                f'font-size="8" fill="#63635d">підйомна</text>'
            )
        return "\n".join(out)

    svg_parts = []
    vb_w = 680
    vb_h = 128

    # Side labels on far left
    svg_parts.append(
        '<text x="8" y="37" font-family="Segoe UI, Arial, sans-serif" font-size="8.5" '
        'font-weight="700" fill="#63635d">ЛІВИЙ</text>'
        '<text x="8" y="101" font-family="Segoe UI, Arial, sans-serif" font-size="8.5" '
        'font-weight="700" fill="#63635d">ПРАВИЙ</text>'
        '<text x="8" y="69" font-family="Segoe UI, Arial, sans-serif" font-size="8" '
        'fill="#63635d">← РУХ</text>'
    )

    if has_tractor and has_trailer:
        # Tractor chassis (x: 68..268), wireless link (276..356), trailer chassis (364..664)
        svg_parts.append(
            '<rect x="68" y="47" width="198" height="38" fill="#f4f4f1" stroke="#121212" stroke-width="1.5"/>'
            '<line x1="94" y1="47" x2="94" y2="85" stroke="#c9c9c2" stroke-width="1"/>'
            '<text x="167" y="15" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
            'font-size="9.5" font-weight="700" fill="#121212" letter-spacing="0.06em">ТЯГАЧ</text>'
        )
        svg_parts.append(_draw_axle(118, "T1"))
        svg_parts.append(_draw_axle(216, "T2"))

        # Hitch / wireless link
        svg_parts.append(
            '<line x1="266" y1="66" x2="364" y2="66" stroke="#0369a1" stroke-width="1.5" stroke-dasharray="4,3"/>'
            '<text x="315" y="59" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
            'font-size="8" font-weight="700" fill="#0369a1">ЗВ\'ЯЗОК</text>'
        )

        # Trailer chassis
        svg_parts.append(
            '<rect x="364" y="45" width="300" height="42" fill="#f4f4f1" stroke="#121212" stroke-width="1.5"/>'
            '<text x="514" y="15" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
            'font-size="9.5" font-weight="700" fill="#121212" letter-spacing="0.06em">НАПІВПРИЧІП</text>'
        )
        svg_parts.append(_draw_axle(434, "P1", is_lift=True))
        svg_parts.append(_draw_axle(518, "P2"))
        svg_parts.append(_draw_axle(602, "P3"))
    elif has_tractor:
        # Centered tractor chassis
        svg_parts.append(
            '<rect x="160" y="46" width="360" height="40" fill="#f4f4f1" stroke="#121212" stroke-width="1.5"/>'
            '<line x1="206" y1="46" x2="206" y2="86" stroke="#c9c9c2" stroke-width="1"/>'
            '<text x="340" y="15" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
            'font-size="9.5" font-weight="700" fill="#121212" letter-spacing="0.06em">ТЯГАЧ / АВТОМОБІЛЬ</text>'
        )
        svg_parts.append(_draw_axle(250, "T1"))
        svg_parts.append(_draw_axle(430, "T2"))
    else:
        # Centered trailer chassis
        svg_parts.append(
            '<rect x="150" y="45" width="390" height="42" fill="#f4f4f1" stroke="#121212" stroke-width="1.5"/>'
            '<text x="345" y="15" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" '
            'font-size="9.5" font-weight="700" fill="#121212" letter-spacing="0.06em">НАПІВПРИЧІП</text>'
        )
        svg_parts.append(_draw_axle(240, "P1", is_lift=True))
        svg_parts.append(_draw_axle(350, "P2"))
        svg_parts.append(_draw_axle(460, "P3"))

    inner = "\n".join(svg_parts)
    return (
        f'<svg viewBox="0 0 {vb_w} {vb_h}" width="100%" class="rig-svg" '
        f'role="img" aria-label="Схема контрольованих осей і коліс">\n{inner}\n</svg>'
    )


def _build_recommendations(data, eval_info, custom_notes=None):
    """Build concise, honest, mechanic-friendly Ukrainian bullet points."""
    bullets = []
    axle_rows = eval_info["axle_rows"]
    wheel_eval = eval_info["wheel_eval"]
    active_alarms = eval_info["active_alarms"]

    if eval_info["monitored_wheel_count"] == 0:
        bullets.append(
            "Запис не містить активних вимірювань із датчиків — перевірте живлення блока та підключення кабелю перед повторним заїздом."
        )
        if custom_notes:
            bullets.append(f"Примітка інженера: {custom_notes}")
        return bullets

    # 1. Explicit alarm events (deduplicated nicely, capped at 3 lines to stay 1-page)
    alarmed_axles = set()
    if active_alarms:
        shown = 0
        for al in active_alarms[:3]:
            t_hm = _format_time_hm(al.get("t"))
            sev = str(al.get("severity") or "").upper()
            sev_ua = "Критичне попередження" if sev == "RED" else "Попередження"
            wh_raw = str(al.get("wheel") or "").strip()
            wh_ua = _wheel_name_ua(wh_raw)
            if "-" in wh_raw:
                alarmed_axles.add(wh_raw.rsplit("-", 1)[0])
            else:
                alarmed_axles.add(wh_raw)
            # Pick the most informative non-filter reason for that wheel if available
            wh_reasons = (data.get("wheel_reasons") or {}).get(wh_raw) or {}
            reason_code = next((r for r in wh_reasons if r not in FILTER_REASONS), None)
            if reason_code:
                bullets.append(f"{t_hm} · {sev_ua} ({wh_ua}): {_reason_plain_ua(reason_code)}.")
            else:
                bullets.append(f"{t_hm} · {sev_ua}: {wh_ua}.")
            shown += 1
        if len(active_alarms) > shown:
            cnt = len(active_alarms)
            bullets.append(
                f"Загалом за рейс зафіксовано {cnt} {_plural_uk(cnt, 'спрацювання', 'спрацювання', 'спрацювань')} попереджень."
            )
    else:
        # Check if any axle/wheel had elevated status even without session.json alarms
        flagged_wheels = [
            (wh, we) for wh, we in wheel_eval.items() if we["status"] in ("YELLOW", "RED")
        ]
        imbalanced = [a for a in axle_rows if a["status"] in ("YELLOW", "RED")]
        if not imbalanced and not flagged_wheels:
            bullets.append(
                "Усі контрольовані колеса працювали рівномірно протягом усього заїзду — ознак заклинювання гальма або зносу підшипника не виявлено."
            )
        else:
            for wh, we in flagged_wheels[:2]:
                if we["reasons"]:
                    sev_word = "Критичне відхилення" if we["status"] == "RED" else "Звернути увагу"
                    bullets.append(
                        f"{sev_word} ({_wheel_name_ua(wh)}): {_reason_plain_ua(we['reasons'][0])}."
                    )
                    if "-" in wh:
                        alarmed_axles.add(wh.rsplit("-", 1)[0])

    # 2. Imbalance guidance for mechanic (only for axles not already detailed in an alarm bullet)
    for ax in axle_rows:
        if ax["code"] in alarmed_axles:
            continue
        if ax["ratio_eval"] is not None and ax["ratio_eval"] >= 2.20:
            side_word = "праве колесо" if ax["louder_side"] == "R" else (
                "ліве колесо" if ax["louder_side"] == "L" else "одне з коліс"
            )
            bullets.append(
                f"{ax['label']}: {side_word} мало помітно вищу вібрацію порівняно з парою (до {ax['ratio_eval']:.1f}×) — варто перевірити люфт підшипника та хід супорта."
            )

    # 3. Loose sensor check
    silent_wheels = [wh for wh, we in wheel_eval.items() if we["silent_issue"]]
    if silent_wheels:
        names = ", ".join(_wheel_name_ua(w) for w in silent_wheels[:2])
        bullets.append(
            f"На датчику ({names}) фіксувалося послаблення сигналу — перевірте щільність кріплення датчика на осі."
        )

    # 4. Positive note about filtered road bumps (potholes)
    potholes = int(data.get("pothole_events") or 0)
    if potholes > 0:
        ep_word = _plural_uk(potholes, "епізод", "епізоди", "епізодів")
        bullets.append(
            f"Система автоматично розпізнала та відфільтрувала дорожні удари / ями ({potholes} {ep_word}) без хибних тривог."
        )

    # 5. Honest disclosure when temperature was not connected (v1.1 vibration-only test)
    if not eval_info["temp_active"]:
        bullets.append(
            "Формат випробування: у цьому заїзді контролювалась вібрація коліс (датчики температури ступиць не підключались)."
        )

    # 6. Silent pilot mode disclosure
    if data.get("silent_mode"):
        bullets.append(
            "Запис виконано в тихому режимі збору даних (без звукових попереджень водію в кабіні)."
        )

    if custom_notes:
        bullets.append(f"Примітка: {custom_notes}")

    return bullets[:6]


def generate_client_report_html(
    session_dir,
    fleet=None,
    vehicle=None,
    route=None,
    notes=None,
    contact=None,
):
    """Build a standalone 1-page A4 Ukrainian client report (HTML) for a recorded drive."""
    data = report_mod.analyze_session(session_dir)
    eval_info = _evaluate_trip(data)
    dev = data.get("device") or {}

    doc_id = _doc_code(data)
    trip_date = _format_date_ua(data.get("started") or data.get("file_date"))
    t_start = _format_time_hm(data.get("started"))
    t_end = _format_time_hm(data.get("ended"))
    dur_str = _format_duration_plain(data.get("duration_s"))
    if t_start != "—" and t_end != "—":
        time_span = f"{t_start} – {t_end}"
    elif t_start != "—":
        time_span = t_start
    else:
        time_span = f"тривалість {dur_str}" if dur_str != "—" else "час не задано"

    # Friendly vehicle label (avoid exposing internal dev tags when clean override exists)
    raw_asset = (dev.get("tractorId") or dev.get("asset") or "").strip()
    vehicle_label = (vehicle or "").strip() or (raw_asset if raw_asset else "Тестовий транспортний засіб")
    fleet_label = (fleet or "").strip()
    route_label = (route or "").strip()
    contact_label = (contact or "").strip() or "WheelGuard · TechBIT (Львів) · wheelguard.pp.ua"

    overall = eval_info["overall"]
    ov_style = STATUS_STYLE[overall["status"]]
    temp_active = eval_info["temp_active"]
    mode_label = "Вібрація + температура" if temp_active else "Вібрація коліс"
    mode_sub = "обидва канали активні" if temp_active else "термодатчики не підключались"

    dur_s = data.get("duration_s")
    if eval_info["moving_secs"] is not None:
        # Real recordings run at ~1 Hz; if rows are sparser than duration, show share of trip in motion
        if dur_s and eval_info["max_online_rows"] > 0 and dur_s > eval_info["max_online_rows"] * 2.5:
            moving_sub = f"у русі: {eval_info['moving_pct']}% рейсу"
        else:
            moving_sub = f"у русі: {_format_duration_plain(eval_info['moving_secs'])}"
    else:
        moving_sub = f"час: {time_span}"

    alarms_cnt = len(eval_info["active_alarms"])
    alarms_label = "0" if alarms_cnt == 0 else str(alarms_cnt)
    alarms_sub = "без спрацювань" if alarms_cnt == 0 else "деталі нижче"

    axles_count = eval_info["monitored_axle_count"]
    wheels_count = eval_info["monitored_wheel_count"]
    axles_word = _plural_uk(axles_count, "вісь", "осі", "осей")
    wheels_word = _plural_uk(wheels_count, "колесо", "колеса", "коліс")

    # Meta pills line (Fleet / Vehicle / Route)
    meta_items = [f"<span><strong>Транспорт:</strong> {_esc(vehicle_label)}</span>"]
    if fleet_label:
        meta_items.insert(0, f"<span><strong>Автопарк:</strong> {_esc(fleet_label)}</span>")
    if route_label:
        meta_items.append(f"<span><strong>Маршрут:</strong> {_esc(route_label)}</span>")
    meta_html = ' <span class="sep">·</span> '.join(meta_items)

    # Axle table rows
    table_rows_html = []
    if not eval_info["axle_rows"]:
        colspan = 5 if temp_active else 4
        table_rows_html.append(
            f'<tr><td colspan="{colspan}" class="empty-cell">Немає даних із датчиків коліс у цьому записі.</td></tr>'
        )
    else:
        for ax in eval_info["axle_rows"]:
            st = STATUS_STYLE[ax["status"]]
            row_cls = "row-alert" if ax["status"] in ("YELLOW", "RED") else ""
            temp_td = f'<td class="mono">{_esc(ax["temp_text"] or "—")}</td>' if temp_active else ""
            table_rows_html.append(
                f'<tr class="{row_cls}">'
                f'<td><strong>{_esc(ax["label"])}</strong><div class="sub-cell">{_esc(ax["sides"])}</div></td>'
                f'<td>{_esc(ax["balance_text"])}</td>'
                f'{temp_td}'
                f'<td class="mono num">{ax["min_online"]:.0f}%</td>'
                f'<td><span class="badge" style="color:{st["text"]};background:{st["fill"]};border-color:{st["border"]};">'
                f'{_esc(st["symbol"])} {_esc(st["label"])}</span></td>'
                f'</tr>'
            )

    temp_th = "<th>Температура (пік)</th>" if temp_active else ""
    rig_svg = _render_rig_svg(eval_info)
    bullets = _build_recommendations(data, eval_info, custom_notes=(notes or "").strip() or None)
    bullets_html = "\n".join(f"<li>{_esc(b)}</li>" for b in bullets)

    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WheelGuard — Звіт пробного заїзду ({_esc(trip_date)})</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 10mm 12mm;
  }}
  * {{
    box-sizing: border-box;
    border-radius: 0 !important;
  }}
  html, body {{
    margin: 0;
    padding: 0;
    background: #f4f4f1;
    color: #121212;
    font-family: "Segoe UI", "Roboto", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
    line-height: 1.45;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  .toolbar {{
    max-width: 210mm;
    margin: 12px auto 0;
    padding: 10px 14px;
    background: #121212;
    color: #ffffff;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }}
  .toolbar-hint {{
    font-size: 12px;
    color: #d6d6d0;
  }}
  .btn-print {{
    appearance: none;
    border: 1.5px solid #ffffff;
    background: #c2410c;
    color: #ffffff;
    font-weight: 700;
    font-size: 12px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    padding: 7px 14px;
    cursor: pointer;
  }}
  .btn-print:hover {{
    background: #9a3412;
  }}
  .sheet {{
    width: 210mm;
    max-width: 100%;
    min-height: 277mm;
    margin: 12px auto 24px;
    background: #ffffff;
    border: 1px solid #c9c9c2;
    display: flex;
    flex-direction: column;
  }}
  .header-band {{
    background: #c2410c;
    color: #ffffff;
    padding: 10px 18px;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .brand {{
    display: flex;
    align-items: baseline;
    gap: 10px;
  }}
  .wordmark {{
    font-size: 18px;
    font-weight: 800;
    letter-spacing: 0.1em;
    text-transform: uppercase;
  }}
  .byline {{
    font-size: 11.5px;
    opacity: 0.9;
  }}
  .doc-ref {{
    text-align: right;
    font-family: "JetBrains Mono", "Cascadia Mono", Consolas, Menlo, monospace;
    font-size: 11px;
    line-height: 1.35;
  }}
  .doc-ref-label {{
    font-family: "Segoe UI", "Roboto", Arial, sans-serif;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    opacity: 0.9;
  }}
  .content {{
    padding: 13px 18px 10px;
    flex: 1 1 auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .title-row {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 14px;
    padding-bottom: 9px;
    border-bottom: 2px solid #121212;
  }}
  .title-block h1 {{
    margin: 0 0 4px;
    font-size: 19px;
    font-weight: 800;
    line-height: 1.15;
    letter-spacing: -0.02em;
    color: #121212;
  }}
  .meta-line {{
    font-size: 12px;
    color: #3d3d3a;
  }}
  .meta-line strong {{
    color: #121212;
  }}
  .sep {{
    color: #c9c9c2;
    margin: 0 4px;
  }}
  .verdict-box {{
    flex: 0 0 auto;
    border: 2px solid {ov_style["border"]};
    background: {ov_style["fill"]};
    color: {ov_style["text"]};
    padding: 7px 12px;
    text-align: right;
    min-width: 175px;
  }}
  .verdict-stamp {{
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.07em;
    text-transform: uppercase;
  }}
  .verdict-date {{
    margin-top: 2px;
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 11px;
    color: #3d3d3a;
  }}
  .summary-note {{
    background: #f4f4f1;
    border-left: 3px solid {ov_style["border"]};
    padding: 8px 12px;
    font-size: 12.5px;
    color: #121212;
  }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    border-top: 2px solid #121212;
    border-bottom: 1px solid #c9c9c2;
  }}
  .kpi-cell {{
    padding: 7px 9px;
    border-right: 1px solid #c9c9c2;
  }}
  .kpi-cell:last-child {{
    border-right: none;
  }}
  .kpi-label {{
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: #63635d;
    margin-bottom: 3px;
  }}
  .kpi-value {{
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 15px;
    font-weight: 700;
    color: #121212;
    font-variant-numeric: tabular-nums;
  }}
  .kpi-value-sm {{
    font-family: "Segoe UI", "Roboto", Arial, sans-serif;
    font-size: 13.5px;
    font-weight: 700;
    color: #121212;
  }}
  .kpi-sub {{
    font-size: 10.5px;
    color: #63635d;
    margin-top: 2px;
  }}
  .section-head {{
    display: flex;
    align-items: baseline;
    gap: 8px;
    margin: 0 0 5px;
  }}
  .sec-num {{
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 11.5px;
    font-weight: 700;
    color: #b13c0b;
  }}
  .sec-title {{
    font-size: 13px;
    font-weight: 800;
    letter-spacing: -0.01em;
    color: #121212;
    text-transform: uppercase;
  }}
  .diagram-frame {{
    border: 1px solid #c9c9c2;
    background: #ffffff;
    padding: 6px 10px 5px;
  }}
  .rig-svg {{
    display: block;
    height: 108px;
  }}
  .legend {{
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    margin-top: 5px;
    padding-top: 5px;
    border-top: 1px solid #e6e6e1;
    font-size: 10.5px;
    color: #63635d;
  }}
  .legend-item {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }}
  .dot {{
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 9999px !important;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    border-top: 2px solid #121212;
    border-bottom: 1.5px solid #121212;
    font-size: 12px;
  }}
  th {{
    background: #e6e6e1;
    color: #121212;
    text-align: left;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    padding: 6px 8px;
    border-bottom: 1px solid #c9c9c2;
  }}
  td {{
    padding: 5.5px 8px;
    border-bottom: 1px solid #c9c9c2;
    color: #3d3d3a;
    vertical-align: middle;
  }}
  tr:last-child td {{
    border-bottom: none;
  }}
  tr.row-alert td {{
    background: #fbece4;
  }}
  .sub-cell {{
    font-size: 10.5px;
    color: #63635d;
  }}
  .mono {{
    font-family: "JetBrains Mono", Consolas, monospace;
    font-variant-numeric: tabular-nums;
  }}
  .num {{
    text-align: right;
    white-space: nowrap;
  }}
  th.num {{
    text-align: right;
  }}
  .empty-cell {{
    text-align: center;
    color: #63635d;
    padding: 14px;
  }}
  .badge {{
    display: inline-block;
    border: 1.5px solid;
    padding: 2px 7px;
    font-size: 10.5px;
    font-weight: 700;
    white-space: nowrap;
  }}
  .notes-list {{
    margin: 0;
    padding: 0;
    list-style: none;
    border-top: 1px solid #c9c9c2;
  }}
  .notes-list li {{
    position: relative;
    padding: 4.5px 0 4.5px 14px;
    border-bottom: 1px solid #e6e6e1;
    font-size: 11.5px;
    line-height: 1.4;
    color: #3d3d3a;
  }}
  .notes-list li:last-child {{
    border-bottom: none;
  }}
  .notes-list li::before {{
    content: "";
    position: absolute;
    left: 0;
    top: 10px;
    width: 6px;
    height: 6px;
    background: #121212;
  }}
  .footer-band {{
    margin-top: auto;
    background: #121212;
    color: #e6e6e1;
    padding: 9px 18px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 14px;
    font-size: 10px;
    line-height: 1.35;
  }}
  .footer-disclaimer {{
    color: #c9c9c2;
    max-width: 68%;
  }}
  .footer-contact {{
    text-align: right;
    font-family: "JetBrains Mono", Consolas, monospace;
    color: #fb923c;
    font-weight: 600;
    max-width: 34%;
  }}
  @media print {{
    html, body {{
      background: #ffffff;
    }}
    .toolbar {{
      display: none !important;
    }}
    .sheet {{
      width: auto;
      min-height: 0;
      margin: 0;
      border: none;
    }}
  }}
</style>
</head>
<body>
  <div class="toolbar">
    <div class="toolbar-hint">У вікні друку оберіть «Зберегти як PDF» — звіт оформлено рівно на 1 аркуш A4.</div>
    <button type="button" class="btn-print" onclick="window.print()">Зберегти в PDF / Друк</button>
  </div>

  <main class="sheet">
    <header class="header-band">
      <div class="brand">
        <span class="wordmark">WHEELGUARD</span>
        <span class="byline">by TechBIT</span>
      </div>
      <div class="doc-ref">
        <div class="doc-ref-label">Звіт пробного заїзду</div>
        <div>{_esc(doc_id)} · {_esc(trip_date)}</div>
      </div>
    </header>

    <div class="content">
      <section class="title-row">
        <div class="title-block">
          <h1>Стан коліс за підсумками пробного заїзду</h1>
          <div class="meta-line">{meta_html}</div>
        </div>
        <div class="verdict-box">
          <div class="verdict-stamp">{_esc(overall["title"])}</div>
          <div class="verdict-date">{_esc(trip_date)} · {_esc(time_span)}</div>
        </div>
      </section>

      <div class="summary-note">{_esc(overall["summary"])}</div>

      <section class="kpi-grid" aria-label="Ключові показники заїзду">
        <div class="kpi-cell">
          <div class="kpi-label">Тривалість</div>
          <div class="kpi-value">{_esc(dur_str)}</div>
          <div class="kpi-sub">{_esc(moving_sub)}</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-label">Під контролем</div>
          <div class="kpi-value">{axles_count} {axles_word}</div>
          <div class="kpi-sub">{wheels_count} {wheels_word}</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-label">Контроль у заїзді</div>
          <div class="kpi-value-sm">{_esc(mode_label)}</div>
          <div class="kpi-sub">{_esc(mode_sub)}</div>
        </div>
        <div class="kpi-cell">
          <div class="kpi-label">Попередження</div>
          <div class="kpi-value">{_esc(alarms_label)}</div>
          <div class="kpi-sub">{_esc(alarms_sub)}</div>
        </div>
      </section>

      <section>
        <h2 class="section-head">
          <span class="sec-num">01</span>
          <span class="sec-title">Схема контрольованих осей</span>
        </h2>
        <div class="diagram-frame">
          {rig_svg}
          <div class="legend">
            <span class="legend-item"><span class="dot" style="background:#047857;"></span>Норма</span>
            <span class="legend-item"><span class="dot" style="background:#d97706;"></span>Звернути увагу</span>
            <span class="legend-item"><span class="dot" style="background:#dc2626;"></span>Потрібен огляд</span>
            <span class="legend-item"><span class="dot" style="background:#94a3b8;"></span>Без датчика / немає зв'язку</span>
          </div>
        </div>
      </section>

      <section>
        <h2 class="section-head">
          <span class="sec-num">02</span>
          <span class="sec-title">Результати по осях</span>
        </h2>
        <table>
          <thead>
            <tr>
              <th>Вісь</th>
              <th>Баланс осі (Ліве / Праве)</th>
              {temp_th}
              <th class="num">Сигнал</th>
              <th>Стан</th>
            </tr>
          </thead>
          <tbody>
            {"".join(table_rows_html)}
          </tbody>
        </table>
      </section>

      <section>
        <h2 class="section-head">
          <span class="sec-num">03</span>
          <span class="sec-title">Висновки та рекомендації для механіка</span>
        </h2>
        <ul class="notes-list">
          {bullets_html}
        </ul>
      </section>
    </div>

    <footer class="footer-band">
      <div class="footer-disclaimer">
        Звіт сформовано автоматично за даними пробного заїзду. Система WheelGuard вимірює стан коліс і попереджає про відхилення, та не замінює плановий огляд вузлів у гаражі.
      </div>
      <div class="footer-contact">{_esc(contact_label)}</div>
    </footer>
  </main>
</body>
</html>
"""


def write_client_report(
    session_dir,
    out_path=None,
    fleet=None,
    vehicle=None,
    route=None,
    notes=None,
    contact=None,
):
    """Generate and save client_report.html for a USB session dir or microSD CSV. Returns path."""
    doc = generate_client_report_html(
        session_dir,
        fleet=fleet,
        vehicle=vehicle,
        route=route,
        notes=notes,
        contact=contact,
    )
    if out_path:
        target = os.path.abspath(os.path.expanduser(out_path))
    else:
        resolved = report_mod.resolve_input_source(session_dir)
        if resolved and resolved["kind"] == "sd" and resolved.get("stem"):
            target = os.path.join(resolved["base_dir"], f"{resolved['stem']}_client_report.html")
        else:
            base = resolved["base_dir"] if resolved else os.path.abspath(os.path.expanduser(session_dir))
            target = os.path.join(base, "client_report.html")
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(doc)
    return target
