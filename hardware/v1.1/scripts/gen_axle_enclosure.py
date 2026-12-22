#!/usr/bin/env python3
"""
Корпус модуля осі v1.1 (плата Axle_Sensor_Amplifier, 50 x 52,5 мм). PETG, герметизація силіконом і термоклеєм.

Головний файл - enclosure/axle_box.FCStd: таблиця Params, ескізи й тіла PartDesign. Його можна правити у FreeCAD.

  PY=/Applications/FreeCAD.app/Contents/Resources/bin/python
  $PY hardware/v1.1/scripts/gen_axle_enclosure.py             перевірити axle_box.FCStd і оновити STL та STEP
  $PY hardware/v1.1/scripts/gen_axle_enclosure.py --rebuild   побудувати axle_box.FCStd наново; ручні правки в ньому зникнуть

Координати: X праворуч, Y вгору (Y = 52,5 - y у KiCad), Z вгору від низу корпусу, нуль XY у лівому нижньому куті плати.
Якщо перевірка не сходиться, скрипт завершується з кодом 1.
"""
import math
import os
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.append(os.environ.get("FREECAD_LIB", "/Applications/FreeCAD.app/Contents/Resources/lib"))
import FreeCAD as App  # noqa: E402
import MeshPart  # noqa: E402
import Part  # noqa: E402
import Sketcher  # noqa: E402
from FreeCAD import Vector as V  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "enclosure"))
FCSTD = os.path.join(OUT, "axle_box.FCStd")
PCB = os.path.normpath(os.path.join(HERE, "..", "kicad", "Axle_Sensor_Amplifier.kicad_pcb"))
CLI = os.environ.get("KICAD_CLI", "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli")
GUI = os.environ.get("FREECAD_GUI", "/Applications/FreeCAD.app/Contents/MacOS/FreeCAD")
FONT = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"

PARAMS = [
    "Кабелі: зміряй свої",
    ("cable_bus", 6.2, "кабель шини (CAN + живлення), зовнішній діаметр"),
    ("cable_sensor", 4.2, "кабель датчика, зовнішній діаметр"),
    ("hole_extra", 1.0, "на стільки отвір у стінці більший за кабель"),
    "Плата",
    ("pcb_w", 50.0, "ширина"),
    ("pcb_h", 52.5, "висота"),
    ("pcb_t", 1.6, "товщина"),
    ("pcb_gap", 0.3, "зазор навколо плати"),
    ("standoff", 4.0, "під платою: SMD 1,8 мм, підрізані виводи до 2,5 мм"),
    ("tallest", 19.0, "найвища деталь: LM2596, піднятий на 5 мм, сам 14 мм"),
    ("wire_z", 3.5, "вісь вводу дроту в клемник над платою"),
    "Корпус",
    ("side_x", 11.0, "місце на жили збоку (2 жили)"),
    ("side_y", 13.0, "місце на жили згори й знизу (4 жили)"),
    ("wall", 3.0, "стінка"),
    ("floor_t", 3.0, "дно"),
    ("roof_t", 3.0, "верх кришки"),
    ("z_rim", 22.0, "висота стику дна й кришки"),
    ("air", 1.4, "від найвищої деталі до кришки"),
    ("r_out", 5.0, "радіус зовнішніх кутів"),
    "Шов кришки",
    ("lip", 1.4, "бортики по боках канавки"),
    ("groove_w", 3.6, "ширина канавки"),
    ("groove_d", 3.6, "глибина канавки"),
    ("sil_h", 2.2, "висота застиглого силікону, її задає шаблон"),
    ("squeeze", 0.55, "на стільки гребінь входить у силікон"),
    ("tongue_w", 1.8, "ширина гребеня"),
    "Гвинти M3x16, гайка, шайба",
    ("screw_in", 5.5, "від зовнішніх граней до осі гвинта"),
    ("screw_d", 3.4, "отвір під гвинт"),
    ("washer_d", 7.4, "заглиблення під шайбу"),
    ("clamp", 5.0, "товщина кришки під шайбою"),
    ("nut_w", 5.8, "паз під гайку, ширина"),
    ("nut_h", 2.8, "паз під гайку, висота"),
    ("nut_z", 6.0, "від стику до верху гайки"),
    ("bridge", 0.2, "жертовний шар над заглибленням"),
    "Кабельна ванночка",
    ("l_glue", 8.0, "довжина відсіку термоклею"),
    ("l_div", 1.6, "перегородка"),
    ("l_sil", 6.0, "довжина відсіку силікону"),
    ("under", 2.0, "під кабелем"),
    ("side", 3.9, "збоку від кабелю"),
    ("trough_w", 2.4, "стінка ванночки"),
    ("dove", 0.6, "звуження догори з кожного боку: пробка не випаде"),
    ("z_div", 16.5, "верх перегородки, рівень термоклею"),
    ("z_trough", 18.5, "верх ванночки, рівень силікону"),
    "Вушка",
    ("ear_len", 13.0, "виступ"),
    ("ear_w", 18.0, "ширина"),
    ("ear_t", 4.5, "товщина"),
    ("ear_hole", 4.4, "отвір M4"),
    ("ear_y1", 27.0, "центр верхнього вушка від низу плати"),
    ("ear_y2", 3.5, "центр нижнього вушка від низу плати"),
    "Обчислюється саме, не змінюй",
    ("z_pcb", "=floor_t + standoff", "низ плати"),
    ("z_top", "=z_pcb + pcb_t", "верх плати"),
    ("z_cable", "=z_top + wire_z", "вісь кабелів"),
    ("z_ceil", "=z_top + tallest + air", "стеля кришки"),
    ("z_end", "=z_ceil + roof_t", "верх корпусу"),
    ("ox", "=pcb_gap + side_x + wall", "від зовнішньої грані до плати по X"),
    ("oy", "=pcb_gap + side_y + wall", "від зовнішньої грані до плати по Y"),
    ("box_w", "=pcb_w + 2 * ox", "корпус по X"),
    ("box_h", "=pcb_h + 2 * oy", "корпус по Y"),
    ("rim_c", "=lip + groove_w / 2", "від зовнішньої грані до осі канавки"),
    ("d_in", "=groove_w / 2 + lip", "від осі канавки до внутрішнього краю"),
    ("corbel", "=2 * lip + groove_w - wall", "виступ фланця всередину, 45 градусів"),
    ("z_corb", "=z_rim - groove_d - lip - corbel", "початок виступу"),
    ("tongue_h", "=groove_d - sil_h + squeeze", "висота гребеня"),
    ("diag_c", "=screw_in * sqrt(2) + screw_d / 2 + 1.8 mm + groove_w / 2", "від кута корпусу до осі канавки: обходить гвинт"),
    ("diag_mid", "=(box_w + box_h) / 2 / sqrt(2) - diag_c", "від центра до осі канавки на зрізаному куті"),
]
NAMES = [q[0] for q in PARAMS if isinstance(q, tuple)]

# упори кришки, координати KiCad: у цих місцях плата згори порожня
POSTS = [(14.2, 2.3), (48.2, 50.2), (45.5, 37.8)]
# назва: (підпис, кут назовні, центр (x, y) на зовнішній грані, параметр діаметра)
GLANDS = {
    "SensorL": ("Датчик L", 180, ("-Params.ox", "Params.pcb_h - 5.45 mm"), "Params.cable_sensor"),
    "SensorR": ("Датчик R", 0, ("Params.pcb_w + Params.ox", "Params.pcb_h - 5.45 mm"), "Params.cable_sensor"),
    "BusTop": ("Шина вгорі", 90, ("29.58 mm", "Params.pcb_h + Params.oy"), "Params.cable_bus"),
    "BusBottom": ("Шина внизу", 270, ("35.22 mm", "-Params.oy"), "Params.cable_bus"),
}
FILES = {"Base": "axle_box_base", "Lid": "axle_box_lid", "Scraper": "silicone_scraper"}


# --- таблиця -------------------------------------------------------------------------------------------------------

def fill_sheet(doc):
    s = doc.addObject("Spreadsheet::Sheet", "Params")
    for c, t in zip("ABC", ("Параметр", "Значення", "Що це")):
        s.set(c + "1", t); s.setStyle(c + "1", "bold")
    for r, q in enumerate(PARAMS, 2):
        if isinstance(q, str):
            s.set(f"A{r}", q); s.setStyle(f"A{r}", "bold"); s.setBackground(f"A{r}:C{r}", (0.85, 0.89, 0.94))
            continue
        name, val, note = q
        s.set(f"A{r}", name); s.set(f"C{r}", note)
        s.setAlias(f"B{r}", name)
        s.set(f"B{r}", val if isinstance(val, str) else f"={val} mm")
    s.setColumnWidth("A", 130); s.setColumnWidth("B", 90); s.setColumnWidth("C", 420)


def read_params(doc):
    return SimpleNamespace(**{n: float(doc.Params.get(n).Value) for n in NAMES})


# --- ескізи: кожен розмір прив'язано до таблиці -----------------------------------------------------------------------

class Builder:
    def __init__(self, doc):
        self.doc, self.p = doc, read_params(doc)

    def num(self, e):
        """Число з виразу FreeCAD: потрібне, щоб ескіз народився вже в правильному положенні."""
        return eval(re.sub(r" (mm|deg)\b", "", e), {"Params": self.p, "sqrt": math.sqrt, "cos": lambda a: math.cos(math.radians(a))})

    def sketch(self, body, name, label, at, rot=None):
        """at: вирази для X, Y, Z початку ескізу. Без тіла ескіз стоїть сам."""
        rot = rot or App.Rotation()
        pos = V(*(self.num(e) for e in at))
        if body is None:
            sk = self.doc.addObject("Sketcher::SketchObject", name)
            sk.Placement = App.Placement(pos, rot); path = ".Placement.Base."
        else:
            sk = body.newObject("Sketcher::SketchObject", name)
            on_xy(body, sk)
            sk.AttachmentOffset = App.Placement(pos, rot); path = ".AttachmentOffset.Base."
        for a, e in zip("xyz", at):
            sk.setExpression(path + a, e)
        sk.Label = label
        return sk

    def constrain(self, sk, cons):
        """cons: (обмеження без числа, вираз або None)."""
        ids = sk.addConstraint([Sketcher.Constraint(*c, self.num(e)) if e else Sketcher.Constraint(*c) for c, e in cons])
        for i, (_, e) in zip(ids, cons):
            if e:
                sk.setExpression(f"Constraints[{i}]", e)

    def loop(self, sk, sides):
        """Контур зі сторін: (вид, знак, вираз відстані до початку, вираз радіуса у вершині після сторони).
        Вид: H - горизонталь, V - вертикаль, D+ і D- - під 45 градусів. Знак каже, з якого боку від початку сторона."""
        n, g0, q = len(sides), sk.GeometryCount, math.sqrt(0.5)
        nrm = {"H": (0, 1), "V": (1, 0), "D+": (q, q), "D-": (q, -q)}
        ln = [(nrm[k][0] * s, nrm[k][1] * s, self.num(e)) for k, s, e, _ in sides]

        def cross(a, b):
            det = a[0] * b[1] - a[1] * b[0]
            return V((a[2] * b[1] - a[1] * b[2]) / det, (a[0] * b[2] - a[2] * b[0]) / det, 0)
        vert = [cross(ln[i], ln[(i + 1) % n]) for i in range(n)]          # вершина після сторони i
        ends = [[vert[i - 1], vert[i]] for i in range(n)]
        arcs = {}
        for i, (_, _, _, r) in enumerate(sides):
            if r:
                j, v, r_ = (i + 1) % n, vert[i], self.num(r)
                a, b = (vert[i - 1] - v).normalize(), (vert[j] - v).normalize()
                half = a.getAngle(b) / 2
                ends[i][1], ends[j][0] = v + a * (r_ / math.tan(half)), v + b * (r_ / math.tan(half))
                arcs[i] = v + (a + b).normalize() * (r_ / math.sin(half)), r_
        geo, order = [Part.LineSegment(*e) for e in ends], {}
        for i, (c, r_) in arcs.items():
            t0, t1 = (math.atan2(e.y - c.y, e.x - c.x) for e in (ends[i][1], ends[(i + 1) % n][0]))
            ccw = (t1 - t0) % (2 * math.pi) < math.pi
            order[i] = (g0 + len(geo), *((1, 2) if ccw else (2, 1)))
            a0, a1 = (t0, t1) if ccw else (t1, t0)
            geo.append(Part.ArcOfCircle(Part.Circle(c, V(0, 0, 1), r_), a0, a1 if a1 > a0 else a1 + 2 * math.pi))
        sk.addGeometry(geo, False)
        cons, diag, radii = [], None, {}
        for i, (kind, _, e, r) in enumerate(sides):
            g, j = g0 + i, g0 + (i + 1) % n
            if i in order:
                a, s, t = order[i]
                cons += [(("Tangent", g, 2, a, s), None), (("Tangent", a, t, j, 1), None)]
                cons.append((("Equal", radii[r], a), None) if r in radii else (("Radius", a), r))
                radii.setdefault(r, a)
            else:
                cons.append((("Coincident", g, 2, j, 1), None))
            if kind == "H":
                cons.append((("Horizontal", g), None))
            elif kind == "V":
                cons.append((("Vertical", g), None))
            elif diag is None:
                diag = g, kind; d = ends[i][1] - ends[i][0]
                cons.append((("Angle", g, math.atan2(d.y, d.x)), None))
            else:
                cons.append((("Parallel" if kind == diag[1] else "Perpendicular", diag[0], g), None))
            cons.append((("PointOnObject", g, 1, -1 if kind == "H" else -2), None) if e == "0" else (("Distance", -1, 1, g), e))
        self.constrain(sk, cons)

    def rect(self, sk, x0, y0, x1, y1):
        self.loop(sk, [("H", 1, y0, None), ("V", 1, x1, None), ("H", 1, y1, None), ("V", 1, x0, None)])

    def octagon(self, sk, d, cut=None):
        """Контур, паралельний осі канавки, зсунутий усередину на d. Початок ескізу в центрі корпусу."""
        hw, hh = (f"Params.{b} / 2 - Params.rim_c - ({d})" for b in ("box_w", "box_h"))
        dg, r = f"Params.diag_mid - ({cut or d})", f"6 mm - ({d})"
        self.loop(sk, [("H", -1, hh, r), ("D-", 1, dg, r), ("V", 1, hw, r), ("D+", 1, dg, r),
                       ("H", 1, hh, r), ("D-", -1, dg, r), ("V", -1, hw, r), ("D+", -1, dg, r)])

    def ring(self, sk, width):
        self.octagon(sk, f"-{width} / 2"); self.octagon(sk, f"{width} / 2")

    def outline(self, sk):
        hw, hh, r = "Params.box_w / 2", "Params.box_h / 2", "Params.r_out"
        self.loop(sk, [("H", -1, hh, r), ("V", 1, hw, r), ("H", 1, hh, r), ("V", -1, hw, r)])

    def circles(self, sk, d, pts):
        first = None
        for x, y in pts:
            g = sk.addGeometry(Part.Circle(V(self.num(x), self.num(y), 0), V(0, 0, 1), self.num(d) / 2), False)
            self.constrain(sk, [(("DistanceX", -1, 1, g, 3), x), (("DistanceY", -1, 1, g, 3), y),
                                (("Diameter", g), d) if first is None else (("Equal", first, g), None)])
            first = g if first is None else first

    def points(self, sk, pts):
        n, c = len(pts), [V(self.num(x), self.num(y), 0) for x, y in pts]
        sk.addGeometry([Part.LineSegment(c[i], c[(i + 1) % n]) for i in range(n)], False)
        cons = [(("Coincident", i, 2, (i + 1) % n, 1), None) for i in range(n)]
        for i, (x, y) in enumerate(pts):
            cons += [(("DistanceX", -1, 1, i, 1), x), (("DistanceY", -1, 1, i, 1), y)]
        self.constrain(sk, cons)

    def trapezoid(self, sk, w, z0, z1):
        """Переріз ванночки: симетричний, угорі вужчий."""
        a, y0, y1 = self.num(w) / 2, self.num(z0), self.num(z1)
        c = [V(-a, y0, 0), V(a, y0, 0), V(a - self.p.dove, y1, 0), V(self.p.dove - a, y1, 0)]
        sk.addGeometry([Part.LineSegment(c[i], c[(i + 1) % 4]) for i in range(4)], False)
        self.constrain(sk, [(("Coincident", i, 2, (i + 1) % 4, 1), None) for i in range(4)] + [
            (("Symmetric", 0, 1, 0, 2, -2), None), (("Symmetric", 2, 1, 2, 2, -2), None),
            (("DistanceX", 0, 1, 0, 2), w), (("DistanceX", 2, 2, 2, 1), f"{w} - 2 * Params.dove"),
            (("DistanceY", -1, 1, 0, 1), z0), (("DistanceY", -1, 1, 2, 1), z1)])

    def divider(self, sk, w, slot, z0, zc, z1):
        """Перегородка з U-прорізом під кабель."""
        a, s, y0, yc, y1 = self.num(w) / 2, self.num(slot) / 2, *(self.num(e) for e in (z0, zc, z1))
        c = [V(-a, y0, 0), V(a, y0, 0), V(a, y1, 0), V(s, y1, 0), V(s, yc, 0), V(-s, yc, 0), V(-s, y1, 0), V(-a, y1, 0)]
        sk.addGeometry([Part.LineSegment(c[i], c[j]) for i, j in ((0, 1), (1, 2), (2, 3), (3, 4), (5, 6), (6, 7), (7, 0))], False)
        sk.addGeometry(Part.ArcOfCircle(Part.Circle(V(0, yc, 0), V(0, 0, 1), s), math.pi, 2 * math.pi), False)   # номер 7
        self.constrain(sk, [(("Coincident", i, 2, i + 1, 1), None) for i in (0, 1, 2, 4, 5)] + [
            (("Coincident", 6, 2, 0, 1), None), (("Tangent", 3, 2, 7, 2), None), (("Coincident", 7, 1, 4, 1), None),
            (("Symmetric", 0, 1, 0, 2, -2), None), (("Symmetric", 6, 1, 1, 2, -2), None), (("Symmetric", 5, 1, 2, 2, -2), None),
            (("Symmetric", 4, 1, 3, 2, -2), None), (("Vertical", 1), None), (("Vertical", 3), None), (("Horizontal", 2), None),
            (("DistanceX", 0, 1, 0, 2), w), (("DistanceX", 5, 1, 2, 2), slot), (("DistanceY", -1, 1, 0, 1), z0),
            (("DistanceY", -1, 1, 7, 3), zc), (("DistanceY", -1, 1, 1, 2), z1)])

    def op(self, body, kind, name, label, sk, length, flip=False):
        """Pad росте за нормаллю ескізу, Pocket ріже проти неї; flip міняє напрямок."""
        f = body.newObject("PartDesign::" + kind, name)
        f.Profile, f.Reversed, f.Label = sk, flip, label
        f.setExpression("Length", length)
        return f


CENTER = ("Params.pcb_w / 2", "Params.pcb_h / 2")
FAR = "20 mm"          # запас, щоб розміри деталей зовні корпусу теж були додатні


def on_xy(body, o):
    o.AttachmentSupport = [(next(x for x in body.Origin.OriginFeatures if x.Role == "XY_Plane"), "")]
    o.MapMode = "FlatFace"


def corner(pad="0 mm"):
    """Початок ескізу в лівому нижньому куті корпусу, зсунутий назовні на pad."""
    return f"-Params.ox - {pad}", f"-Params.oy - {pad}"


def kx(e):
    return f"Params.ox + ({e if isinstance(e, str) else f'{e} mm'})"


def ky(e):
    """y з KiCad у координату ескізу."""
    return f"Params.oy + Params.pcb_h - ({e if isinstance(e, str) else f'{e} mm'})"


def screw_pts(pad="0 mm"):
    lo = f"{pad} + Params.screw_in"
    return [(x, y) for x in (lo, f"{pad} + Params.box_w - Params.screw_in") for y in (lo, f"{pad} + Params.box_h - Params.screw_in")]


def outward(ang):
    """Ескіз стоїть сторч: X уздовж стінки, Y догори, нормаль назовні."""
    return App.Rotation(V(0, 0, 1), ang).multiply(App.Rotation(V(0, 1, 0), V(0, 0, 1), V(1, 0, 0), "ZXY"))


def shifted(at, ang, by):
    """Точка на відстані by назовні від грані."""
    dirs = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[ang]
    return tuple(f"{e} {'+' if s > 0 else '-'} ({by})" if s else e for e, s in zip(at, dirs))


def gland_dims(d):
    return f"{d} + 2 * Params.side", f"Params.z_cable - {d} / 2 - Params.under", "Params.l_glue + Params.l_div + Params.l_sil"


def build_base(b, body):
    s = b.sketch(body, "BaseOutline", "Контур корпусу", (*CENTER, "0 mm")); b.outline(s)
    b.op(body, "Pad", "BasePad", "Корпус", s, "Params.z_rim")
    lo = b.sketch(body, "CavityLow", "Порожнина: ескіз", (*CENTER, "Params.z_corb")); b.octagon(lo, "Params.wall - Params.rim_c", "Params.d_in")
    hi = b.sketch(body, "CavityHigh", "Порожнина вгорі: ескіз", (*CENTER, "Params.z_corb + Params.corbel")); b.octagon(hi, "Params.d_in")
    b.op(body, "Pocket", "CavityLowCut", "Порожнина", lo, "Params.z_corb - Params.floor_t")
    f = body.newObject("PartDesign::SubtractiveLoft", "CorbelCut")
    f.Profile, f.Sections, f.Ruled, f.Label = lo, [hi], True, "Скіс 45° під канавкою"
    b.op(body, "Pocket", "CavityHighCut", "Порожнина вгорі", hi, "Params.z_rim - Params.z_corb - Params.corbel", True)

    # полички під край плати й бортики навколо неї
    o, g = "Params.pcb_gap + 2 mm", "Params.pcb_gap"
    left, right = ((1, 9.5), (16, 29), (37.5, 52)), ((1, 9.5), (16, 29), (35, 52))
    for name, label, inner, low, length in (
            ("Ledges", "Полички", "1.5 mm", "Params.pcb_h - 1.2 mm", "Params.standoff"),
            ("Guides", "Бортики", f"-({g})", f"Params.pcb_h + {g}", "Params.standoff + Params.pcb_t - 0.3 mm")):
        s = b.sketch(body, name + "Side", label + " збоку: ескіз", (*corner(), "Params.floor_t"))
        for y0, y1 in left:
            b.rect(s, kx(f"-({o})"), ky(y1), kx(inner), ky(y0))
        for y0, y1 in right:
            b.rect(s, kx(f"Params.pcb_w - ({inner})"), ky(y1), kx(f"Params.pcb_w + {o}"), ky(y0))
        b.op(body, "Pad", name + "SidePad", label + " збоку", s, length)
        s = b.sketch(body, name + "Ends", label + " згори й знизу: ескіз", (*corner(), "Params.floor_t"))
        b.rect(s, kx(10.5), ky(inner), kx(39.5), ky(f"-({o})"))
        b.rect(s, kx(25), ky(f"Params.pcb_h + {o}"), kx(49), ky(low))
        b.op(body, "Pad", name + "EndsPad", label + " згори й знизу", s, length)

    s = b.sketch(body, "HookSketch", "Гачок: ескіз", ("-Params.ox", "Params.pcb_h - 18 mm", "0 mm"), App.Rotation(V(1, 0, 0), 90))
    zt, zg = "Params.z_top", "Params.z_top - 1.3 mm"
    b.points(s, [(kx(x), z) for x, z in ((f"-({o})", zg), (f"-({g})", zg), (f"-({g})", f"{zt} - 0.15 mm"), (1.2, f"{zt} + 1.35 mm"),
                                         (1.2, f"{zt} + 2 mm"), (0.6, f"{zt} + 2.4 mm"), (f"-({o})", f"{zt} + 2.4 mm"))])
    b.op(body, "Pad", "Hook", "Гачок для лівого краю плати", s, "10 mm")

    for n, (label, ang, at, d) in GLANDS.items():
        (w, zf, length), r = gland_dims(d), outward(ang)
        s = b.sketch(body, n + "Block", label + ": ескіз блока", (*at, "0 mm"), r)
        half = f"({w}) / 2 + Params.trough_w"
        b.loop(s, [("H", 1, "0", None), ("V", 1, half, None), ("H", 1, "Params.z_trough", None), ("V", -1, half, None)])
        b.op(body, "Pad", n + "BlockPad", label + ": блок", s, length)
        s = b.sketch(body, n + "Bath", label + ": ескіз ванночки", (*at, "0 mm"), r); b.trapezoid(s, w, zf, "Params.z_trough")
        b.op(body, "Pocket", n + "BathCut", label + ": ванночка", s, length, True)
        s = b.sketch(body, n + "Div", label + ": ескіз перегородки", (*shifted(at, ang, "Params.l_glue"), "0 mm"), r)
        b.divider(s, f"({w} + 1 mm)", f"({d} + 0.8 mm)", f"{zf} - 0.5 mm", "Params.z_cable", "Params.z_div")
        b.op(body, "Pad", n + "DivPad", label + ": перегородка", s, "Params.l_div")
        s = b.sketch(body, n + "Hole", label + ": ескіз отвору", (*at, "0 mm"), r)
        c = s.addGeometry(Part.Circle(V(0, b.p.z_cable, 0), V(0, 0, 1), b.num(f"({d} + Params.hole_extra) / 2")), False)
        b.constrain(s, [(("PointOnObject", c, 3, -2), None), (("DistanceY", -1, 1, c, 3), "Params.z_cable"), (("Diameter", c), f"{d} + Params.hole_extra")])
        b.op(body, "Pocket", n + "HoleCut", label + ": отвір", s, "Params.wall + Params.corbel + 1 mm")

    s = b.sketch(body, "Ears", "Вушка: ескіз", (*corner(FAR), "0 mm"))
    holes = []
    for y in ("Params.ear_y1", "Params.ear_y2"):
        yc = f"{FAR} + Params.oy + {y}"
        y0, y1 = f"{yc} - Params.ear_w / 2", f"{yc} + Params.ear_w / 2"
        for wall, sg in ((FAR, "-"), (f"{FAR} + Params.box_w", "+")):
            far, hx, r = f"{wall} {sg} Params.ear_len", f"{wall} {sg} 7 mm", "3 mm"
            b.loop(s, [("H", 1, y0, r), ("V", 1, far, r), ("H", 1, y1, None), ("V", 1, wall, None)] if sg == "+" else
                   [("H", 1, y0, None), ("V", 1, wall, None), ("H", 1, y1, r), ("V", 1, far, r)])
            b.rect(s, f"{hx} - 1.6 mm", f"{yc} - 6.8 mm", f"{hx} + 1.6 mm", f"{yc} + 1 mm")
            holes.append((hx, f"{yc} + 4.8 mm"))
    b.circles(s, "Params.ear_hole", holes)
    b.op(body, "Pad", "EarsPad", "Вушка", s, "Params.ear_t")

    s = b.sketch(body, "Groove", "Канавка: ескіз", (*CENTER, "Params.z_rim")); b.ring(s, "Params.groove_w")
    b.op(body, "Pocket", "GrooveCut", "Канавка під силікон", s, "Params.groove_d")
    s = b.sketch(body, "BaseScrews", "Отвори гвинтів: ескіз", (*corner(), "Params.z_rim")); b.circles(s, "Params.screw_d", screw_pts())
    b.op(body, "Pocket", "BaseScrewsCut", "Отвори гвинтів", s, "Params.nut_z + Params.nut_h + 3.5 mm")
    s = b.sketch(body, "Nuts", "Пази гайок: ескіз", (*corner(FAR), "Params.z_rim - Params.nut_z"))
    half = "Params.nut_w / 2 / cos(30 deg)"
    for x, y in screw_pts(FAR):
        y0, y1 = f"{y} - Params.nut_w / 2", f"{y} + Params.nut_w / 2"
        if "box_w" in x:
            b.rect(s, f"{x} - {half}", y0, f"{x} + Params.screw_in + 1 mm", y1)
        else:
            b.rect(s, f"{x} - Params.screw_in - 1 mm", y0, f"{x} + {half}", y1)
    return b.op(body, "Pocket", "NutsCut", "Пази гайок", s, "Params.nut_h")


def build_texts(b):
    """Написи на кришці. Створюються першими: Draft щоразу перераховує весь документ."""
    import Draft
    cx, cy = CENTER
    texts = b.doc.addObject("App::DocumentObjectGroup", "Texts"); texts.Label = "Написи на кришці"
    for t, size, x, y in (("TechBIT", 10, cx, f"{cy} + 5 mm"), ("axle v1.1", 7, cx, f"{cy} - 7 mm"),
                             ("L", 9, "-Params.ox + 10 mm", "Params.pcb_h - 5.45 mm"), ("R", 9, "Params.pcb_w + Params.ox - 10 mm", "Params.pcb_h - 5.45 mm"),
                             ("BUS", 6, "29.58 mm", "Params.pcb_h + Params.oy - 8 mm"), ("BUS", 6, "35.22 mm", "-Params.oy + 8 mm")):
        o = Draft.make_shapestring(t, FONT, size)
        b.doc.recompute([o])
        c = o.Shape.BoundBox.Center
        texts.addObject(o)
        o.Label = f"Напис {t}"
        for a, e in zip("xyz", (f"{x} - ({c.x:.4f} mm)", f"{y} - ({c.y:.4f} mm)", "Params.z_end")):
            o.setExpression(".Placement.Base." + a, e)


def build_lid(b, body):
    s = b.sketch(body, "LidOutline", "Контур кришки", (*CENTER, "Params.z_rim")); b.outline(s)
    b.op(body, "Pad", "LidPad", "Кришка", s, "Params.z_end - Params.z_rim")
    s = b.sketch(body, "LidCavity", "Порожнина кришки: ескіз", (*CENTER, "Params.z_rim")); b.octagon(s, "Params.d_in")
    b.op(body, "Pocket", "LidCavityCut", "Порожнина кришки", s, "Params.z_ceil - Params.z_rim", True)
    s = b.sketch(body, "Tongue", "Гребінь: ескіз", (*CENTER, "Params.z_rim")); b.ring(s, "Params.tongue_w")
    b.op(body, "Pad", "TonguePad", "Гребінь", s, "Params.tongue_h", True)
    s = b.sketch(body, "Posts", "Упори плати: ескіз", (*corner(), "Params.z_ceil")); b.circles(s, "4 mm", [(kx(x), ky(y)) for x, y in POSTS])
    b.op(body, "Pad", "PostsPad", "Упори плати", s, "Params.z_ceil - Params.z_top - 0.6 mm", True)
    for i, (x, y) in enumerate(POSTS, 1):
        c = body.newObject("PartDesign::AdditiveCone", f"PostRoot{i}")
        on_xy(body, c)
        c.Radius1, c.Radius2, c.Height, c.Label = 2, 3.5, 2.5, f"Корінь упора {i}"
        for a, e in zip("xyz", (f"{x} mm", f"Params.pcb_h - {y} mm", "Params.z_ceil - 2.5 mm")):
            c.setExpression(".AttachmentOffset.Base." + a, e)
    s = b.sketch(body, "LidScrews", "Отвори гвинтів у кришці: ескіз", (*corner(), "Params.z_rim")); b.circles(s, "Params.screw_d", screw_pts())
    b.op(body, "Pocket", "LidScrewsCut", "Отвори гвинтів у кришці", s, "Params.clamp - Params.bridge", True)
    s = b.sketch(body, "Washers", "Заглиблення шайб: ескіз", (*corner(), "Params.z_end")); b.circles(s, "Params.washer_d", screw_pts())
    b.op(body, "Pocket", "WashersCut", "Заглиблення під шайби", s, "Params.z_end - Params.z_rim - Params.clamp")
    # одна операція на всі написи: шість окремих рахувалися втричі довше
    sb = body.newObject("PartDesign::SubShapeBinder", "TextFaces"); sb.Label = "Написи разом"
    sb.Support = [(o, ("",)) for o in b.doc.Texts.Group]
    return b.op(body, "Pocket", "TextCut", "Гравіювання", sb, "0.5 mm")


def build_scraper(b, body):
    """Плечі їдуть по бортиках канавки, язичок знімає зайвий силікон до висоти sil_h."""
    s = b.sketch(body, "ScraperOutline", "Шаблон: ескіз", ("-20 mm", "-5 mm", "0 mm"))
    r, base, half = "3 mm", "5 mm", "(Params.groove_w - 0.4 mm) / 2"
    b.loop(s, [("H", 1, f"{base} - (Params.groove_d - Params.sil_h)", None), ("V", 1, f"20 mm + {half}", None), ("H", 1, base, r),
               ("V", 1, "35 mm", r), ("H", 1, "50 mm", r), ("V", 1, "5 mm", r), ("H", 1, base, None), ("V", 1, f"20 mm - {half}", None)])
    b.circles(s, "7 mm", [("20 mm", "42 mm")])
    return b.op(body, "Pad", "ScraperPad", "Шаблон", s, "2.4 mm")


def load_board():
    """Плата з KiCad як STEP. LM2596, ESP32 і модуль CAN у STEP не потрапляють, їх додають габарити."""
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "b.step")
        subprocess.run([CLI, "pcb", "export", "step", "--subst-models", "-o", f, PCB], capture_output=True)
        # код виходу 2 лише через VRML-моделі, яких STEP не вміє; важливо, чи з'явився файл
        s = Part.Shape(); s.read(f)
    s.translate(V(-80, 80 + 52.5, 0))
    return s


def build_reference(b):
    """Довідкові тіла: де лежать плата, силікон, термоклей і кабелі. Їх не друкують."""
    doc = b.doc

    def add(kind, name, label, **props):
        o = doc.addObject(kind, name); o.Label = label
        for q, v in props.items():
            setattr(o, q, v)
        return o

    def expr(o, **e):
        for q, v in e.items():
            o.setExpression(f".Placement.Base.{q}" if q in "xyz" else q, v)

    board = add("Part::Feature", "Board", "Плата з KiCad", Shape=load_board()); expr(board, z="Params.z_pcb")
    boxes = []
    for n, x0, y0, x1, y1, z0, h in (("LM2596", 0.75, 10.75, 49.25, 33.75, 4, "Params.tallest - 4 mm"), ("ESP32", -1.5, 33.9, 23.3, 52.0, 0, "16.5 mm"),
                                     ("CAN", 22.9, 34.0, 39.1, 42.6, 0, "14.5 mm")):
        o = add("Part::Box", "Env" + n, f"{n}: габарит із запасом", Length=x1 - x0, Width=y1 - y0)
        expr(o, Height=h, x=f"{x0} mm", y=f"Params.pcb_h - {y1} mm", z=f"Params.z_top + {z0} mm"); boxes.append(o)
    mods = add("Part::Compound", "Modules", "Модулі: габарити", Links=boxes)

    ring = add("PartDesign::Body", "SilRing", "Силікон у канавці")
    s = b.sketch(ring, "SilRingSketch", "Силікон: ескіз", (*CENTER, "Params.z_rim - Params.groove_d")); b.ring(s, "Params.groove_w")
    ring.Tip = b.op(ring, "Pad", "SilRingPad", "Силікон", s, "Params.sil_h")

    baths, glue, cables, divs = [], [], [], []
    for n, (label, ang, at, d) in GLANDS.items():
        w, zf, length = gland_dims(d)
        s = b.sketch(None, n + "BathRef", label + ": переріз ванночки", (*at, "0 mm"), outward(ang)); b.trapezoid(s, w, zf, "Params.z_trough")
        o = add("Part::Extrusion", n + "BathVol", label + ": об'єм ванночки", Base=s, DirMode="Normal", Solid=True)
        expr(o, LengthFwd=length); baths.append(o)
        s = b.sketch(None, n + "DivRef", label + ": переріз перегородки", (*shifted(at, ang, "Params.l_glue"), "0 mm"), outward(ang))
        b.divider(s, f"({w} + 1 mm)", f"({d} + 0.8 mm)", f"{zf} - 0.5 mm", "Params.z_cable", "Params.z_div")
        o = add("Part::Extrusion", n + "DivVol", label + ": об'єм перегородки", Base=s, DirMode="Normal", Solid=True)
        expr(o, LengthFwd="Params.l_div"); divs.append(o)
        o = add("Part::Box", n + "GlueBox", label + ": рівень термоклею")
        lx, ly = ("Params.l_glue", w) if ang in (0, 180) else (w, "Params.l_glue")
        x = {0: at[0], 180: f"{at[0]} - Params.l_glue"}.get(ang, f"{at[0]} - ({w}) / 2")
        y = {90: at[1], 270: f"{at[1]} - Params.l_glue"}.get(ang, f"{at[1]} - ({w}) / 2")
        expr(o, Length=lx, Width=ly, Height="Params.z_div", x=x, y=y, z="0 mm"); glue.append(o)
        # кабель починається за 3 мм усередині корпусу
        o = add("Part::Cylinder", n + "Cable", label + ": кабель", Height=60, Placement=App.Placement(V(), outward(ang)))
        px, py = shifted(at, ang, "0 mm - Params.wall - 3 mm")
        expr(o, Radius=f"{d} / 2", x=px, y=py, z="Params.z_cable"); cables.append(o)
    bv, gv, cv, dv = (add("Part::Compound", n, lb, Links=l) for n, lb, l in (
        ("BathVols", "Об'єми ванночок", baths), ("GlueBoxes", "Рівні термоклею", glue), ("Cables", "Кабелі", cables), ("DivVols", "Перегородки", divs)))
    tool = add("Part::MultiFuse", "NotSilicone", "Усе, крім силікону", Shapes=[gv, dv, cv])
    sil = add("Part::Cut", "SilGlands", "Силікон у ванночках", Base=bv, Tool=tool)
    raw = add("Part::MultiCommon", "GlueRaw", "Термоклей разом із кабелем", Shapes=[bv, gv])
    return board, mods, ring, sil, add("Part::Cut", "Glue", "Термоклей", Base=raw, Tool=cv), cv


def build(path):
    doc = App.newDocument("axle_box")
    fill_sheet(doc); doc.recompute()
    b = Builder(doc)
    build_texts(b)
    prn = doc.addObject("App::DocumentObjectGroup", "Print"); prn.Label = "Друкувати"
    ref = doc.addObject("App::DocumentObjectGroup", "Reference"); ref.Label = "Довідкове, не друкувати"
    for name, label, fn in (("Base", "Дно", build_base), ("Lid", "Кришка", build_lid), ("Scraper", "Шаблон для силікону", build_scraper)):
        body = doc.addObject("PartDesign::Body", name); body.Label = label
        body.Tip = fn(b, body)
        prn.addObject(body)
    doc.Scraper.Placement.Base = V(-75, 0, 0)          # поруч із корпусом, щоб не заважав
    for o in build_reference(b):
        ref.addObject(o)
    doc.recompute()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path[:-6] + ".tmp.FCStd"
    doc.saveCopy(tmp)                        # копія, а не saveAs(): так FreeCAD не лишає файлів FCBak
    os.replace(tmp, path)
    return doc


def paint(path):
    """Кольори задаються лише у вікні FreeCAD: воно відкриється на кілька секунд і закриється саме."""
    return subprocess.Popen([GUI, os.path.join(HERE, "paint_axle_enclosure.py")], env={**os.environ, "AXLE_BOX": path},
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def problems(doc):
    out = [f"{o.Label}: {', '.join(o.State)}" for o in doc.Objects if any(s in ("Invalid", "Error") for s in o.State)]
    return out + [f"{o.Label}: ескіз не визначено повністю" for o in doc.Objects
                  if o.isDerivedFrom("Sketcher::SketchObject") and (o.solve() != 0 or not o.FullyConstrained)]


# --- перевірки -------------------------------------------------------------------------------------------------------

def shape_of(doc, name):
    return Part.getShape(doc.getObject(name))


def for_print(name, s):
    """Кришку кладуть верхом на стіл, шаблон повертають на нуль."""
    s = s.copy()
    if name == "Lid":
        s.rotate(V(0, 0, 0), V(1, 0, 0), 180)
    bb = s.BoundBox
    s.translate(V(-bb.XMin, -bb.YMin, 0) if name == "Scraper" else V(0, 0, -bb.ZMin))
    return s


def keepouts(p):
    """Виводи й пайка знизу плати: у STEP їх немає."""
    def k(x0, y0, x1, y1, z0, z1):
        return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, p.pcb_h - y1, z0))
    z = p.z_pcb
    return {
        "плата": k(0, 0, p.pcb_w, p.pcb_h, z, p.z_top),
        "виводи й пайка знизу": k(1.6, 1.6, p.pcb_w - 1.6, p.pcb_h - 1.3, z - 2.5, z),
        "виводи LM2596": Part.makeCompound([k(x, y, x + 3.4, y + 3.4, z - 3, z) for x in (0.9, 45.7) for y in (10.85, 30.25)]),
        "виводи ESP32": k(2.05, 34.4, 21.8, 51.55, z - 3, z)}


def overlap(a, b):
    return a.common(b).Volume


def mesh(shape):
    return MeshPart.meshFromShape(Shape=shape, LinearDeflection=0.04, AngularDeflection=0.2, Relative=False)


def main():
    bad = []

    painter = None

    def check(name, ok, info):
        print(f"  [{'OK' if ok else 'ПОМИЛКА'}] {name}: {info}")
        if not ok:
            bad.append(name)

    if "--rebuild" in sys.argv or not os.path.exists(FCSTD):
        doc = build(FCSTD); print("Побудовано", os.path.relpath(FCSTD))
        painter = paint(FCSTD)               # працює паралельно з перевірками
    else:
        doc = App.openDocument(FCSTD); doc.recompute(); print("Відкрито", os.path.relpath(FCSTD))
    p = read_params(doc)
    pr = problems(doc)
    check("дерево без помилок, ескізи визначено повністю", not pr, "; ".join(pr) or f"{len(doc.Objects)} об'єктів")
    if pr:
        sys.exit(1)

    base, lid, sil = shape_of(doc, "Base"), shape_of(doc, "Lid"), shape_of(doc, "SilRing")
    print("Деталі")
    for sub in ("stl", "step"):
        os.makedirs(os.path.join(OUT, sub), exist_ok=True)
    for name, fn in FILES.items():
        s = for_print(name, shape_of(doc, name)); m, bb = mesh(s), s.BoundBox
        m.write(os.path.join(OUT, "stl", fn + ".stl")); s.exportStep(os.path.join(OUT, "step", fn + ".step"))
        ok = s.isValid() and len(s.Solids) == 1 and m.isSolid() and not m.hasNonManifolds() and not m.hasSelfIntersections() and abs(bb.ZMin) < 1e-6
        check(fn, ok, f"{bb.XLength:.1f} x {bb.YLength:.1f} x {bb.ZLength:.1f} мм, {s.Volume / 1000:.1f} см³, замкнена сітка: {m.isSolid()}")

    print("Плата в корпусі")
    seen = {"3D-модель плати": "Board", "LM2596": "EnvLM2596", "ESP32-C3": "EnvESP32", "модуль CAN": "EnvCAN"}
    seen = {q: shape_of(doc, n) for q, n in seen.items()}
    for pn, part in (("дно", base), ("кришка", lid)):
        for kn, s in {**seen, **keepouts(p)}.items():
            v = overlap(part, s)
            check(f"{pn} / {kn}", v < 0.01, f"перетин {v:.3f} мм³, найменший зазор {part.distToShape(s)[0]:.2f} мм")
    allb = Part.makeCompound(list(seen.values()))
    for deg in (3, 6, 9, 12):                    # лівий край заводять під гачок, правий опускають
        s = allb.copy(); s.rotate(V(0.05, 0, p.z_top), V(0, 1, 0), -deg)
        v = overlap(base, s)
        check(f"вкладання плати під кутом {deg}°", v < 0.05, f"перетин {v:.3f} мм³")

    print("Шов кришки")
    v = overlap(base, lid)
    check("кришка / дно", v < 0.01, f"перетин {v:.3f} мм³")
    face = Part.makeFace(doc.Groove.Shape.Wires, "Part::FaceMakerBullseye")
    length, gr = face.Area / p.groove_w, face.extrude(V(0, 0, -p.groove_d))
    disp, free, q = overlap(lid, sil), gr.cut(sil).cut(lid).Volume, p.squeeze / p.sil_h
    check("стиск силікону", 0.2 <= q <= 0.3, f"{q:.0%} ({p.squeeze:.2f} з {p.sil_h:.1f} мм), з допуском ±0,15 мм: {(p.squeeze - .15) / p.sil_h:.0%}–{(p.squeeze + .15) / p.sil_h:.0%}")
    check("куди подітися витисненому силікону", 0 < disp < 0.6 * free, f"витиснено {disp / 1000:.2f} см³, вільно {free / 1000:.2f} см³")
    v = overlap(base, sil)
    check("контур силікону суцільний і лежить у канавці", len(sil.Solids) == 1 and sil.isValid() and v < 0.01, f"довжина {length:.0f} мм, об'єм {sil.Volume / 1000:.1f} см³")
    pts = [(x, y) for x in (-p.ox + p.screw_in, p.pcb_w + p.ox - p.screw_in) for y in (-p.oy + p.screw_in, p.pcb_h + p.oy - p.screw_in)]
    v = min(gr.distToShape(Part.makeCylinder(p.screw_d / 2, p.z_end, V(x, y, 0)))[0] for x, y in pts)
    check("стінка між канавкою і гвинтом", v >= 1.7, f"{v:.2f} мм")
    v = p.z_rim - p.groove_d - p.z_cable - (max(p.cable_bus, p.cable_sensor) + p.hole_extra) / 2
    check("стінка між канавкою і кабельним отвором", v >= 1.6, f"{v:.2f} мм")

    print("Кабельні вводи")
    glue, sg, cab = (shape_of(doc, n) for n in ("Glue", "SilGlands", "Cables"))
    check("термоклей і силікон у кожному вводі", len(glue.Solids) == len(sg.Solids) == 4, f"{len(glue.Solids)} і {len(sg.Solids)} пробки")
    v = overlap(base, glue) + overlap(base, sg) + overlap(base, cab) + overlap(lid, sg)
    check("кабелі проходять вільно", v < 0.05, f"перетин {v:.3f} мм³")

    print("Витрата й сили")
    print(f"  силікон: шов {sil.Volume / 1000:.1f} + вводи {sg.Volume / 1000:.1f} см³; термоклей {glue.Volume / 1000:.1f} см³")
    sig = 1.0 * (1 + (p.tongue_w / (2 * p.sil_h)) ** 2) * q       # МПа; модуль силікону Shore A 20-25 взято 1 МПа
    force = sig * p.tongue_w * length
    print(f"  тиск гребеня {sig:.2f} МПа, сила на всю кришку {force:.0f} Н, на гвинт {force / 4:.0f} Н")
    area = Part.Face(doc.LidCavity.Shape.Wires[0]).Area
    for t in (-25, 60):
        kpa = 101.3 * ((t + 273) / 293 - 1)
        print(f"  закрито при 20 °C, корпус при {t} °C: {kpa:+.0f} кПа, на кришку {kpa * area / 1000:+.0f} Н")
    if painter:
        try:
            log = [x for x in painter.communicate(timeout=60)[0].splitlines() if x.startswith("paint:")]
        except subprocess.TimeoutExpired:
            painter.kill(); log = ["FreeCAD не відповів за хвилину"]
        check("кольори у FCStd", not log, "; ".join(log) or "задано")
    if bad:
        print("НЕ ПРОЙДЕНО:", *bad, sep="\n  "); sys.exit(1)
    print("Усе гаразд. Файли в", os.path.relpath(OUT))


if __name__ == "__main__":
    main()
