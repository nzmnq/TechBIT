#!/usr/bin/env python3
"""Чистий BOM TechBIT v2 для закупівлі: лише те, що справді купуємо на один автопоїзд.

  python scripts/make_bom_clean.py [інший_файл.xlsx]

Пише docs/v2-bom-clean.xlsx. Склад: два основні модулі (тягач і причіп), кожен міряє 4 колеса, без шини CAN
і без LTE, термопари на ADS1118; один пристрій з екраном і LTE у прикурювачі.
Деталі на платі (позиції й кількості) бере з переліку, вивантаженого зі схеми:
kicad/main_module_v2/output/main_module_v2_bom.csv. Змінилася схема — вивантажити його знову і запустити скрипт.
Ціни, магазини й усе, що поза платою, бере з make_bom_xlsx.py (variant_lines, lte=False).
Порівнянь і деталей DNP тут немає.
"""
import csv
import math
import os
import re
import sys

import make_bom_xlsx as X
from make_bom_xlsx import B, Alignment, Font, Workbook, get_column_letter

OUT = os.path.join(B.ROOT, "docs", "v2-bom-clean.xlsx")
SCHEMATIC = os.path.join(B.ROOT, "kicad", "main_module_v2", "output", "main_module_v2_bom.csv")
HEADERS = {"2": B.HEADER_2[0], "3": B.HEADER_3[0], "5": B.HEADER_5[0]}      # контактів -> клемник на плату
PLUGS = {B.PLUG_2[0]: B.HEADER_2[0], B.PLUG_3[0]: B.HEADER_3[0], B.PLUG_5[0]: B.HEADER_5[0]}
SUM, CAB = "Підсумок", "Пристрій у кабіні"
TABS = [X.SMD, X.ICS, X.CONN, X.PARTS, X.CONSUM]
N = X.TRAIN
RED = Font(name="Arial", size=10, color="C00000", bold=True)

HEAD = ["№", "Деталь", "Номінал / тип", "Тип виробника", "Корпус", "Позиції на платі", "На один модуль",
        "На автопоїзд", "Од.", "Ціна за од., грн", "Сума, грн", "Мін. партія", "Купити", "До сплати, грн",
        "Де купити", "Запасний варіант", "Примітка"]
WIDTH = [5, 36, 30, 24, 15, 30, 10, 11, 8, 11, 12, 9, 10, 12, 46, 40, 70]
COL = {name: get_column_letter(n) for n, name in enumerate(HEAD, 1)}
MID = {"№", "На один модуль", "На автопоїзд", "Од.", "Мін. партія", "Купити"}
MONEY = {"Ціна за од., грн", "Сума, грн", "До сплати, грн"}

RG58 = "Кабель RG58 з роз'ємами SMA"
RG58_10M = 534.69                        # AliExpress, той самий лот, 10 м
NAMES = {"C524806": "Понижувач 9–36 В → 5 В"}
VALUES = {
    "Кабель 2 жили в екрані": "≈ 3 м на колесо", "Подовжувальний провід термопари типу K": "≈ 3 м на колесо",
    "Гофра на два кабелі": "≈ 3 м на колесо", "Карта microSD промислова": "32 ГБ",
    "Хомут з нержавійки з гумовою прокладкою": "під місце кріплення на рамі",
    "Корпус друкований, ASA або PC": "≈ 160 × 160 × 50 мм, з ущільнювачем",
}
LENGTH = "Довжина — припущення (модуль на рамі між осями): поміряти на машині."
HEADER = "Аналог Phoenix — 15EDGRM-3.5, кутовий, з фланцем. Звірити з посадковим місцем на зразку."
PLUG = "Аналог Phoenix — 15EDGKNM-3.5, пружинна, з фланцем."
NOTES = {                                # замість приміток, які описували стару схему
    "C164170": "Не знайдено в трьох магазинах. Шукати Molex 47219-2001 у TME, Farnell або Mouser.",
    "C85980": "Не знайдено в трьох магазинах. Шукати GRM1885C1H472JA01D у TME, Farnell або Mouser. X7R не підходить.",
    B.HEADER_3[0]: "Живлення. " + HEADER,
    B.HEADER_5[0]: "По одному на колесо: датчик детонації і термопара разом. " + HEADER,
    B.PLUG_3[0]: "Живлення. " + PLUG,
    B.PLUG_5[0]: "По одній на колесо: датчик детонації і термопара разом. " + PLUG,
    "Гермоввід M16 зі вставкою на 2 кабелі": "По одному на колесо. На Prom вставка на один кабель: шукати на два.",
    "Гермоввід M12": "Кабель живлення.",
    "Хомут з нержавійки з гумовою прокладкою": "Розмір поміряти на рамі. Або болти M6.",
    "Перехідник U.FL → SMA на корпус": "Від модуля ESP32-S3 до роз'єму антени 2,4 ГГц у стінці корпусу.",
    "Корпус друкований, ASA або PC": "Друк на замовлення, ціни немає. Розмір уточнити: плата 100 × 100 мм, клемники з трьох боків.",
    B.STENCIL_NAME: "Разом із платами в JLCPCB: Stencil → Order together with PCB, Framework — No, Top only.",
    B.PASTE_NAME: "Однієї банки 35 г вистачає на всі плати. Пасту на 138 °C не брати: на вібрації ненадійна.",
    "Кабель 2 жили в екрані": "Датчик детонації → модуль. " + LENGTH,
    "Подовжувальний провід термопари типу K": "Термопара → модуль. " + LENGTH,
    "Гофра на два кабелі": LENGTH,
    "Наконечники НШВИ": "5 проводів на колесо і 3 на живлення.",
    "Лак захисний для плати": "Балона вистачає на всі плати.",
    "Термопара K шайбова під болт M8": "Отвір 8 мм. Омметром перевірити, що спай ізольований від шайби (> 10 МОм).",
    "Датчик детонації ВАЗ 2112-3855020": "По одному на колесо. Є і в магазинах автозапчастин.",
    "Антена 2,4 ГГц типу «шайба»": "Тягач: на рамі за кабіною. Причіп: на передній стінці.",
    "Карта microSD промислова": "Підробок багато: надійніше взяти в місцевому магазині.",
}
TO_FIND = {"C164170", "C85980"}

# Деталі, які є лише в основному модулі: у make_bom_xlsx.py їх немає, бо там старі плати.
# номер LCSC -> (назва, номінал, тип виробника, корпус, (ціна, найменша партія, звідки), примітка)
OWN = {
    "C438213": ("TVS 36 В двонапрямлений", "SMCJ36CA", "SMCJ36CA", "SMC (DO-214AB)", (12.00, 6, "Prom, LeChat"),
                "Саме CA, а не A: двонапрямлений. Шість штук, щоб разом із PCM1808 набрати 500 грн, найменше "
                "замовлення у продавця."),
    "C72481": ("Конденсатор електролітичний", "100u/63V", "EEEFK1J101P", "SMD 10 × 10 мм",
               (43.01, 10, X.RM_NET.split(",")[0] + ", під замовлення 14–30 днів"),
               "У схемі RVT1J101M1010; тут Panasonic того самого розміру. Не менше ніж 63 В."),
    "C15127": ("P-канальний MOSFET", "AO3401A", "AO3401A", "SOT-23", (3.00, 34, "Prom, Магазин Радіодеталей"),
               "Ключ живлення карти. 34 шт, бо найменше замовлення у продавця 100 грн. Вигідніше взяти там, де "
                "купуєте ще щось."),
    "C17900": ("Резистор 1206, 200 В", "100k/200V", "1206W4F1003T5E", "1206", (0.45, 200, X.RM_NET),
               "Вхід запалення KL15: саме 1206, у 0603 допустима напруга лише 75 В."),
    "C22967": ("Резистор 0603", "27k 1%", "0603WAF2702T5E", "0603", X.from_book(), ""),
}
X.SMD_BUY.update({code: part[4] for code, part in OWN.items()})
X.PROM_SELLER.update({"C438213": "LeChat", "C15127": "Магазин Радіодеталей"})
X.PROM.update({"C438213": X.prom("/ua/p3080478187-smcj36ca-dvunapravlennyj-smt.html", "SMCJ36CA, LeChat — 12 грн"),
               "C15127": X.prom("/ua/p756265816-ao3401a-tranzistor-mosfet.html", "AO3401A — 3 грн")})
X.RADIOMAG.update({
    "C72481": X.rm("/product/100uf-63v-10x10-2mm-smd-eeefk1j101p_103019.html", "EEEFK1J101P", "під замовлення, 14–30 днів"),
    "C17900": X.rm("/product/100-kohm-1-0-25w-200v-1206-rc1206fr-100kr-hitano-rezystor-smd_38999.html",
                   "100 kOhm 1% 1206", "усього 2489 шт"),
    "C22967": X.rm("/product/27-kohm-1-0-1w-75v-0603-rc0603fr-0727kl-yageo-rezystor-smd_182705.html",
                   "27 kOhm 1% 0603", "усього 12660 шт")})
RM_VAT = 1 + X.VAT                        # РадіоМаг показує ціни без ПДВ, а платимо з ПДВ


def on_board():
    """Деталі зі схеми: {номер LCSC або назва клемника: [позиції]}, без DNP."""
    parts = {}
    with open(SCHEMATIC, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["DNP"]:
                continue
            pins = re.search(r"PhoenixContact_MC_1,5_(\d+)-GF", row["Footprint"])
            key = row["LCSC"] or (HEADERS.get(pins.group(1)) if pins else None)
            if not key:
                raise SystemExit(f"{row['Refs']} ({row['Value']}): немає номера LCSC")
            refs = []
            for part in row["Refs"].split(","):
                first, _, last = part.partition("-")
                head, n = B.ref_key(first)
                refs += [f"{head}{i}" for i in range(n, (B.ref_key(last)[1] if last else n) + 1)]
            if len(refs) != int(row["Qty"]):
                raise SystemExit(f"{row['Refs']}: позицій {len(refs)}, а в колонці Qty — {row['Qty']}")
            parts.setdefault(key, []).extend(refs)
    return parts


def module_lines(rows):
    """Рядки variant_lines, де кількість деталей на платі й вилок узято зі схеми."""
    parts, out, used = on_board(), [], {"C55347"}        # ADS1118 додаємо окремим рядком
    for item, sheet, r, now, new, why in X.variant_lines(rows, lte=False):
        key = item["shop"]
        if key in PLUGS:
            new = len(parts.get(PLUGS[key], []))
        elif item["refs"]["comm"] or item["refs"]["axle"]:
            new = len(parts.get(key, []))
            used.add(key)
        out.append((item, sheet, r, now, new, why))
    for code, (name, value, mpn, package, _buy, note) in OWN.items():
        if code in parts:
            NOTES.setdefault(code, note)
            used.add(code)
            item = {"shop": code, "name": name, "value": value, "mpn": mpn, "package": package, "unit": "шт.", "who": B.STENCIL,
                    "refs": {"axle": [], "comm": parts[code]}, "qty": {"axle": 0, "comm": len(parts[code])},
                    "open": False, "est": "", "notes": []}
            out.append((item, X.SMD, 0, 0, len(parts[code]), ""))
    lost = set(parts) - used
    if lost:
        raise SystemExit("у таблиці немає деталей зі схеми: " + ", ".join(f"{k} ({parts[k][0]})" for k in lost))
    return out, parts


def clean_rows():
    """{вкладка: [рядок]} — лише деталі, які лишилися; кількості на модуль і на автопоїзд."""
    rows = X.collect()
    lines, parts = module_lines(rows)
    out = {tab: [] for tab in TABS}
    book = []
    for item, sheet, _r, _now, new, _why in lines:
        key, fixed = item["shop"], item["shop"] in X.BUY_FIXED
        by_place = item["open"] and not new and not fixed
        if not new and not fixed and not by_place or key in X.CAB_OFF and not new:
            continue
        price, source = X.price_of(item)
        lot = X.lot_of(item)
        if lot == X.FROM_BOOK:
            book.append(item["value"])
        base = {"name": NAMES.get(key, item["name"]), "value": VALUES.get(key, item["value"]), "mpn": item["mpn"],
                "package": item["package"], "refs": parts.get(key, []),
                "qty": new, "train": N * new, "unit": item["unit"] or "шт.", "price": price, "lot": lot,
                "source": source, "key": key, "fixed": X.BUY_FIXED[key][0] if fixed else None,
                "by_place": by_place, "note": NOTES.get(key, X.BUY_NOTE.get(key, ""))}
        if key == RG58:                  # на тягачі 5 м, на причепі 10 м: дві різні ціни
            note = "Поміряти на машині. Хомут не далі 10 см від роз'єму корпусу."
            out[sheet].append(dict(base, value="≈ 5 м, тягач", qty=None, train=1, note=note,
                                   source="AliExpress: варіант 5 м"))
            out[sheet].append(dict(base, value="≈ 10 м, причіп", qty=None, train=1, price=RG58_10M, note=note,
                                   source="AliExpress: варіант 10 м"))
            continue
        if key == B.STENCIL_NAME:        # один на замовлення плат, а не на модуль
            base.update(qty=None, train=1, source="JLCPCB, у замовленні плат: ціна на вкладці «Підсумок»")
        if fixed:
            base["source"] = "Prom, Vrazlet"
        out[sheet].append(base)
    ads = X.ADS
    out[X.ICS].append({"name": ads["name"], "value": ads["value"], "mpn": ads["mpn"], "package": ads["package"],
                       "refs": parts["C55347"], "qty": len(parts["C55347"]), "train": N * len(parts["C55347"]), "unit": "шт.",
                       "price": X.ADS_PRICE, "lot": X.ADS_LOT, "source": "РадіоМаг: під замовлення, 21–31 день",
                       "key": "ADS1118", "fixed": None, "by_place": False,
                       "note": "Один чіп на дві термопари одного боку плати. На AliExpress "
                               "дешевше, але оригінальність не гарантована."})
    out[X.SMD].sort(key=lambda it: B.ref_key(it["refs"][0]) if it["refs"] else ("ZZ", 0))
    for items in out.values():
        for it in items:
            if it["source"].startswith("РадіоМаг") and it["price"] is not None:
                it["price"] = round(it["price"] * RM_VAT, 2)
            if it["key"] == "C25804":
                it["note"] = f"На автопоїзд {it['train']} шт, у книзі лише 25 на номінал: брати в РадіоМазі."
            if it["lot"] == X.FROM_BOOK:
                it["note"] = "Беремо з книги резисторів (вкладка «Розхідні матеріали»)."
                if it["train"] > 25:
                    raise SystemExit(f"{it['value']}: у книзі лише 25 шт, а треба {it['train']}")
            if it["fixed"]:
                it["note"] = "Одна на всі плати. З неї беремо номінали " + ", ".join(book) + "."
    return out


def shops(it):
    """(текст, посилання) основного магазину і запасного."""
    key = it["key"]
    if key == "ADS1118":
        found = {"РадіоМаг": X.ADS["links"][0][:2], "AliExpress": X.ADS["links"][1]}
    else:
        rm = X.RADIOMAG.get(key)
        found = {"РадіоМаг": rm[:2] if rm else None, "Prom": X.PROM.get(key), "AliExpress": X.ALI.get(key)}
    main = next((s for s in ("РадіоМаг", "Prom", "AliExpress") if it["source"].startswith(s)), None)
    if key in TO_FIND:
        return ("не знайдено, ціна — оцінка", None), None
    if main is None:
        return (it["source"], None), None
    link = found.get(main)
    if it["lot"] == X.FROM_BOOK:
        link = X.PROM.get(B.RESISTOR_BOOK) or link
        return ("Prom, Vrazlet: книга резисторів", link[0] if link else None), None
    spare = None
    for shop in ("РадіоМаг", "Prom", "AliExpress"):
        target = found.get(shop)
        if shop != main and target and "/search" not in target[0] and "wholesale-" not in target[0]:
            stock = X.RADIOMAG[key][2] if shop == "РадіоМаг" and key in X.RADIOMAG else ""
            if "немає в наявності" in stock or "надходження" in stock or "під замовлення" in stock:
                continue
            spare = (f"{shop}: {target[1]}", target[0])
            break
    return (it["source"], link[0] if link else None), spare


def put(ws, r, c, value, font=X.FONT, align=X.WRAP, fmt=None, fill=None):
    cell = ws.cell(row=r, column=c, value=value)
    cell.font, cell.alignment, cell.border = font, align, X.BORDER
    if fmt:
        cell.number_format = fmt
    if fill:
        cell.fill = fill
    return cell


RIGHT = Alignment(vertical="top", horizontal="right")


def header(ws, r, names):
    for c, name in enumerate(names, 1):
        put(ws, r, c, name, X.HEAD_FONT, X.CENTER, fill=X.HEAD_FILL)


def page(ws, freeze):
    ws.freeze_panes = freeze
    ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def write_tab(ws, items):
    header(ws, 1, HEAD)
    ws.row_dimensions[1].height = 32
    for n, width in enumerate(WIDTH, 1):
        ws.column_dimensions[get_column_letter(n)].width = width
    for n, it in enumerate(items, 1):
        r = n + 1
        ref = lambda name: f"{COL[name]}{r}"
        main, spare = shops(it)
        refs = B.compress(it["refs"]) if it["refs"] else ""
        priced = it["price"] is not None and not it["by_place"]
        row = {"№": n, "Деталь": it["name"], "Номінал / тип": it["value"] or None, "Тип виробника": it["mpn"] or None,
               "Корпус": it["package"] or None, "Позиції на платі": refs or None, "Од.": it["unit"],
               "На один модуль": it["qty"], "На автопоїзд": it["train"] if it["qty"] is None
               else f"={ref('На один модуль')}*'{SUM}'!$B${CARS_ROW}", "Примітка": it["note"] or None,
               "Де купити": main[0], "Запасний варіант": spare[0] if spare else None}
        if it["fixed"]:
            row.update({"На один модуль": None, "На автопоїзд": 1, "Ціна за од., грн": it["fixed"], "Сума, грн": 0,
                        "Мін. партія": 1, "Купити": 1, "До сплати, грн": f"={ref('Купити')}*{ref('Ціна за од., грн')}"})
        elif it["by_place"]:
            row.update({"На один модуль": None, "На автопоїзд": "за місцем"})
        elif priced:
            row["Ціна за од., грн"] = round(it["price"], 2) if it["key"] not in TO_FIND else \
                f"={X.EST_USD[it['key']]}*'{SUM}'!$B${RATE_ROW}"
            row["Сума, грн"] = f"={ref('На автопоїзд')}*{ref('Ціна за од., грн')}"
            if it["lot"] == X.FROM_BOOK:
                row["Купити"], row["До сплати, грн"] = X.FROM_BOOK, 0
            else:
                row["Мін. партія"] = it["lot"]
                row["Купити"] = f"=ROUNDUP({ref('На автопоїзд')}/{ref('Мін. партія')},0)*{ref('Мін. партія')}"
                row["До сплати, грн"] = f"={ref('Купити')}*{ref('Ціна за од., грн')}"
        for c, name in enumerate(HEAD, 1):
            cell = put(ws, r, c, row.get(name), align=X.CENTER if name in MID else RIGHT if name in MONEY else X.WRAP,
                       fmt="#,##0.00" if name in MONEY else None)
            target = main[1] if name == "Де купити" else spare[1] if name == "Запасний варіант" and spare else None
            if target:
                cell.hyperlink, cell.font = target, X.LINK
            elif name == "Де купити" and it["key"] in TO_FIND:
                cell.font = RED
    ws.auto_filter.ref = f"A1:{get_column_letter(len(HEAD))}{len(items) + 1}"
    page(ws, "C2")


def write_cab(ws):
    names = ["№", "Деталь", "Кількість", "Ціна, грн", "До сплати, грн", "Де купити", "Примітка"]
    for n, width in enumerate((5, 52, 10, 12, 14, 34, 95), 1):
        ws.column_dimensions[get_column_letter(n)].width = width
    header(ws, 1, names)
    for n, (name, price, _screen, note, url) in enumerate(X.CAB_DEVICE, 1):
        r = n + 1
        shop, _, rest = note.partition(". ") if url else ("оцінка, у магазинах не перевірено", "", "")
        if shop.startswith("AliExpress,"):
            shop, rest = "AliExpress", note[len("AliExpress, "):]
            rest = rest[0].upper() + rest[1:]
        for c, value in enumerate((n, name, 1, price, f"=C{r}*D{r}", shop, rest or None), 1):
            cell = put(ws, r, c, value, align=X.CENTER if c in (1, 3) else RIGHT if c in (4, 5) else X.WRAP,
                       fmt="#,##0.00" if c in (4, 5) else None)
            if c == 6 and url:
                cell.hyperlink, cell.font = url, X.LINK
    for name, note in (("Корпус пристрою, друкований", "Ціни немає: розміри залежать від зібраного зразка."),
                       ("Картка nano-SIM", "Одна на автопоїзд. Тариф оператора в суму не входить.")):
        r = ws.max_row + 1
        for c, value in enumerate((r - 1, name, 1, None, None, "ціни немає", note), 1):
            put(ws, r, c, value, align=X.CENTER if c in (1, 3) else X.WRAP)
    page(ws, "C2")


CARS_ROW, RATE_ROW = 6, 7


def write_summary(ws, rows):
    for letter, width in zip("ABCD", (58, 20, 22, 92)):
        ws.column_dimensions[letter].width = width
    lines, _parts = module_lines(X.collect())
    sellers, ali = X.variant_delivery(lines)
    end = {tab: len(rows[tab]) + 1 for tab in TABS}
    quoted = lambda tab: tab.replace("'", "''")
    total = lambda tab, name: f"=SUM('{quoted(tab)}'!{COL[name]}2:{COL[name]}{end[tab]})"
    ws["A1"].value, ws["A1"].font = "TechBIT v2: BOM на один автопоїзд", Font(name="Arial", size=14, bold=True)
    for r, text in ((2, "Два основні модулі (тягач і причіп), кожен міряє 4 колеса, і один пристрій з екраном та LTE "
                        "у прикурювачі. Паяємо вручну, у JLCPCB беремо лише плати й трафарет."),
                    (3, "Увага: плату розведено, але файлів для її замовлення ще немає. Нинішні файли JLCPCB — для старої "
                        "плати, їх не замовляти. Кількості деталей узято зі схеми основного модуля, ревізія A.")):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        ws.cell(row=r, column=1, value=text).alignment = X.WRAP
        ws.cell(row=r, column=1).font = X.FONT if r == 2 else RED
        ws.row_dimensions[r].height = 28
    blue = Font(name="Arial", size=10, color="0000FF")

    def entry(r, label, value, note="", fmt="#,##0.00"):
        put(ws, r, 1, label)
        put(ws, r, 2, value, blue, RIGHT, fmt, X.INPUT_FILL)
        put(ws, r, 4, note or None)
    header(ws, 5, ("Вихідні числа (жовте можна міняти)", "Число", "", "Звідки"))
    entry(CARS_ROW, "Основних модулів: тягач і причіп", N, "", "0")
    entry(RATE_ROW, "Курс долара НБУ, грн", X.USD, "На 15.12.2026.", "0.0000")
    entry(8, "Плати основного модуля, 5 шт, $", X.JLC_PCB, "JLCPCB, 4 шари, 100 × 100 мм. Більша плата буде дорожчою.")
    entry(9, "Трафарет, $", X.JLC_STENCIL, "JLCPCB, без рамки, 150 × 150 мм, верхній бік.")
    entry(10, "Доставка JLCPCB, $", X.JLC_SHIPPING, "FedEx, 8–14 робочих днів. Special Air Line — 17,85 $, 16–22 дні.")
    entry(11, "Плат у замовленні JLCPCB", X.BOARDS, "Найменше замовлення. На автопоїзд ідуть дві.", "0")
    parcels = len(sellers) + X.CAB_PARCELS
    entry(12, "Посилок Новою поштою", parcels, "РадіоМаг і Prom: " + ", ".join(sorted(
        [s for s in sellers if s != X.RM_PARCEL] + ["ArtifeX", "WirelessStore"])) + ".", "0")
    entry(13, "Нова пошта, грн за посилку", X.NP_PARCEL)
    entry(14, "Платна доставка AliExpress, грн", round(ali + X.CAB_ALI_SHIP, 2),
          "Для термопар, кабелів RG58 і карти доставку не перевірено.")
    put(ws, 15, 1, "Ціни РадіоМагу вже з ПДВ 20 %: на сайті вони показані без нього.")
    header(ws, 16, ("Вартість, грн", "Скільки піде на автопоїзд", "Скільки заплатити зараз", "Пояснення"))
    r = 17
    body = [("Плати й трафарет JLCPCB з доставкою", f"=(B8+B9+B10)*B{RATE_ROW}/B11*B{CARS_ROW}",
             f"=(B8+B9+B10)*B{RATE_ROW}", "Зараз платимо за 5 плат, три лишаються в запасі.")]
    body += [(tab, total(tab, "Сума, грн"), total(tab, "До сплати, грн"), "") for tab in TABS]
    cab_end = len(X.CAB_DEVICE) + 1
    body.append((CAB, f"=SUM('{CAB}'!E2:E{cab_end})", f"=SUM('{CAB}'!E2:E{cab_end})", "Без корпусу й SIM-картки."))
    body.append(("Доставка по Україні й з AliExpress", "=B12*B13+B14", "=B12*B13+B14", ""))
    for label, need, pay, note in body:
        put(ws, r, 1, label)
        put(ws, r, 2, need, align=RIGHT, fmt="#,##0.00")
        put(ws, r, 3, pay, align=RIGHT, fmt="#,##0.00")
        put(ws, r, 4, note or None)
        r += 1
    bold = Font(name="Arial", size=10, bold=True)
    put(ws, r, 1, "Разом", bold)
    put(ws, r, 2, f"=SUM(B17:B{r - 1})", bold, RIGHT, "#,##0.00")
    put(ws, r, 3, f"=SUM(C17:C{r - 1})", bold, RIGHT, "#,##0.00")
    put(ws, r, 4, "«Заплатити зараз» більше, бо магазини продають партіями. Залишок піде на наступні модулі.")
    r += 2
    header(ws, r, ("У суму не входить", "", "", ""))
    for text in ("Друковані корпуси двох модулів і пристрою в кабіні.", "SIM-картка й тариф.",
                 "Кабель живлення від роз'єму фури: довжина й роз'єм ще не визначені.",
                 "Гвинти M3, силікон, фіксатор різьби, термоусадка.", "Інструмент для пайки й запас на брак."):
        r += 1
        ws.cell(row=r, column=1, value=text).font = X.FONT
    r += 2
    header(ws, r, ("Ще не знайдено в магазинах", "", "", ""))
    for text in ("Конденсатор 4,7 нФ C0G 0603 (GRM1885C1H472JA01D).", "Слот microSD Molex 47219-2001."):
        r += 1
        ws.cell(row=r, column=1, value=text).font = X.FONT
    r += 2
    ws.cell(row=r, column=1, value=f"Ціни й наявність — на {X.CHECKED}. Перед покупкою перевірити за посиланням.").font = X.FONT
    page(ws, "A2")


def expected(rows):
    """Ті самі суми без Excel, для звірки."""
    lines, _parts = module_lines(X.collect())
    sellers, ali = X.variant_delivery(lines)
    order = (X.JLC_PCB + X.JLC_STENCIL + X.JLC_SHIPPING) * X.USD
    deliv = (len(sellers) + X.CAB_PARCELS) * X.NP_PARCEL + ali + X.CAB_ALI_SHIP
    cab = sum(row[1] for row in X.CAB_DEVICE)
    need = pay = 0
    for it in (it for items in rows.values() for it in items):
        if it["fixed"]:
            pay += it["fixed"]
        elif it["price"] is not None and not it["by_place"]:
            need += it["train"] * it["price"]
            if it["lot"] != X.FROM_BOOK:
                pay += math.ceil(it["train"] / it["lot"] - 1e-9) * it["lot"] * it["price"]
    return order / X.BOARDS * N + need + cab + deliv, order + pay + cab + deliv


def main():
    rows = clean_rows()
    wb = Workbook()
    write_summary(wb.active, rows)
    wb.active.title = SUM
    for tab in TABS:
        write_tab(wb.create_sheet(tab), rows[tab])
    write_cab(wb.create_sheet(CAB))
    out = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else OUT
    try:
        wb.save(out)
    except PermissionError:
        raise SystemExit(f"не можу записати {out}: файл відкритий в іншій програмі.")
    need, pay = expected(rows)
    print("; ".join(f"{tab}: {len(rows[tab])}" for tab in TABS))
    print(f"need {need:.2f}, pay now {pay:.2f} UAH")
    print("wrote", os.path.relpath(out, B.ROOT))


if __name__ == "__main__":
    main()
