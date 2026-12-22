#!/usr/bin/env python3
"""PDF 1:1 для травлення осьового модуля v1.1: пластина 151 x 102 мм, 4 плати (на два авто), A4.

  python3 hardware/v1.1/scripts/make_print.py                       # 100 %
  python3 hardware/v1.1/scripts/make_print.py --sx 100.4 --sy 99.7  # поправка на принтер, %

Потрібні kicad-cli, Google Chrome і pypdf. Папір кладуть тонером до міді, тому низ (B.Cu) друкується
як вигляд згори, а верх (F.Cu) - дзеркально.
"""
import argparse
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject

DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
PCB = os.path.join(DIR, "kicad", "Axle_Sensor_Amplifier.kicad_pcb")
CLI = os.environ.get("KICAD_CLI", "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli")
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
OX, OY = 80.0, 80.0                       # лівий верхній кут плати в KiCad
BW, BH = 50.0, 52.5
PAGE_W, PAGE_H = 210.0, 297.0
PW, PH = 151.0, 102.0
PX, PY = (PAGE_W - PW) / 2, (28.0, 150.0)  # дві рамки на аркуші
GAP_X, GAP_Y = 3.0, 1.0                    # пропил між платами
SLOTS = [((PW - 2 * BH - GAP_X) / 2 + i * (BH + GAP_X), (PH - 2 * BW - GAP_Y) / 2 + j * (BW + GAP_Y))
         for j in range(2) for i in range(2)]

ART = {  # ключ: (шари, отвори: 0 - немає, 2 - справжній розмір)
    "bcu": ("B.Cu,Edge.Cuts", 2), "fcu": ("F.Cu,Edge.Cuts", 2),
    "fsilk": ("F.SilkS,Edge.Cuts", 2), "bsilk": ("B.SilkS,Edge.Cuts", 2),
    "bmask": ("B.Mask,Edge.Cuts", 0), "fmask": ("F.Mask,Edge.Cuts", 0),
    "bpads": ("B.Mask", 2), "bcu_only": ("B.Cu", 2)}


def export(key, tmp):
    layers, drill = ART[key]
    out = os.path.join(tmp, key + ".svg")
    subprocess.run([CLI, "pcb", "export", "svg", "--layers", layers, "--black-and-white", "--mode-single",
                    "--page-size-mode", "0", "--exclude-drawing-sheet", "--drill-shape-opt", str(drill),
                    "-o", out, PCB], check=True, capture_output=True)
    s = open(out, encoding="utf-8").read()
    s = re.sub(r"<text\b.*?</text>|<title>.*?</title>|<desc>.*?</desc>", "", s, flags=re.S)
    i = s.index("<svg")
    vb = [float(v) for v in re.search(r'viewBox="([^"]+)"', s[i:]).group(1).split()]
    if vb[:2] != [0, 0] or vb[2] < 200:
        raise SystemExit(f"неочікуваний масштаб SVG: {vb}")
    return s[s.index(">", i) + 1: s.rindex("</svg>")]


def board(art, key, opacity=1):
    """Плата 50 x 52,5 мм у власних координатах; за край виходять лише клемники на шовкографії."""
    return f'<g transform="translate({-OX} {-OY})" opacity="{opacity}">{art[key]}</g>'


def cross(x, y):
    return (f'<circle cx="{x}" cy="{y}" r="1.6" class="l"/>'
            f'<path d="M{x - 3} {y} h6 M{x} {y - 3} v6" class="l"/>')


def plate(art, key, mirror, y0, title):
    g = "".join(f'<g transform="translate({PX + x + BH} {y0 + y}) rotate(90)">{board(art, key)}</g>' for x, y in SLOTS)
    if mirror:
        g = f'<g transform="translate({2 * PX + PW} 0) scale(-1 1)">{g}</g>'
    marks = "".join(cross(x, y) for x in (PX - 6, PX + PW + 6) for y in (y0 + 12, y0 + PH - 12))
    marks += "".join(cross(PX + PW / 2 + d, y) for d in (-50, 50) for y in (y0 + PH + 5,))
    return (f'<text x="{PX}" y="{y0 - 2.5}" class="b">{title}</text>'
            f'<rect x="{PX - .1}" y="{y0 - .1}" width="{PW + .2}" height="{PH + .2}" class="l"/>{marks}{g}')


def ruler():
    y = 270.0
    o = [f'<path d="M{PX} {y} h150" class="l"/>']
    for i in range(151):
        o.append(f'<path d="M{PX + i} {y} v{4 if i % 10 == 0 else 2.6 if i % 5 == 0 else 1.6}" class="l"/>')
        if i % 10 == 0:
            o.append(f'<text x="{PX + i}" y="{y + 7}" class="n" text-anchor="middle">{i}</text>')
    x = 12.0
    o.append(f'<path d="M{x} {PY[0]} v100" class="l"/>')
    for i in range(0, 101, 5):
        o.append(f'<path d="M{x} {PY[0] + i} h{4 if i % 10 == 0 else 2.6}" class="l"/>')
    o.append(f'<text x="{x}" y="{PY[0] + 104}" class="n">100 мм</text>')
    o.append(f'<text x="{PX}" y="{y + 12}" class="t">Після друку перевір лінійки (150 і 100 мм) і рамку '
             f'(151 × 102 мм). Якщо не сходиться, запусти скрипт з --sx / --sy.</text>')
    return "".join(o)


def page(title, body, sx, sy, note="Друк: A4, 100 % («фактичний розмір»), без підгонки під сторінку"):
    c = f"translate({PAGE_W / 2} {PAGE_H / 2}) scale({sx} {sy}) translate({-PAGE_W / 2} {-PAGE_H / 2})"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {PAGE_W} {PAGE_H}" class="page"><g transform="{c}">'
            f'<text x="12" y="13" class="h">{title}</text><text x="12" y="18" class="t">{note}</text>{body}</g></svg>')


def parts():
    """ref -> (значення, x, y, кут, знизу) з файла плати."""
    s, out = open(PCB, encoding="utf-8").read(), {}
    for b in re.split(r"\n\t\(footprint ", s)[1:]:
        b = b.split("\n\t)\n")[0]
        ref = re.search(r'\(property "Reference" "([^"]+)"', b).group(1)
        val = re.search(r'\(property "Value" "([^"]*)"', b).group(1)
        at = re.search(r"\n\t\t\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)", b)
        out[ref] = (val, float(at[1]) - OX, float(at[2]) - OY, float(at[3] or 0), '(layer "B.Cu")' in b[:300])
    vias = [(float(a) - OX, float(b) - OY) for a, b in re.findall(r"\n\t\(via\s+\(at ([-\d.]+) ([-\d.]+)\)", s)]
    return out, vias


def assembly(art):
    comp, vias = parts()
    k = 2.3
    x0 = (PAGE_W - BW * k) / 2
    holes = "".join(f'<circle cx="{x}" cy="{y}" r="0.8" fill="#000"/>' for x, y in vias)
    edge = f'<rect width="{BW}" height="{BH}" class="l"/>'
    top = (f'<g transform="translate({x0} 28) scale({k})">{edge}{board(art, "bcu_only", .13)}'
           f'{board(art, "fsilk")}{holes}</g>')
    val = []
    for ref, (v, x, y, rot, back) in sorted(comp.items()):
        if back:
            v = v.replace(" C0G", "").replace(" 1%", "")
            turn = 90 if ref[0] != "U" and rot % 180 == 90 and v != "BAT54S" else 0
            val.append(f'<text transform="translate({BW - x:.2f} {y:.2f}) rotate({turn})" y=".3" class="v" '
                       f'text-anchor="middle">{v}</text>')
    bot = (f'<g transform="translate({x0} 163) scale({k})">{edge}'
           f'<g transform="translate({BW} 0) scale(-1 1)">{board(art, "bcu_only", .18)}'
           f'{board(art, "bpads", .3)}{board(art, "bsilk")}</g>{"".join(val)}</g>')
    return (f'<text x="{x0}" y="25" class="b">Вигляд згори. Чорні кружки: {len(vias)} дротяних переходів, '
            f'паяти зверху й знизу до встановлення деталей</text>{top}'
            f'<text x="{x0}" y="160" class="b">Вигляд знизу, на мідь. Усі виводи паяти лише тут</text>{bot}')


def fit(art):
    a = f'<g transform="translate(80 33)">{board(art, "bcu", .25)}{board(art, "fsilk")}</g>'
    b = f'<g transform="translate(80 128)">{board(art, "bmask")}</g>'
    note = ("LM2596: на кожен вивід є два отвори. Познач пару, що збіглася з твоїм модулем, і свердли лише її.",
            "Полярність LM2596: вхід (IN) справа, вихід (OUT) зліва, плюси з боку ESP32.",
            "ESP32-C3 і модуль CAN стоять впритул. Поклади їх разом і перевір, що не впираються один в одного й у J4.",
            "Під LM2596 лежать резистори товщиною 2,5 мм: модуль має стояти на 4-5 мм вище за плату.",
            "Не збіглося: не трави плату, спершу виправ посадкове місце.")
    return (f'<text x="{PX}" y="28" class="b">Вигляд згори 1:1. Приклади сюди LM2596, ESP32-C3, модуль CAN, клемники</text>{a}'
            + "".join(f'<text x="{PX}" y="{92 + 4 * i}" class="t">{t}</text>' for i, t in enumerate(note))
            + f'<text x="{PX}" y="123" class="b">Площадки 1:1 (вигляд згори крізь плату), для перевірки SMD-корпусів</text>{b}')


CSS = ("@page{size:210mm 297mm;margin:0}html,body{margin:0}svg.page{display:block;width:210mm;height:297mm;"
       "page-break-after:always}svg.page:last-child{page-break-after:auto}"
       ".h{font:bold 4px Arial}.b{font:bold 2.9px Arial}.t{font:2.6px Arial}.n{font:2.2px Arial}"
       ".v{font:bold .85px Arial;stroke:#fff;stroke-width:.3;paint-order:stroke}"
       ".l{fill:none;stroke:#000;stroke-width:.2}")


def write(pages, name, tmp):
    hp, raw = os.path.join(tmp, name + ".html"), os.path.join(tmp, name + ".raw.pdf")
    open(hp, "w", encoding="utf-8").write(f"<!doctype html><meta charset='utf-8'><style>{CSS}</style>" + "".join(pages))
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--user-data-dir={os.path.join(tmp, name)}", f"--print-to-pdf={raw}", "file://" + hp],
                   check=True, capture_output=True, timeout=90)
    r, w = PdfReader(raw), PdfWriter()
    a4w, a4h = PAGE_W / 25.4 * 72, PAGE_H / 25.4 * 72
    if len(r.pages) != len(pages):
        raise SystemExit(f"{name}: {len(r.pages)} сторінок замість {len(pages)}")
    for p in r.pages:                                     # точний A4, щоб драйвер не масштабував
        t = float(p.mediabox.top)
        p.mediabox = p.cropbox = RectangleObject([0, t - a4h, a4w, t])
        w.add_page(p)
    out = os.path.join(DIR, "print", name)
    w.write(out)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sx", type=float, default=100.0, help="поправка по горизонталі, %%")
    ap.add_argument("--sy", type=float, default=100.0, help="поправка по вертикалі, %%")
    a = ap.parse_args()
    sx, sy = a.sx / 100, a.sy / 100
    os.makedirs(os.path.join(DIR, "print"), exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as ex:
        art = dict(zip(ART, ex.map(lambda k: export(k, tmp), ART)))
        fold = ("Конверт: виріж обидві половини, склади тонером усередину, зведи хрестики на просвіт, "
                "скріпи й встав пластину")
        jobs = {
            "Copper_Plate_151x102_A4.pdf": [
                page("Мідь: 4 плати на одну пластину, по 2 на авто",
                     plate(art, "bcu", False, PY[0], "НИЗ (B.Cu), не дзеркально")
                     + plate(art, "fcu", True, PY[1], "ВЕРХ (F.Cu), дзеркально") + ruler(), sx, sy, fold)],
            "Silkscreen_Plate_151x102_A4.pdf": [
                page("Написи: після травлення",
                     plate(art, "bsilk", False, PY[0], "НИЗ (B.SilkS), не дзеркально")
                     + plate(art, "fsilk", True, PY[1], "ВЕРХ (F.SilkS), дзеркально") + ruler(), sx, sy)],
            "SolderMask_Film_Plate_151x102_A4.pdf": [
                page("Плівка для УФ-маски: чорне не засвічується",
                     plate(art, "bmask", False, PY[0], "НИЗ (B.Mask), тонером до плати")
                     + plate(art, "fmask", True, PY[1], "ВЕРХ (F.Mask), тонером до плати") + ruler(), sx, sy)],
            "Fit_Check_and_Assembly_A4.pdf": [
                page("Перевірка модулів на папері 1:1 (зробити до травлення)", fit(art) + ruler(), sx, sy),
                page("Монтажна карта, збільшено в 2,3 раза", assembly(art), 1, 1,
                     "Номінали підписані на деталях. C3 - 10 мкФ, плюс з боку LM2596. Резистори зверху лягають до модулів")]}
        for f in [ex.submit(write, p, n, tmp) for n, p in jobs.items()]:
            print("saved", f.result())


if __name__ == "__main__":
    main()
