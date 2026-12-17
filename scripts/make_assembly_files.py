#!/usr/bin/env python3
"""Пакет для монтажу основного модуля в українського виконавця (наприклад, СЕА).

  python scripts/make_jlc_files.py main_module_v2    спершу Gerber
  python scripts/make_assembly_files.py

Запускати інтерпретатором Python із KiCad (потрібен pcbnew). Потрібен openpyxl у scripts/.pylib і браузер
Edge або Chrome, який друкує креслення в PDF (інший шлях — змінна BROWSER).

Створює в kicad/main_module_v2/output/assembly/:
  main_module_v2_revA_spec.xlsx       специфікація
  main_module_v2_revA_assembly.pdf    складальне креслення з вимогами до монтажу, A3
  main_module_v2_revA_pos.csv         координати деталей: мм від лівого нижнього кута плати, вигляд згори
і output/main_module_v2_revA_assembly.zip: ці три файли разом з архівом Gerber.

Перелік, кількості й ознаку «не встановлювати» взято з плати, окремих таблиць тут немає.
"""
import csv
import html
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".pylib"))
import pcbnew                                                                    # noqa: E402
from openpyxl import Workbook                                                    # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side           # noqa: E402

PRJ = os.path.normpath(os.path.join(HERE, "..", "kicad", "main_module_v2"))
OUT = os.path.join(PRJ, "output")
DIR = os.path.join(OUT, "assembly")
NAME = "main_module_v2_revA"
TITLE = "TechBIT MAIN v2, ревізія A"
BROWSERS = (os.environ.get("BROWSER", ""),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

mm = pcbnew.ToMM
KIND = {"C": "Конденсатор", "R": "Резистор", "D": "Діод", "F": "Запобіжник", "FB": "Ферит", "J": "Роз'єм",
        "L": "Дросель", "Q": "Транзистор", "SW": "Кнопка", "U": "Мікросхема"}
VALUE_KIND = {"LED green": "Світлодіод", "LED red": "Світлодіод", "SMCJ36CA": "Обмежувач TVS, двонапрямлений",
              "PESD15VL1BA": "Захист ESD, двонапрямлений", "BAV199": "Діод подвійний", "AO3401A": "Транзистор P-MOS",
              "MMBT3904": "Транзистор NPN", "ESP32-S3-WROOM-1U-N16R8": "Модуль контролера",
              "USB-C": "Роз'єм USB-C", "47219-2001": "Слот microSD", "100u/63V": "Конденсатор електролітичний"}
# клемники не мають поля MPN у схемі: (уривок посадкового місця, номінал, тип)
TERMINALS = (("MC_1,5_5-GF-3.5", "5 конт., крок 3,5 мм, кутовий, з фланцем", "Phoenix MC 1,5/5-GF-3,5 (1843826)"),
             ("MC_1,5_3-GF-3.5", "3 конт., крок 3,5 мм, кутовий, з фланцем", "Phoenix MC 1,5/3-GF-3,5 (1843800)"))


def key(ref):
    a, n = re.match(r"([A-Z]+)(\d+)", ref).groups()
    return a, int(n)


def package(fpid):
    name = fpid.split(":")[-1]
    for pattern, text in ((r"^[CRL]_(\d{4})_", r"\1"), (r"^LED_(\d{4})_", r"\1"), (r"^Fuse_(\d{4})_", r"\1"),
                          (r"^D_(.+)$", r"\1"), (r"^CP_Elec_(.+)$", r"SMD \1"), (r"^CP_Radial_(D[\d.]+)mm_(P[\d.]+)mm", r"\1 \2"),
                          (r"^L_Changjiang_(.+)$", r"\1"), (r"^PhoenixContact.*", "крок 3,5 мм"),
                          (r"^TI_SO-PowerPAD-8.*", "SO-8 PowerPAD"), (r"^SW_Push.*", "SMD 5,1 × 5,1"),
                          (r"^(T?SOT-?[\d-]+|SOIC-\d+|TSSOP-\d+|MSOP-\d+).*", r"\1"),
                          (r"^ESP32.*", "модуль SMD"), (r"^USB_C.*", "SMD, 4 ніжки THT"), (r"^microSD.*", "SMD")):
        m = re.match(pattern, name)
        if m:
            return m.expand(text)
    return name


def parts(board):
    res = []
    for f in board.GetFootprints():
        if f.GetAttributes() & pcbnew.FP_EXCLUDE_FROM_BOM:
            continue
        ref, value = f.GetReference(), f.GetValue()
        mpn = f.GetFieldText("MPN") if f.HasField("MPN") else ""
        fpid = f.GetFPIDAsString()
        kind = VALUE_KIND.get(value) or KIND[key(ref)[0]]
        for piece, v, m in TERMINALS:
            if piece in fpid:
                kind, value, mpn = "Клемник на плату", v, m
        if key(ref)[0] == "SW":                 # у схемі замість номіналу стоїть призначення: RESET, BOOT
            kind, value = "Кнопка тактова", "SMD 5,1 × 5,1 мм"
        dnp = f.IsDNP()
        if not mpn and not dnp:
            raise SystemExit(f"{ref}: немає типу виробника (MPN)")
        if f.GetLayer() != pcbnew.F_Cu:
            raise SystemExit(f"{ref} стоїть знизу: вимоги на кресленні цього не передбачають")
        pos = f.GetPosition()
        res.append(dict(ref=ref, value=value.replace(" (DNP)", ""), mpn=mpn, kind=kind, pkg=package(fpid), dnp=dnp, fp=f,
                        tht=bool(f.GetAttributes() & pcbnew.FP_THROUGH_HOLE), x=mm(pos.x), y=mm(pos.y),
                        rot=f.GetOrientationDegrees() % 360))
    return sorted(res, key=lambda p: key(p["ref"]))


def via_pads(board):
    """Площадки SMD, у яких стоїть перехідний отвір: там припій може стекти."""
    vias = [t.GetPosition() for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]
    res = set()
    for f in board.GetFootprints():
        if f.GetAttributes() & pcbnew.FP_EXCLUDE_FROM_BOM or f.IsDNP():
            continue
        for p in f.Pads():
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and p.IsOnLayer(pcbnew.F_Cu) and any(p.HitTest(v) for v in vias):
                res.add((f.GetReference(), p.GetNumber()))
    return sorted(res, key=lambda t: (key(t[0]), t[1]))


def spec(items, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Специфікація"
    font, bold = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
    edge = Border(*[Side(style="thin", color="BFBFBF")] * 4)
    ws["A1"], ws["A1"].font = f"Специфікація: {TITLE}", Font(name="Arial", size=13, bold=True)
    ws["A2"], ws["A2"].font = "Плат у партії (жовте можна змінити):", font
    ws["G2"], ws["G2"].font, ws["G2"].fill = 2, bold, PatternFill("solid", fgColor="FFF2CC")
    head = ["№", "Найменування", "Номінал", "Тип виробника", "Корпус", "Позиції", "На плату", "На партію", "Монтаж", "Примітка"]
    row = 4

    def line(values, f=font, fill=None):
        nonlocal row
        for c, v in enumerate(values, 1):
            cell = ws.cell(row=row, column=c, value=v)
            cell.font, cell.border = f, edge
            cell.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if c in (1, 7, 8, 9) else "left")
            if fill:
                cell.fill = PatternFill("solid", fgColor=fill)
        row += 1

    def groups(sel):
        g = {}
        for p in sel:
            g.setdefault((p["tht"], key(p["ref"])[0], p["mpn"] or p["value"], p["pkg"]), []).append(p)
        return [g[k] for k in sorted(g, key=lambda k: (k[0], k[1], key(g[k][0]["ref"])))]

    line(head, bold, "D9E2F3")
    ws.freeze_panes = "A5"
    n = 0
    for g in groups([p for p in items if not p["dnp"]]):
        n += 1
        values = list(dict.fromkeys(p["value"] for p in g))
        value = max(values, key=len) if len(values) > 1 else values[0]      # «10k» і «10k 1%» — та сама деталь
        line([n, g[0]["kind"], value, g[0]["mpn"], g[0]["pkg"], ", ".join(p["ref"] for p in g), len(g),
              f"=G{row}*$G$2", "THT" if g[0]["tht"] else "SMD", ""])
    last = row - 1
    line(["", "Разом", "", "", "", "", f"=SUM(G5:G{last})", f"=SUM(H5:H{last})", "", ""], bold)
    row += 1
    ws.cell(row=row, column=1, value="Не встановлювати (місця лишаються порожніми)").font = bold
    row += 1
    for g in groups([p for p in items if p["dnp"]]):
        line(["", g[0]["kind"], g[0]["value"], g[0]["mpn"], g[0]["pkg"], ", ".join(p["ref"] for p in g), 0, 0,
              "—", "НЕ ВСТАНОВЛЮВАТИ"], font, "F2F2F2")
    for letter, width in zip("ABCDEFGHIJ", (5, 27, 27, 34, 19, 52, 10, 10, 9, 22)):
        ws.column_dimensions[letter].width = width
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToHeight = "landscape", 9, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "4:4"
    wb.save(path)
    return n


def marks(board):
    """Реперні знаки: (позначення, x, y)."""
    res = []
    for f in board.GetFootprints():
        if f.GetReference().startswith("FID"):
            res.append((f.GetReference(), mm(f.GetPosition().x), mm(f.GetPosition().y)))
    return sorted(res)


def positions(items, fids, path, left, bottom):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Ref", "Value", "Package", "MPN", "X_mm", "Y_mm", "Rotation", "Side", "Mount"])
        for ref, x, y in fids:
            w.writerow([ref, "", "1 мм мідь, 2 мм маска", "", f"{x - left:.3f}", f"{bottom - y:.3f}", "0", "Top", "Fiducial"])
        for p in items:
            if not p["dnp"]:
                w.writerow([p["ref"], p["value"], p["pkg"], p["mpn"], f"{p['x'] - left:.3f}", f"{bottom - p['y']:.3f}",
                            f"{p['rot']:g}", "Top", "THT" if p["tht"] else "SMD"])


def drawing(items, fids, left, top, w, h):
    """Плата згори у SVG: площадки, контури корпусів, позначення. Контакт 1 зафарбовано."""
    body, labels = [], []
    num = lambda v: f"{v:.3f}".rstrip("0").rstrip(".")

    def outline(pad):
        poly = pcbnew.SHAPE_POLY_SET()
        pad.TransformShapeToPolygon(poly, pcbnew.F_Cu, 0, pcbnew.FromMM(0.01), pcbnew.ERROR_INSIDE)
        line = poly.Outline(0)
        return " ".join(f"{num(mm(line.CPoint(i).x) - left)},{num(mm(line.CPoint(i).y) - top)}" for i in range(line.PointCount()))

    for p in items:
        f = p["fp"]
        pads = [q for q in f.Pads() if q.GetNumber() and q.IsOnLayer(pcbnew.F_Cu)]
        passive = key(p["ref"])[0] in ("R", "L", "F", "FB") or p["value"] in ("SMCJ36CA", "PESD15VL1BA") \
            or key(p["ref"])[0] == "C" and "електроліт" not in p["kind"] or key(p["ref"])[0] == "SW"
        for q in pads:
            first = q.GetNumber() in ("1", "A1") and not passive and not p["dnp"]
            body.append(f'<polygon class="{"p1" if first else "pad"}" points="{outline(q)}"/>')
        xs, ys = [], []
        for d in f.GraphicalItems():
            if d.GetClass() != "PCB_SHAPE" or d.GetLayerName() != "F.Fab":
                continue
            poly = pcbnew.SHAPE_POLY_SET()
            bb = d.GetBoundingBox()
            xs += [mm(bb.GetLeft()) - left, mm(bb.GetRight()) - left]
            ys += [mm(bb.GetTop()) - top, mm(bb.GetBottom()) - top]
            a, b = d.GetStart(), d.GetEnd()
            ax, ay, bx, by = mm(a.x) - left, mm(a.y) - top, mm(b.x) - left, mm(b.y) - top
            s = d.ShowShape()
            if s == "Line":
                body.append(f'<line class="fab" x1="{num(ax)}" y1="{num(ay)}" x2="{num(bx)}" y2="{num(by)}"/>')
            elif s == "Circle":
                body.append(f'<circle class="fab" cx="{num(ax)}" cy="{num(ay)}" r="{num(mm(d.GetRadius()))}"/>')
            else:
                d.TransformShapeToPolygon(poly, pcbnew.F_Fab, 0, pcbnew.FromMM(0.01), pcbnew.ERROR_INSIDE)
                for k in range(poly.OutlineCount()):
                    o = poly.Outline(k)
                    pts = " ".join(f"{num(mm(o.CPoint(i).x) - left)},{num(mm(o.CPoint(i).y) - top)}" for i in range(o.PointCount()))
                    body.append(f'<polygon class="fab" points="{pts}"/>')
        for q in pads if not p["tht"] and p["ref"][0] != "U" and p["ref"][0] != "J" else ():
            bb = q.GetBoundingBox()
            xs += [mm(bb.GetLeft()) - left, mm(bb.GetRight()) - left]
            ys += [mm(bb.GetTop()) - top, mm(bb.GetBottom()) - top]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        bw, bh, cx, cy = x1 - x0, y1 - y0, (x0 + x1) / 2, (y0 + y1) / 2
        turn = bh > bw * 1.15
        long, short = (bh, bw) if turn else (bw, bh)
        size = min(2.2, short * 0.85, long / (0.6 * len(p["ref"])))
        size = max(size, 0.72)
        cls = "ref dnp" if p["dnp"] else "ref"
        spin = f' transform="rotate(-90 {num(cx)} {num(cy)})"' if turn else ""
        labels.append(f'<text class="{cls}" x="{num(cx)}" y="{num(cy)}" font-size="{num(size)}"{spin}>{p["ref"]}</text>')
        if p["dnp"]:
            body.append(f'<path class="no" d="M{num(x0)} {num(y0)}L{num(x1)} {num(y1)}M{num(x1)} {num(y0)}L{num(x0)} {num(y1)}"/>')
    for x, y in ((4, 4), (w - 4, 4), (4, h - 4), (w - 4, h - 4)):
        body.append(f'<circle class="fab" cx="{num(x)}" cy="{num(y)}" r="1.6"/>')
    for ref, x, y in fids:
        x, y = x - left, y - top
        body.append(f'<circle class="fab" cx="{num(x)}" cy="{num(y)}" r="1"/><circle cx="{num(x)}" cy="{num(y)}" r=".5"/>')
        labels.append(f'<text class="ref" x="{num(x)}" y="{num(y + 1.9)}" font-size="1.2">{ref}</text>')
    return (f'<svg viewBox="-3 -3 {num(w + 6)} {num(h + 6)}"><rect class="edge" width="{num(w)}" height="{num(h)}"/>'
            + "".join(body) + "".join(labels) + "</svg>")


def sheet(items, fids, holes, svg, left, bottom, w, h):
    mounted = [p for p in items if not p["dnp"]]
    smd = sum(not p["tht"] for p in mounted)
    tht = [p["ref"] for p in mounted if p["tht"]]
    dnp = [p["ref"] for p in items if p["dnp"]]
    paste = [p["ref"] for p in items if p["dnp"] and not p["tht"]]
    by = {}
    for r, n in holes:
        by.setdefault(r, []).append(n)
    holes_text = "; ".join(f"{r}: {', '.join(v)}" for r, v in by.items())
    fid_text = ", ".join(f"{r} ({x - left:g}; {bottom - y:g})" for r, x, y in fids)
    rules = [
        f"Монтаж і приймання — за IPC-A-610, клас 2. Виріб працює на вантажівці: вібрація, −40…+85 °C.",
        f"Усі деталі стоять на верхньому боці: {smd} SMD і {len(tht)} THT ({', '.join(tht)}). J11 має ще чотири ніжки THT.",
        f"<b>Не встановлювати: {', '.join(dnp)}.</b> На площадки {', '.join(paste)} пасту не наносити.",
        f"Реперні знаки: {fid_text} мм від лівого нижнього кута. Мідь 1 мм, вікно в масці 2 мм.",
        "Теплові площадки U1 і U7 під корпусом припаяти до плати.",
        "Припій Sn63Pb37 або SAC305 — за технологією виконавця. Низькотемпературні сплави (138 °C) не застосовувати.",
        f"У {len(holes)} SMD-площадках є перехідні отвори 0,3 мм. Якщо плата прийшла з незаповненими отворами, після "
        "пайки перевірити кількість припою на площадках зі списку нижче й за потреби додати.",
        "Флюс відмити: входи підсилювачів U4 і U104 високоомні (10 МОм), залишки флюсу їх шунтують. "
        "Кнопки SW1, SW2 і слот J12 негерметичні, спосіб відмивання обрати з огляду на це.",
        "Захисний лак не наносити: його наносимо самі після перевірки плати.",
        "Заміна типів деталей — лише за письмовою згодою замовника.",
        "Під час роботи дотримуватися захисту від статичної електрики.",
    ]
    return f"""<!DOCTYPE html><html lang="uk"><meta charset="utf-8"><title>Складальне креслення</title><style>
@page {{ size: 420mm 297mm; margin: 0 }}
* {{ box-sizing: border-box }} body {{ margin: 0; font: 9.6pt/1.38 Arial, sans-serif; color: #000 }}
.page {{ width: 420mm; height: 296mm; padding: 8mm; display: flex; gap: 6mm; overflow: hidden }}
svg {{ width: 280mm; height: 280mm; flex: none }} aside {{ flex: 1; display: flex; flex-direction: column }}
h1 {{ font-size: 14pt; margin: 0 0 1mm }} h2 {{ font-size: 10.5pt; margin: 4mm 0 1mm }}
ol {{ margin: 0; padding-left: 5mm }} li {{ margin-bottom: 1.1mm }} p {{ margin: 0 0 1mm }} .s {{ font-size: 7.6pt; line-height: 1.35 }}
.edge {{ fill: none; stroke: #000; stroke-width: .25 }} .fab {{ fill: none; stroke: #444; stroke-width: .07 }}
.pad {{ fill: #e6e6e6; stroke: #aaa; stroke-width: .03 }} .p1 {{ fill: #f2a03d; stroke: #a35f00; stroke-width: .04 }}
.no {{ stroke: #c00; stroke-width: .15 }} .ref {{ font-family: Arial; font-weight: bold; text-anchor: middle; dominant-baseline: central;
  paint-order: stroke; stroke: #fff; stroke-width: .16; stroke-linejoin: round }}
.dnp {{ fill: #c00 }} .k {{ display: inline-block; width: 4mm; height: 3mm; vertical-align: middle; border: .2mm solid #a35f00; background: #f2a03d }}
</style><div class="page">{svg}<aside><h1>{TITLE}</h1>
<p>Складальне креслення, вигляд згори. Плата {w:g} × {h:g} мм, 4 шари, 1,6 мм. Масштаб довільний.</p>
<h2>Позначення</h2><p><span class="k"></span> контакт 1. У D1, D3, D4, D11, D13, D14 це катод, у C40 і C42 — плюс.
D2, D6, D7, D106, D107 двонапрямлені, орієнтація байдужа. Червоне й перекреслене — не встановлювати.</p>
<h2>Вимоги до монтажу</h2><ol>{"".join(f"<li>{r}</li>" for r in rules)}</ol>
<h2>Площадки з перехідними отворами</h2><p class="s">Позиція: номер контакту. {html.escape(holes_text)}.</p>
<h2>Файли</h2><p class="s">{NAME}_spec.xlsx — специфікація; {NAME}_pos.csv — координати, мм від лівого нижнього кута плати,
кути KiCad проти годинникової стрілки; {NAME}_gerbers.zip — плата і трафарет.</p></aside></div></html>"""


def to_pdf(page, path):
    browser = next((b for b in BROWSERS if b and os.path.exists(b)), None)
    if not browser:
        raise SystemExit("не знайдено Edge чи Chrome: задати шлях у змінній BROWSER")
    if os.path.exists(path):
        os.remove(path)
    # браузер може ще тримати файли профілю; у Python 3.9 із KiCad для macOS такого параметра немає
    lax = {"ignore_cleanup_errors": True} if sys.version_info >= (3, 10) else {}
    with tempfile.TemporaryDirectory(**lax) as tmp:
        src = Path(tmp, "sheet.html")
        src.write_text(page, encoding="utf-8")
        subprocess.run([browser, "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/profile", "--no-pdf-header-footer",
                        f"--print-to-pdf={path}", src.as_uri()], check=True, capture_output=True, timeout=120)
        for _ in range(60):                     # Edge повертає керування раніше, ніж дописує файл
            if os.path.exists(path) and os.path.getsize(path):
                break
            time.sleep(0.5)
        time.sleep(1)
    if not os.path.exists(path):
        raise SystemExit("браузер не створив PDF")


def main():
    gerbers = os.path.join(OUT, NAME + "_gerbers.zip")
    pcb = os.path.join(PRJ, "main_module_v2.kicad_pcb")
    if not os.path.exists(gerbers) or os.path.getmtime(gerbers) < os.path.getmtime(pcb):
        raise SystemExit("архів Gerber старіший за плату або відсутній: спершу make_jlc_files.py main_module_v2")
    board = pcbnew.LoadBoard(pcb)
    edge = next(d for d in board.GetDrawings() if d.GetLayerName() == "Edge.Cuts")
    a, b = edge.GetStart(), edge.GetEnd()
    left, right = sorted((mm(a.x), mm(b.x)))
    top, bottom = sorted((mm(a.y), mm(b.y)))
    items, holes, fids = parts(board), via_pads(board), marks(board)
    if len(fids) < 3:
        raise SystemExit("на платі немає реперних знаків: gen_main_module_v2_pcb.py fiducials")
    os.makedirs(DIR, exist_ok=True)
    path = lambda tail: os.path.join(DIR, f"{NAME}_{tail}")
    n = spec(items, path("spec.xlsx"))
    positions(items, fids, path("pos.csv"), left, bottom)
    w, h = right - left, bottom - top
    to_pdf(sheet(items, fids, holes, drawing(items, fids, left, top, w, h), left, bottom, w, h), path("assembly.pdf"))
    files = [path("spec.xlsx"), path("assembly.pdf"), path("pos.csv"), gerbers]
    target = os.path.join(OUT, NAME + "_assembly.zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, os.path.basename(f))
    mounted = [p for p in items if not p["dnp"]]
    print(f"{n} типів, {len(mounted)} деталей на плату: {sum(not p['tht'] for p in mounted)} SMD, "
          f"{sum(p['tht'] for p in mounted)} THT; не встановлювати: {', '.join(p['ref'] for p in items if p['dnp'])}")
    print(f"площадок з отворами: {len(holes)}")
    print("->", target)


if __name__ == "__main__":
    main()
