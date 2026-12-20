#!/usr/bin/env python3
"""BOM TechBIT v2 на один комплект: 2 основні модулі (тягач і причіп) + 1 кабінний модуль.

  python scripts/make_kit_bom.py [інший_файл.xlsx]

Пише docs/v2-bom.xlsx. Друк корпусів не входить.

Звідки дані:
  kicad/main_module_v2/output/main_module_v2_bom.csv   перелік зі схеми основного модуля
  kicad/cab_screen_v2/output/cab_screen_v2_bom.csv     перелік зі схеми кабінного модуля
  scripts/kit_bom_prices.json                          магазини, ціни, посилання, примітки

Позиції на платі й кількості беремо зі схем. Якщо кількість у kit_bom_prices.json не збігається
зі схемою, скрипт пише попередження: схема змінилася, треба переглянути рядок і ціну.
Деталі DNP не купуємо й у таблицю не беремо.

Потрібен модуль openpyxl у scripts/.pylib:  python -m pip install --target scripts/.pylib openpyxl
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, ".pylib"))

try:
    from openpyxl import Workbook
    from openpyxl.formatting.rule import CellIsRule, FormulaRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("Немає модуля openpyxl. Встановити:  python -m pip install --target scripts/.pylib openpyxl")

OUT = os.path.join(ROOT, "docs", "v2-bom.xlsx")
PRICES = os.path.join(HERE, "kit_bom_prices.json")
BOARDS = {"main": ("main_module_v2", 2), "cab": ("cab_screen_v2", 1)}

# Кольори: теракотовий #C84B1D лише в рядку з назвою, далі чорно-біле.
C_MAIN = "C84B1D"
C_HEAD, C_GROUP, C_SUB, C_ZEBRA, C_TOTAL = "D9D9D9", "FFFFFF", "F2F2F2", "F7F7F7", "D9D9D9"
C_CART = "C6E0B4"
WHITE = "FFFFFF"

F_TITLE = Font(name="Arial", size=16, bold=True, color=WHITE)
F_HEAD = Font(name="Arial", size=10, bold=True, color="000000")
F_GROUP = Font(name="Arial", size=12, bold=True, color="000000")
F_BODY = Font(name="Arial", size=10)
F_BOLD = Font(name="Arial", size=10, bold=True)
F_LINK = Font(name="Arial", size=10, color="1155CC", underline="single")
F_NOTE = Font(name="Arial", size=9, italic=True, color="666666")
F_TOTAL = Font(name="Arial", size=11, bold=True, color="000000")


def fill(color):
    return PatternFill("solid", start_color=color, end_color=color)


THIN = Side(style="thin", color="BFBFBF")
THICK = Side(style="medium", color="000000")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="top", wrap_text=True)
MONEY = '#,##0" грн";-#,##0" грн";"—"'
MONEY2 = '#,##0.00" грн";-#,##0.00" грн";"—"'

GROUPS = [  # ключ, назва вкладки й розділу
    ("smd", "Базові SMD"),
    ("ic", "Мікросхеми й модулі"),
    ("conn", "Роз'єми й електромеханіка"),
    ("main_off", "Поза платою: основні модулі"),
    ("cab_off", "Поза платою: кабінний модуль"),
    ("pcb", "Плати й трафарети"),
    ("consumables", "Розхідні матеріали"),
]
GROUP_NAME = dict(GROUPS)
TAB = {"smd": "SMD", "ic": "Мікросхеми", "conn": "Роз'єми", "main_off": "Поза платою — осн.",
       "cab_off": "Поза платою — каб.", "pcb": "Плати", "consumables": "Розхідні"}


def ref(r, name):
    """Посилання на клітинку рядка r у його вкладці групи: там вводимо кількість і ціну."""
    sheet, row = r["_ref"]
    return "='" + sheet.replace("'", "''") + f"'!{COL[name]}{row}"


def check(r):
    """Галочка з вкладки групи; порожня лишається порожньою, а не 0."""
    c = ref(r, "✓")[1:]
    return f'=IF({c}="","",{c})'


def read_boards():
    """{(значення, корпус): {'main': (qty, refs), 'cab': (qty, refs)}} з переліків схем."""
    out = {}
    for key, (prj, _) in BOARDS.items():
        path = os.path.join(ROOT, "kicad", prj, "output", prj + "_bom.csv")
        for r in csv.DictReader(open(path, encoding="utf-8")):
            if r["DNP"]:
                continue
            k = (r["Value"], r["Footprint"].split(":")[-1])
            out.setdefault(k, {})[key] = (int(r["Qty"]), r["Refs"])
    return out


def load_rows():
    data = json.load(open(PRICES, encoding="utf-8"))
    boards = read_boards()
    used = set()
    rows = []
    for r in data["rows"]:
        r = dict(r)
        r.setdefault("main_qty", 0)
        r.setdefault("cab_qty", 0)
        r["refs"] = ""
        keys = [tuple(k) for k in r.get("sch", [])]
        if keys:
            main = sum(boards.get(k, {}).get("main", (0, ""))[0] for k in keys)
            cab = sum(boards.get(k, {}).get("cab", (0, ""))[0] for k in keys)
            refs = []
            for k in keys:
                b = boards.get(k)
                if not b:
                    print(f"УВАГА: «{k[0]}» ({k[1]}) немає в схемах — рядок «{r['item']}» застарів")
                    continue
                used.add(k)
                if "main" in b:
                    refs.append("осн.: " + b["main"][1])
                if "cab" in b:
                    refs.append("каб.: " + b["cab"][1])
            r["refs"] = "; ".join(refs)
            r["main_qty"], r["cab_qty"] = main, cab
            kit = main * BOARDS["main"][1] + cab * BOARDS["cab"][1]
            if r.get("kit_qty") not in (None, kit):
                print(f"УВАГА: «{r['item']}»: у прайсі {r['kit_qty']}, за схемами {kit} — перевірити «Купити»")
            r["kit_qty"] = kit
        rows.append(r)
    for k in boards:
        if k not in used:
            print(f"УВАГА: деталі «{k[0]}» ({k[1]}) зі схем немає в kit_bom_prices.json")
    return data, rows


def setup(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = C_MAIN
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def title(ws, text, sub, ncols):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
    c = ws.cell(1, 1, text)
    c.font, c.fill = F_TITLE, fill(C_MAIN)
    c.alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[1].height = 32
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncols)
    c = ws.cell(2, 1, sub)
    c.font, c.fill = Font(name="Arial", size=10, color="595959"), fill(WHITE)
    c.alignment = Alignment(vertical="center", indent=1, wrap_text=True)
    ws.row_dimensions[2].height = 30
    for col in range(1, ncols + 1):
        ws.cell(1, col).fill = fill(C_MAIN)
        ws.cell(2, col).fill = fill(WHITE)


def header(ws, row, names):
    for i, n in enumerate(names, 1):
        c = ws.cell(row, i, n)
        c.font, c.fill, c.alignment = F_HEAD, fill(C_HEAD), CENTER
        c.border = Border(left=THIN, right=THIN, top=THIN, bottom=THICK)
    ws.row_dimensions[row].height = 30


HEAD = ["№", "Деталь", "Номінал / опис", "Тип виробника", "Корпус", "Позиції на платах",
        "На осн. модуль", "На кабінний", "На комплект", "Од.", "Купити", "Магазин",
        "Ціна за од.", "Сума", "Доставка", "Посилання", "Запасний варіант", "Ціна", "Примітка", "✓"]
WIDTH = [5, 28, 30, 22, 16, 30, 9, 9, 10, 6, 9, 16, 12, 13, 18, 14, 30, 11, 50, 5]
COL = {n: get_column_letter(i) for i, n in enumerate(HEAD, 1)}


def write_line(ws, row, n, r, zebra, linked=False):
    unit = r.get("unit", "шт")
    vals = [n, r["item"], r.get("spec", ""), r.get("mpn", ""), r.get("package", ""), r.get("refs", ""),
            r.get("main_qty") or None, r.get("cab_qty") or None, r.get("kit_qty"), unit, r.get("buy_qty"),
            r.get("shop", ""), r.get("unit_price"), None, r.get("shipping", ""), None,
            alt_text(r), "перевірено" if r.get("status") == "checked" else "оцінка", r.get("note", ""),
            r.get("bought") if (not linked and r.get("bought")) else None]
    for i, v in enumerate(vals, 1):
        c = ws.cell(row, i, v)
        c.font, c.border, c.alignment = F_BODY, BORDER, WRAP
        c.fill = fill(C_ZEBRA if zebra else WHITE)
    if r.get("in_cart"):
        ws.cell(row, 2).fill = fill(C_CART)
    for name in ("№", "На осн. модуль", "На кабінний", "На комплект", "Од.", "Купити", "✓"):
        ws[f"{COL[name]}{row}"].alignment = CENTER
    ws[f"{COL['На комплект']}{row}"].font = F_BOLD
    ws[f"{COL['Купити']}{row}"].font = F_BOLD
    ws[f"{COL['Ціна за од.']}{row}"].number_format = MONEY2
    s = ws[f"{COL['Сума']}{row}"]
    s.value = f"=IFERROR({COL['Купити']}{row}*{COL['Ціна за од.']}{row},0)"
    if r.get("total_override") is not None:      # набір чи лот: ціна за все, не за штуку
        s.value = r["total_override"]
    if linked:
        for name in ("Купити", "Ціна за од.", "Сума"):
            ws[f"{COL[name]}{row}"].value = ref(r, name)
        ws[f"{COL['✓']}{row}"].value = check(r)
    s.number_format, s.font = MONEY, F_BOLD
    if r.get("url"):
        c = ws[f"{COL['Посилання']}{row}"]
        c.value, c.hyperlink, c.font = "відкрити", r["url"], F_LINK
    if r.get("alt_url"):
        ws[f"{COL['Запасний варіант']}{row}"].hyperlink = r["alt_url"]
    st = ws[f"{COL['Ціна']}{row}"]
    if r.get("status") != "checked":
        st.font = Font(name="Arial", size=10, italic=True, color="7F7F7F")
    nt = ws[f"{COL['Примітка']}{row}"]
    nt.font = F_NOTE
    if r.get("warn"):
        nt.value = "⚠ " + (nt.value or "")
        nt.font = Font(name="Arial", size=9, bold=True, color="000000")
    ws.row_dimensions[row].height = None


def alt_text(r):
    if not r.get("alt_shop"):
        return ""
    t = r["alt_shop"]
    if r.get("alt_total"):
        t += f", ≈ {r['alt_total']:,.0f} грн".replace(",", " ")
    return t


def group_block(ws, row, gkey, rows, start_n):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(HEAD))
    c = ws.cell(row, 1, GROUP_NAME[gkey])
    c.font = F_GROUP
    c.alignment = Alignment(vertical="center")
    for col in range(1, len(HEAD) + 1):
        ws.cell(row, col).fill = fill(C_GROUP)
        ws.cell(row, col).border = Border(bottom=THICK)
    ws.row_dimensions[row].height = 22
    first = row + 1
    n = start_n
    for i, r in enumerate(rows):
        row += 1
        n += 1
        write_line(ws, row, n, r, i % 2, linked=True)
    row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=COL_IDX("Ціна за од."))
    c = ws.cell(row, 1, f"Разом — {GROUP_NAME[gkey].lower()}")
    c.font, c.alignment = F_BOLD, Alignment(horizontal="right")
    t = ws[f"{COL['Сума']}{row}"]
    t.value = f"=SUM({COL['Сума']}{first}:{COL['Сума']}{row - 1})"
    t.number_format, t.font = MONEY, F_BOLD
    for col in range(1, len(HEAD) + 1):
        ws.cell(row, col).fill = fill(C_SUB)
        ws.cell(row, col).border = BORDER
    return row + 2, n, f"{COL['Сума']}{row}"


def COL_IDX(name):
    return HEAD.index(name) + 1


def sheet_group(wb, data, gkey, rows, start_n):
    """Вкладка однієї групи. Тут вводимо «Купити», «Ціна за од.» і «✓»; решта вкладок посилається сюди."""
    ws = wb.create_sheet(TAB[gkey])
    setup(ws, WIDTH)
    title(ws, GROUP_NAME[gkey], data.get("group_notes", {}).get(gkey, ""), len(HEAD))
    header(ws, 4, HEAD)
    ws.freeze_panes = "C5"
    row, n = 4, start_n
    for i, r in enumerate(rows):
        row += 1
        n += 1
        write_line(ws, row, n, r, i % 2)
        r["_ref"] = (ws.title, row)
    last = row
    row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=COL_IDX("Ціна за од."))
    c = ws.cell(row, 1, f"Разом — {GROUP_NAME[gkey].lower()}")
    c.font, c.alignment = F_TOTAL, Alignment(horizontal="right", vertical="center")
    t = ws[f"{COL['Сума']}{row}"]
    t.value = f"=SUM({COL['Сума']}5:{COL['Сума']}{last})"
    t.number_format, t.font = MONEY, F_TOTAL
    for col in range(1, len(HEAD) + 1):
        ws.cell(row, col).fill = fill(C_TOTAL)
        ws.cell(row, col).border = Border(top=THICK, bottom=THICK)
    ws.row_dimensions[row].height = 24
    ws.auto_filter.ref = f"A4:{get_column_letter(len(HEAD))}{last}"
    ws.conditional_formatting.add(f"A5:{get_column_letter(len(HEAD))}{last}",
                                  FormulaRule(formula=[f'${COL["✓"]}5<>""'],
                                              font=Font(color="999999", strike=True)))
    return n


def sheet_all(wb, data, rows):
    ws = wb.create_sheet("Комплект", 0)
    setup(ws, WIDTH)
    title(ws, "TechBIT v2 — BOM на комплект",
          f"2 основні модулі main_module_v2 (тягач + причіп) + 1 кабінний модуль cab_screen_v2. "
          f"Ціни на {data['checked']}, курс {data['usd_uah']} грн/$. Друк корпусів не входить. "
          f"«оцінка» сірим курсивом — ціну не побачили на сторінці магазину.", len(HEAD))
    header(ws, 4, HEAD)
    ws.freeze_panes = "C5"
    row, n, totals = 5, 0, {}
    for gkey, _ in GROUPS:
        g = [r for r in rows if r["group"] == gkey]
        if not g:
            continue
        row, n, totals[gkey] = group_block(ws, row, gkey, g, n)
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=COL_IDX("Ціна за од."))
    c = ws.cell(row, 1, "УСЬОГО НА КОМПЛЕКТ")
    c.font, c.alignment = F_TOTAL, Alignment(horizontal="right", vertical="center")
    t = ws[f"{COL['Сума']}{row}"]
    t.value = "=" + "+".join(totals.values())
    t.number_format, t.font = MONEY, F_TOTAL
    for col in range(1, len(HEAD) + 1):
        ws.cell(row, col).fill = fill(C_TOTAL)
        ws.cell(row, col).border = Border(top=THICK, bottom=THICK)
    ws.row_dimensions[row].height = 26
    ws.auto_filter.ref = f"A4:{get_column_letter(len(HEAD))}{row - 2}"
    # Галочка «куплено»: рядок блідне.
    rng = f"A5:{get_column_letter(len(HEAD))}{row - 1}"
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'${COL["✓"]}5<>""'],
                                                   font=Font(color="999999", strike=True)))
    return totals, f"{COL['Сума']}{row}"


def sheet_shops(wb, data, rows):
    ws = wb.create_sheet("За магазинами")
    head = ["№", "Деталь", "Номінал / опис", "Купити", "Од.", "Ціна за од.", "Сума", "Посилання", "Примітка", "✓"]
    setup(ws, [5, 30, 34, 9, 6, 12, 13, 12, 50, 5])
    title(ws, "Списки покупок за магазинами",
          "Одне замовлення — один блок. Сума блоку порівнюється з порогом безкоштовної доставки магазину.", len(head))
    header(ws, 4, head)
    ws.freeze_panes = "A5"
    row = 5
    shops = {}
    for r in rows:
        shops.setdefault(r.get("shop") or "—", []).append(r)
    order = sorted(shops, key=lambda s: -sum(x.get("total", 0) or 0 for x in shops[s]))
    totals = []
    for shop in order:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(head))
        info = data.get("shops", {}).get(shop, "")
        c = ws.cell(row, 1, shop + (f"  ·  {info}" if info else ""))
        c.font, c.alignment = F_GROUP, Alignment(vertical="center", indent=1)
        for col in range(1, len(head) + 1):
            ws.cell(row, col).fill = fill(C_GROUP)
            ws.cell(row, col).border = Border(bottom=THICK)
        ws.row_dimensions[row].height = 22
        first = row + 1
        for i, r in enumerate(shops[shop]):
            row += 1
            vals = [i + 1, r["item"], r.get("spec", ""), r.get("buy_qty"), r.get("unit", "шт"),
                    r.get("unit_price"), None, None, r.get("note", ""), None]
            for j, v in enumerate(vals, 1):
                c = ws.cell(row, j, v)
                c.font, c.border, c.alignment = F_BODY, BORDER, WRAP
                c.fill = fill(C_ZEBRA if i % 2 else WHITE)
            if r.get("in_cart"):
                ws.cell(row, 2).fill = fill(C_CART)
            for j in (1, 4, 5, 10):
                ws.cell(row, j).alignment = CENTER
            ws.cell(row, 6).number_format = MONEY2
            ws.cell(row, 4).value = ref(r, "Купити")
            ws.cell(row, 6).value = ref(r, "Ціна за од.")
            ws.cell(row, 10).value = check(r)
            s = ws.cell(row, 7)
            s.value = ref(r, "Сума")
            s.number_format, s.font = MONEY, F_BOLD
            if r.get("url"):
                c = ws.cell(row, 8, "відкрити")
                c.hyperlink, c.font = r["url"], F_LINK
            ws.cell(row, 9).font = F_NOTE
        row += 1
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
        c = ws.cell(row, 1, f"Разом — {shop}")
        c.font, c.alignment = F_BOLD, Alignment(horizontal="right")
        t = ws.cell(row, 7, f"=SUM(G{first}:G{row - 1})")
        t.number_format, t.font = MONEY, F_BOLD
        for col in range(1, len(head) + 1):
            ws.cell(row, col).fill = fill(C_SUB)
            ws.cell(row, col).border = BORDER
        totals.append((shop, f"'За магазинами'!G{row}"))
        row += 2
    ws.conditional_formatting.add(f"A5:J{row}", FormulaRule(formula=['$J5<>""'],
                                                           font=Font(color="999999", strike=True)))
    return totals


def sheet_summary(wb, data, rows, group_totals, grand, shop_totals):
    ws = wb.create_sheet("Підсумок", 0)
    setup(ws, [36, 16, 70])
    title(ws, "TechBIT v2 — підсумок комплекту",
          f"Комплект: 2 × main_module_v2 + 1 × cab_screen_v2. Ціни на {data['checked']}. Без друку корпусів.", 3)
    r = 4
    header(ws, r, ["Група", "Сума", "Що входить"])
    for i, (gkey, name) in enumerate(GROUPS):
        if gkey not in group_totals:
            continue
        r += 1
        ws.cell(r, 1, name)
        c = ws.cell(r, 2, f"=Комплект!{group_totals[gkey]}")
        c.number_format = MONEY
        ws.cell(r, 3, data.get("group_notes", {}).get(gkey, ""))
        for col in (1, 2, 3):
            ws.cell(r, col).font, ws.cell(r, col).border = F_BODY, BORDER
            ws.cell(r, col).alignment = WRAP
            ws.cell(r, col).fill = fill(C_ZEBRA if i % 2 else WHITE)
    r += 1
    ws.cell(r, 1, "УСЬОГО НА КОМПЛЕКТ")
    c = ws.cell(r, 2, f"=Комплект!{grand}")
    c.number_format = MONEY
    for col in (1, 2, 3):
        ws.cell(r, col).font, ws.cell(r, col).fill = F_TOTAL, fill(C_TOTAL)
        ws.cell(r, col).border = Border(top=THICK, bottom=THICK)
    ws.row_dimensions[r].height = 26
    r += 2
    header(ws, r, ["Магазин", "Сума замовлення", "Доставка"])
    for i, (shop, ref) in enumerate(shop_totals):
        r += 1
        ws.cell(r, 1, shop)
        c = ws.cell(r, 2, "=" + ref)
        c.number_format = MONEY
        ws.cell(r, 3, data.get("shops", {}).get(shop, ""))
        for col in (1, 2, 3):
            ws.cell(r, col).font, ws.cell(r, col).border = F_BODY, BORDER
            ws.cell(r, col).alignment = WRAP
            ws.cell(r, col).fill = fill(C_ZEBRA if i % 2 else WHITE)
    r += 2
    header(ws, r, ["Як користуватися", "", ""])
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
    ws.cell(r, 1).alignment = Alignment(horizontal="left", vertical="center", indent=1)
    for line in data.get("howto", []):
        r += 1
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        c = ws.cell(r, 1, "• " + line)
        c.font, c.alignment = F_BODY, WRAP
        ws.row_dimensions[r].height = 28
    ws.freeze_panes = "A4"


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else OUT
    data, rows = load_rows()
    for r in rows:   # сума для сортування магазинів
        r["total"] = r["total_override"] if r.get("total_override") is not None else \
            (r.get("buy_qty") or 0) * (r.get("unit_price") or 0)
    wb = Workbook()
    wb.remove(wb.active)
    n = 0
    for gkey, _ in GROUPS:
        g = [r for r in rows if r["group"] == gkey]
        if g:
            n = sheet_group(wb, data, gkey, g, n)
    group_totals, grand = sheet_all(wb, data, rows)
    shop_totals = sheet_shops(wb, data, rows)
    sheet_summary(wb, data, rows, group_totals, grand, shop_totals)
    wb.active = 0
    wb.save(out)
    total = sum(r["total"] for r in rows)
    print(f"{out}: {len(rows)} рядків, ≈ {total:,.0f} грн".replace(",", " "))


if __name__ == "__main__":
    main()
