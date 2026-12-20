#!/usr/bin/env python3
"""Генератор двох круглих плат пристрою в прикурювачі TechBIT v2 (KiCad 10), ревізія A.

Запускати інтерпретатором Python із KiCad (потрібен модуль pcbnew), з кореня репозиторію:

  PY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9
  $PY scripts/gen_cab_round_v2_pcb.py radio solve    # шукає місця деталям, пише scripts/cab_round_place.json
  $PY scripts/gen_cab_round_v2_pcb.py radio resolve R1 C2   # те саме лише для названих і нових деталей, решта на місці
  $PY scripts/gen_cab_round_v2_pcb.py radio place    # розміщення з файла й ручні траси, перевірка накладень
  $PY scripts/gen_cab_round_v2_pcb.py radio route    # усе: розміщення, трасування, полігони
  (те саме з power)

Обидві плати - круг Ø 50 мм, 4 шари, деталі з обох боків. Порядок згори вниз:
  модуль Waveshare з екраном -> cab_radio_v2 -> проміжок 6,3 мм -> cab_power_v2 -> іоністори -> штекер
  radio: F.Cu, In1 = сигнали й живлення, In2 = суцільна земля під лініями антен, B.Cu = модем
  power: F.Cu = понижувачі, In1 = суцільна земля, In2 = живлення й сигнали, B.Cu = іоністори, базер, вхід

Координати в таблицях - міліметри від ЦЕНТРА плати, вигляд згори (з боку екрана), вісь Y униз.
Розкладач: scripts/cab_place.c, трасувальник: scripts/cab_router.c; скрипт сам збирає їх компілятором cc.
"""
import json
import math
import os
import subprocess
import sys
import tempfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_axle_node_v2_pcb as a  # noqa: E402

# gen_cab_screen_v2_pcb.py бере звідси розкладання, трасування й полігони та підставляє свої таблиці
BOARD = (sys.argv[1] if len(sys.argv) > 1 else "") if __name__ == "__main__" else "power"
if BOARD not in ("radio", "power"):
    raise SystemExit("вкажіть плату: radio або power")
RADIO = BOARD == "radio"
NAME = f"cab_{BOARD}_v2"
PRJ = os.path.normpath(os.path.join(HERE, "..", "kicad", NAME))
PLACE_FILE = os.path.join(HERE, "cab_round_place.json")
a.PRJ, a.NAME = PRJ, NAME
RAD = 25.0                                  # радіус плати
W = H = 2 * RAD
a.W, a.H = W, H
OX, OY = a.OX, a.OY
mm, to_mm, P = a.mm, a.to_mm, a.P
F, B = "F", "B"
CLR = 0.15                                  # зазор за правилами плати
EDGE = 0.5                                  # мідь до краю
PLACE = {}                                  # ref -> (x, y, кут, бік); x, y від лівого верхнього кута описаного квадрата
SIG = pcbnew.In1_Cu if RADIO else pcbnew.In2_Cu
GNDL = pcbnew.In2_Cu if RADIO else pcbnew.In1_Cu
SIDES = (F, B)                              # боки, дозволені дрібним деталям без окремої вказівки
MODEM_LAYER = pcbnew.B_Cu
FENCE = RADIO                               # земляні переходи вздовж ліній антен
SOLVER_AREA = f"circle {RAD - 0.5}"
STITCH = 2.5                                # крок земляних переходів, мм
TIDY = False                                # рівні доріжки й силові полігони з кутами 45 градусів
ROUTER_AREA = [f"circle {RAD} {RAD} {RAD}"]


def outline(board):
    """Контур плати на Edge.Cuts."""
    s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_CIRCLE)
    s.SetCenter(P(RAD, RAD)); s.SetEnd(P(2 * RAD, RAD)); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1))
    board.Add(s)


def edge_gap(x, y):
    """Відстань від точки до краю плати, мм; від'ємна - поза платою."""
    return RAD - math.hypot(x - RAD, y - RAD)

a.NETCLASSES = {
    "Power": dict(track=0.5, nets=(
        ["3V3", "V_SYS", "MODEM_3V8", "/modem/VBAT", "/supply/L1_3V3", "/supply/L2_3V3", "/supply/L1_3V8", "/supply/L2_3V8"]
        if RADIO else
        ["V_SYS", "5V_BUCK", "5V_USB", "VIN_PROT", "/power/VIN_F", "/power/VIN_U", "/power/VPLUG", "/power/VPLUG_RAW",
         "/power/SW_SYS", "/power/SW_USB", "/storage/VCAP", "/storage/VCAP_MID", "/storage/CAP_CHG", "/usb_phone/VBUS_PH"])),
}

# ------------------------------------------------------------------ блоки
# Блок - група деталей із сталим взаємним розташуванням. Координати від центра мікросхеми, кут блока 0.


def buck(u, boot, d, l, rt, rc, cc, cp, rlo, rhi, cin, fb, cout):
    """TPS54360B: ліворуч 1 BOOT, 2 VIN, 3 EN, 4 RT; праворуч 8 SW, 7 GND, 6 COMP, 5 FB."""
    return [(u, 0, 0, 0), (boot, 0, -3.65, 0), (l, 5.2, -8.15, 0), (d, 7.55, -2.6, 0),
            (rc, 5.45, 0.05, 0), (cc, 8.6, 0.05, 0), (rlo, 5.45, 1.75, 0), (cp, 8.6, 1.75, 0), (rhi, 5.45, 3.45, 180),
            (rt, -1.3, 3.65, 0), (cin[0], -6.25, -1.75, 180), (cin[1], -6.25, 1.65, 180), (fb, -6.25, -4.4, 0),
            (cout[0], 12.2, -10.45, 0), (cout[1], 12.2, -8.0, 0), (cout[2], 12.2, -5.6, 0)]


def buckboost(u, l, ca, rt, rb, ci, co):
    """TPS63020: ліворуч згори вниз 1 VINA, 2 GND, 3 FB, 4-5 VOUT, 6-7 L2; праворуч знизу вгору 8-9 L1, 10-11 VIN."""
    return [(u, 0, 0, 0), (l, 0, 5.25, 180), (ca, -1.2, -3.5, 0), (rt, -4.45, -2.85, 0), (rb, -4.45, -1.2, 180),
            (co[0], -5.35, 0.95, 180), (co[1], -5.35, 3.4, 180), (co[2], -5.35, 5.85, 180),
            (ci[0], 4.15, -0.25, 0), (ci[1], 4.75, 1.85, 0)]


if RADIO:
    MODC = (0.0, -11.75)                    # центр кола модуля: антена виступає за край плати на 5 мм
    MODEM = (0.0, 8.0)
    BLOCKS = {
        "BB3": buckboost("U2", "L2", "C22", "R20", "R21", ("C20", "C21"), ("C23", "C24", "C25")),
        "BB8": buckboost("U3", "L4", "C32", "R30", "R31", ("C30", "C31"), ("C33", "C34", "C35")),
    }
    BLOCK_SIDES = {"BB3": (F,), "BB8": (F,)}
    # модем - знизу; верх його креслення (LTE, VBAT) дивиться ліворуч, UART - угору, SIM і антена GNSS - праворуч:
    # точка (x, y) креслення потрапляє в (y, x) від центра модема
    MODEM_NEAR = [("C80", 0, -14.4, 90), ("R80", 0, -16.4, 90), ("C81", 1.6, -15.4, 0), ("C82", 1.6, -17.3, 0),
                  ("J14", 0, -20.4, 90), ("C75", 3.5, -14.8, 90), ("C74", 4.7, -14.8, 90), ("C73", 6.15, -15.1, 90),
                  ("C72", 7.75, -15.1, 90), ("C83", -10.0, 14.4, 270)]
    FIXED = {"U7": (*MODC, 0, F), "J21": (7.0, -19.3, 90, B), "H3": (-21.3, -7.0, 0, F), "H4": (21.3, -7.0, 0, F),
             "J13": (0.0, -11.3, 90, F), "SW1": (0.0, 20.6, 0, F), "J15": (18.8, -1.2, 0, B)}
    ONLY_B = {"L5", "C84"}
    ONLY_F = {"C70", "C71", "FB8", "D15"}   # танталові - згори просто над виводами VBAT, щоб не перетинати лінію антени
    TALL = {"L2", "L4", "C70", "C71"}
    # (маска, x1, y1, x2, y2): 4 - під роз'ємом USB-C і роз'ємом акумулятора модуля високим деталям згори не місце
    KEEP = [(4, -5.0, 1.5, 5.0, 9.8), (4, -11.9, -5.6, -3.0, -0.4)]
    SPRINGS = """C67.1 U7.24 3; C68.1 U7.24 3; C56.1 J21.1 3; C57.1 U3.10 2; C76.1 U15.1 3; C77.1 U15.14 3; C86.1 U14.15 2;
        C78.1 J13.1 2; C70.1 U14.56 3; C71.1 U14.56 3; FB8.2 U14.55 2; D15.1 U14.55 2; L5.1 C83.2 8; C84.1 C83.2 8;
        C85.1 L5.2 5; R83.1 C85.1 3; C65.1 SW1.1 1; C66.1 U7.40 2; FB8.1 C33.1 2; J21.1 U3.10 2; J21.1 U2.10 1;
        R44.1 U3.12 1; U7.24 C23.1 1; R50.1 C33.1 1; U17.1 J13.1 1"""
    NETW = {"GND": 0, "3V3": 0.1, "V_SYS": 0.2, "/modem/VBAT": 0.2, "MODEM_3V8": 0.3}
    BARE = {"U2", "U3"}
else:
    BLOCKS = {
        "BK1": buck("U1", "C46", "D3", "L1", "R40", "R43", "C47", "C48", "R42", "R41", ("C1", "C2"), "FB1", ("C4", "C5", "C49")),
        "BK2": buck("U9", "C50", "D10", "L3", "R46", "R49", "C51", "C52", "R48", "R47", ("C43", "C44"), "FB7", ("C53", "C54", "C45")),
        "TPC": [("U4", 0, 0, 180), ("C28", -3.6, 4.2, 0), ("C27", 1.9, -4.25, 0), ("C29", 2.0, 4.2, 0), ("R32", 4.2, -1.5, 90)],
    }
    BLOCK_SIDES = {"BK1": (F,), "BK2": (F,), "TPC": (F,)}
    MODEM_NEAR = []
    FIXED = {"J20": (7.0, -19.3, 270, F), "H1": (-21.3, -7.0, 0, F), "H2": (21.3, -7.0, 0, F), "J11": (-21.0, 1.1, 270, F)}
    ONLY_B = {"C58", "C59", "BZ1", "C40", "D2", "F1", "J1", "R53"}
    ONLY_F = set()
    TALL = set()
    KEEP = []
    SPRINGS = """C40.1 D1.1 1; C41.1 D1.1 1; C26.1 U4.2 3; D5.1 J11.A4 2; C55.1 J20.1 2; TH1.2 U1.9 1; TH1.2 U9.9 1; C61.1 J20.7 1;
        C60.1 J20.8 1; D1.1 FB1.1 1.5; D1.1 FB7.1 1.5; C4.1 D4.2 1.5; C53.1 U4.3 3; D4.1 J20.1 1.5; D12.1 J20.1 1.5"""
    NETW = {"GND": 0, "VIN_PROT": 0.2, "5V_BUCK": 0.4, "5V_USB": 0.4, "V_SYS": 0.4, "/usb_phone/VBUS_PH": 1.5,
            "/storage/VCAP": 0.6, "/power/VPLUG": 1.5, "/power/VPLUG_RAW": 1.5}
    BARE = {"U1", "U9", "U4"}               # знизу під ними відкрита мідь: чужі площадки туди не можна, ізольований корпус можна


def put(ref, x, y, rot=0, side=F):
    if ref in PLACE:
        raise SystemExit(f"{ref} placed twice")
    PLACE[ref] = (round(x + RAD, 3), round(y + RAD, 3), rot % 360, side)


def turned(dx, dy, rot):
    """Поворот на rot градусів проти годинникової стрілки, вісь Y униз."""
    c, s = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[rot % 360]
    return c * dx + s * dy, -s * dx + c * dy


# ------------------------------------------------------------------ геометрія корпусів
SCRATCH = pcbnew.BOARD()                    # перевертати можна лише деталь, що належить платі


def load_fp(lib, name):
    fp = pcbnew.FootprintLoad(a.lib_path(lib), name)
    if fp is None:
        raise SystemExit(f"footprint not found: {lib}:{name}")
    SCRATCH.Add(fp)
    return fp


class Geom:
    """Габарит і площадки деталі на потрібному боці й під потрібним кутом, відносно її нуля."""

    def __init__(self, comps, pad_net):
        self.comps, self.pad_net, self.cache = comps, pad_net, {}

    def get(self, ref, side, rot):
        key = (ref, side, rot % 360)
        if key not in self.cache:
            lib, name = self.comps[ref]["fp"].split(":")
            fp = load_fp(lib, name)
            orient(fp, side, rot)
            rects = []
            for shape in courtyard_boxes(fp, side):
                rects.append(shape)
            pads = []
            for p in fp.Pads():
                q, sz = p.GetPosition(), p.GetBoundingBox()
                pads.append((p.GetNumber(), self.pad_net.get((ref, p.GetNumber())), to_mm(q.x), to_mm(q.y),
                             p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH),
                             to_mm(sz.GetWidth()), to_mm(sz.GetHeight()), p.IsOnLayer(pcbnew.B_Cu)))
            self.cache[key] = (rects, pads)
        return self.cache[key]


def orient(fp, side, rot):
    if side == B:
        fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    fp.SetOrientationDegrees(rot)


def courtyard_boxes(fp, side):
    """Прямокутники зайнятого місця. У U7 їх два: окремо на кожен роз'єм."""
    c = fp.GetCourtyard(pcbnew.B_CrtYd if side == B else pcbnew.F_CrtYd)
    out = []
    for i in range(c.OutlineCount()):
        bb = c.Outline(i).BBox()
        out.append((to_mm(bb.GetLeft()), to_mm(bb.GetTop()), to_mm(bb.GetRight()), to_mm(bb.GetBottom())))
    return out


def part_rects(geom, ref, side, rot, dx=0.0, dy=0.0):
    """Прямокутники з масками для розкладача: корпус на своєму боці, наскрізні виводи - на чужому."""
    rects, pads = geom.get(ref, side, rot)
    own, other = (1, 2) if side == F else (2, 1)
    m = own | ((4 if side == F else 8) if ref in TALL else 0)
    if side == B and ref not in ("C58", "C59"):
        m |= 16
    out = [(m, x1 + dx, y1 + dy, x2 + dx, y2 + dy) for x1, y1, x2, y2 in rects]
    g = 0.2
    for num, net, x, y, th, w, h, onb in pads:
        if ref in BARE:
            if onb and w > 1:
                out.append((16, x - w / 2 - g + dx, y - h / 2 - g + dy, x + w / 2 + g + dx, y + h / 2 + g + dy))
        elif th:
            out.append((other, x - w / 2 - g + dx, y - h / 2 - g + dy, x + w / 2 + g + dx, y + h / 2 + g + dy))
    return out


def fixed_table(geom):
    """Деталі зі сталим місцем: таблиця FIXED, модем і його радіочастина."""
    t = {r: v for r, v in FIXED.items()}
    if RADIO:
        mx, my = MODEM
        t["U14"] = (mx, my, modem_rot(0), B)
        for ref, dx, dy, rot in MODEM_NEAR:
            t[ref] = (mx + dy, my + dx, modem_rot(rot), B)
    return t


def modem_rot(rot):
    """Кут на нижньому боці для деталі, яку на кресленні (вигляд згори, верхній бік) повернуто на rot."""
    fp = load_fp("Resistor_SMD", "R_0402_1005Metric")
    fp.SetOrientationDegrees(rot)
    fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    return round(fp.GetOrientationDegrees() + 90) % 360


# ------------------------------------------------------------------ розкладання
def solve(geom, seeds=8, moves=3e7, keep=None):
    """keep: ref -> (x, y, кут, бік) для деталей, які лишаються на своїх місцях (часткове розкладання)."""
    comps = geom.comps
    nets = {}

    def nid(n):
        return -1 if not n else nets.setdefault(n, len(nets))

    items, where = [], {}                   # where: ref -> (номер елемента, зсув номера площадки)

    def add(name, fixed, variants, refs):
        """variants: список (rects, pads, опис); refs: порядок деталей у списку площадок."""
        n = 0
        for ref in refs:
            where[ref] = (len(items), n)
            n += len(geom.get(ref, F, 0)[1])
        items.append((name, fixed, variants))

    def single(ref, opts):
        vs = []
        for side, rot in opts:
            pads = [(nid(p[1]), p[2], p[3]) for p in geom.get(ref, side, rot)[1]]
            vs.append((part_rects(geom, ref, side, rot), pads, {ref: (0, 0, rot, side)}))
        return vs

    table = fixed_table(geom)
    table.update({ref: tuple(v) for ref, v in (keep or {}).items()})    # збережене місце важить більше за таблицю FIXED
    for ref, (x, y, rot, side) in table.items():
        add(ref, (x, y), single(ref, [(side, rot)]), [ref])
    if KEEP:
        add("keep", (0, 0), [(KEEP, [], {})], [])
    inblock = set()
    for name, parts in BLOCKS.items():
        held = [p[0] for p in parts if p[0] in table]
        if len(held) == len(parts):                             # блок цілком лишається на місці
            continue
        if held:
            raise SystemExit(f"блок {name}: назвіть і решту його деталей, зараз закріплено лише {' '.join(held)}")
        vs = []
        for rot in (0, 90, 180, 270):
            rects, pads, place = [], [], {}
            for ref, dx, dy, r in parts:
                x, y = turned(dx, dy, rot)
                rr = (r + rot) % 360
                rects += part_rects(geom, ref, F, rr, x, y)
                pads += [(nid(p[1]), p[2] + x, p[3] + y) for p in geom.get(ref, F, rr)[1]]
                place[ref] = (x, y, rr, F)
            vs.append((rects, pads, place))
        inblock |= {p[0] for p in parts}
        add(name, None, vs, [p[0] for p in parts])
    for ref in sorted(comps):
        if ref in table or ref in inblock:
            continue
        sides = (B,) if ref in ONLY_B else (F,) if ref in ONLY_F else SIDES
        add(ref, None, single(ref, [(s, r) for s in sides for r in (0, 90, 180, 270)]), [ref])

    lines = [SOLVER_AREA]
    cnt = {}
    for (ref, pin), n in geom.pad_net.items():
        cnt[n] = cnt.get(n, 0) + 1
    for n, i in nets.items():
        w = NETW.get(n, 0.0 if cnt.get(n, 0) < 2 else 1.0)
        lines.append(f"net {i} {w}")
    for i, (name, fixed, vs) in enumerate(items):
        x, y = fixed if fixed else (999, 999)
        lines.append(f"item {i} {int(bool(fixed))} {len(vs)} {x} {y} 0")
        for rects, pads, _ in vs:
            lines.append(f"var {len(rects)} {len(pads)}")
            lines += [f"rect {m} {x1:.3f} {y1:.3f} {x2:.3f} {y2:.3f}" for m, x1, y1, x2, y2 in rects]
            lines += [f"pad {n} {px:.3f} {py:.3f}" for n, px, py in pads]

    def pad_index(s):
        ref, pin = s.split(".")
        i, off = where[ref]
        k = next(k for k, p in enumerate(geom.get(ref, F, 0)[1]) if p[0] == pin)
        return f"{i} {off + k}"

    for sp in SPRINGS.split(";"):
        p, q, w = sp.split()
        lines.append(f"spring {pad_index(p)} {pad_index(q)} {w}")
    tmp = tempfile.mkdtemp(prefix="cab_place_")
    exe = os.path.join(tmp, "cab_place")
    subprocess.run(["cc", "-O3", "-ffast-math", "-o", exe, os.path.join(HERE, "cab_place.c"), "-lm"], check=True)
    procs = []
    for s in range(seeds):
        path = os.path.join(tmp, f"in{s}.txt")
        with open(path, "w") as f:
            f.write("\n".join(lines) + f"\nseed {s + 1} moves {moves:.0f}\n")
        procs.append(subprocess.Popen([exe, path], stdout=subprocess.PIPE, text=True))
    best = None
    for s, pr in enumerate(procs):
        out = pr.communicate()[0].split("\n")
        over, wire = map(float, out[0].split()[1:])
        print(f"seed {s + 1}: overlap {over:.2f}, wire {wire:.0f}")
        if best is None or over * 60 + wire < best[0]:
            best = (over * 60 + wire, out)
    res = {}
    for line in best[1][1:]:
        if not line:
            continue
        _, i, v, x, y = line.split()
        for ref, (dx, dy, rot, side) in items[int(i)][2][int(v)][2].items():
            res[ref] = [round(float(x) + dx, 3), round(float(y) + dy, 3), rot, side]
    return res


def load_table():
    PLACE.clear()
    data = json.load(open(PLACE_FILE, encoding="utf-8"))[BOARD]
    for ref, (x, y, rot, side) in data.items():
        put(ref, x, y, rot, side)


def save_table(res):
    data = json.load(open(PLACE_FILE, encoding="utf-8")) if os.path.exists(PLACE_FILE) else {}
    data[BOARD] = dict(sorted(res.items()))
    with open(PLACE_FILE, "w", encoding="utf-8") as f:
        rows = []
        for b, t in sorted(data.items()):
            rows.append(f'"{b}": {{\n' + ",\n".join(f'  "{r}": {json.dumps(v)}' for r, v in t.items()) + "\n}")
        f.write("{\n" + ",\n".join(rows) + "\n}\n")


J1X = json.load(open(PLACE_FILE, encoding="utf-8")).get("power", {}).get("J1", [0])[0] if os.path.exists(PLACE_FILE) else 0
fs, bs_ = pcbnew.F_SilkS, pcbnew.B_SilkS
if RADIO:
    TP_LABEL = {"TP5": "3V3", "TP6": "3V8", "TP8": "SYS", "TP9": "GND", "TP17": "VB", "TP18": "D+", "TP19": "D-",
                "TP20": "BT", "TP21": "LOG", "TP22": "1V8"}
    TP_OFF = {"TP17": (2.1, 0), "TP18": (2.1, 0), "TP19": (2.1, 0)}
    SOLID_PADS = {("U2", "15"), ("U3", "15"), ("J21", "4"), ("J21", "5"), ("J21", "6")}
    # рис. 4 документа SIMCom: під модемом дві ділянки без міді; тут у координатах плати, від лівого верхнього кута
    MODEM_KEEPOUT = [(RAD + MODEM[0] + y1, RAD + MODEM[1] + x1, RAD + MODEM[0] + y2, RAD + MODEM[1] + x2)
                     for x1, y1, x2, y2 in ((-10.9, -9.2, -8.85, -6.8), (1.45, 2.1, 3.55, 4.2))]
    SILK = [("TechBIT CAB", 11.5, 15.6, 0.9, fs, 0), ("RADIO v2 A", 11.5, 17.2, 0.9, fs, 0), ("OK", 5.0, 20.6, 0.9, fs, 0),
            ("H1", -16.6, -14.0, 0.9, fs, 0), ("H2", 16.6, -14.0, 0.9, fs, 0), ("ANT", 0, -23.4, 0.9, fs, 0),
            ("LTE", -20.6, 4.6, 0.9, bs_, 0), ("GNSS", 19.6, 2.4, 0.9, bs_, 0)]
else:
    TP_LABEL = {"TP1": "5V", "TP2": "5VU", "TP3": "SYS", "TP4": "CAP", "TP7": "GND"}
    TP_OFF = {"TP4": (0, -1.75)}
    SOLID_PADS = {("U1", "7"), ("U1", "9"), ("U9", "7"), ("U9", "9"), ("U4", "21"), ("J1", "2"), ("D2", "2"), ("D3", "2"),
                  ("D10", "2"), ("C40", "2"), ("J20", "4"), ("J20", "5"), ("J20", "6")} | \
                 {("J11", p) for p in ("A1", "A12", "B1", "B12")}
    MODEM_KEEPOUT = []
    SILK = [("TechBIT CAB POWER v2 A", 0, 23.0, 0.9, fs, 0), ("+IN", J1X, 22.5, 0.9, bs_, 0), ("GND", J1X - 4.8, 22.5, 0.9, bs_, 0)]


# ------------------------------------------------------------------- плата
def build(comps, pad_net):
    load_table()
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    board.SetLayerType(GNDL, pcbnew.LT_POWER)
    nets = {}

    def net(name):
        if name not in nets:
            ni = pcbnew.NETINFO_ITEM(board, name)
            board.Add(ni)
            nets[name] = ni
        return nets[name]

    outline(board)

    missing = [x for x in comps if x not in PLACE]
    extra = [x for x in PLACE if x not in comps]
    if missing or extra:
        raise SystemExit("no placement for: " + " ".join(sorted(missing)) +
                         " | not in schematic: " + " ".join(sorted(extra)))
    for ref, c in sorted(comps.items()):
        lib, name = c["fp"].split(":")
        fp = pcbnew.FootprintLoad(a.lib_path(lib), name)
        if fp is None:
            raise SystemExit(f"footprint not found: {c['fp']}")
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetPath(pcbnew.KIID_PATH(c["sheet"] + c["uuid"]))
        board.Add(fp)
        x, y, rot, side = PLACE[ref]
        fp.SetPosition(P(x, y))
        orient(fp, side, rot)
        for pad in fp.Pads():
            n = pad_net.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(net(n))
            if (ref, pad.GetNumber()) in SOLID_PADS:
                pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
        for fname, key in (("Datasheet", "datasheet"), ("Description", "description")):
            if fp.HasField(fname):
                fp.GetField(fname).SetText(c[key])
            else:
                fp.SetField(fname, c[key])
                fp.GetField(fname).SetVisible(False)
        for fname, fval in c["extra"].items():
            fp.SetField(fname, fval)
            fp.GetField(fname).SetVisible(False)
        if "DNP" in c["value"]:
            fp.SetDNP(True)
        fp.SetExcludedFromBOM(ref.startswith(("TP", "H")))      # як у символах схеми
        refo, val = fp.Reference(), fp.Value()
        val.SetVisible(False)
        if ref.startswith(("TP", "H")):
            refo.SetVisible(False)
        else:
            refo.SetLayer(pcbnew.B_Fab if side == B else pcbnew.F_Fab)
            small = fp.GetPadCount() <= 6
            refo.SetTextSize(pcbnew.VECTOR2I(mm(0.6 if small else 1.0), mm(0.6 if small else 1.0)))
            refo.SetTextThickness(mm(0.1 if small else 0.15))
            bb = fp.GetCourtyard(pcbnew.B_CrtYd if side == B else pcbnew.F_CrtYd).BBox()
            refo.SetPosition(bb.GetCenter() if bb.GetWidth() else fp.GetPosition())
            refo.SetTextAngleDegrees(0)
    return board, net


def verify_layout(board):
    """Накладення корпусів, наскрізних виводів і вихід за край - за фактичною платою."""
    err, rects = [], []
    comps, pad_net = {}, {}
    for fp in board.GetFootprints():
        comps[fp.GetReference()] = dict(fp=str(fp.GetFPID().GetUniStringLibId()))
    geom = Geom(comps, pad_net)
    for ref, (x, y, rot, side) in PLACE.items():
        for m, x1, y1, x2, y2 in part_rects(geom, ref, side, rot, x, y):
            rects.append((ref, m, x1, y1, x2, y2))
            if m & 3 and ref not in FIXED and not (RADIO and ref in ("U14",)):
                gap = min(edge_gap(px, py) for px in (x1, x2) for py in (y1, y2))
                if gap < 0.3:
                    err.append(f"{ref} too close to the edge ({gap:.2f} mm)")
    rects += [("keep", m, x1 + RAD, y1 + RAD, x2 + RAD, y2 + RAD) for m, x1, y1, x2, y2 in KEEP]
    for i, (r1, m1, ax, ay, bx, by) in enumerate(rects):
        for r2, m2, cx, cy, dx, dy in rects[i + 1:]:
            if r1 != r2 and m1 & m2:
                w, h = min(bx, dx) - max(ax, cx), min(by, dy) - max(ay, cy)
                if w > 0.02 and h > 0.02:
                    err.append(f"overlap: {r1} <-> {r2} ({w:.2f} x {h:.2f})")
    return sorted(set(err))


# ------------------------------------------------------------- ручні траси
class Ctx:
    def __init__(self, board, net):
        self.board, self.net = board, net

    def xy(self, ref, pin):
        return a.pad_xy(self.board, ref, pin)

    def track(self, name, pts, w, layer=pcbnew.F_Cu):
        a.add_track(self.board, self.net(name), layer, w, pts)

    def via(self, name, x, y, dia=0.5, drill=0.3):
        return a.add_via(self.board, self.net(name), x, y, dia_mm=dia, drill_mm=drill)




def local(c, u):
    """Переклад точок блока: із плати в систему блока (центр мікросхеми u, кут 0) і назад."""
    x0, y0, rot, _ = PLACE[u]

    def pin(ref, num):
        x, y = c.xy(ref, num)
        return turned(x - x0, y - y0, -rot)

    def track(name, pts, w):
        c.track(name, [tuple(round(p + q, 3) for p, q in zip((x0, y0), turned(x, y, rot))) for x, y in pts], w)
    return pin, track


def preroute_buck(c, u, sw, boot, fb, cb, d, l, rlo, rhi):
    """SW, BOOT і FB понижувача: коротко, лише F.Cu, без переходів."""
    pin, track = local(c, u)
    p8, p1, p5 = pin(u, 8), pin(u, 1), pin(u, 5)
    cb1, cb2, d1, l1 = pin(cb, 1), pin(cb, 2), pin(d, 1), pin(l, 1)
    track(sw, [p8, (p8[0], l1[1])], 1.2)
    track(sw, [(p8[0], d1[1]), d1], 1.2)
    track(sw, [cb2, (p8[0], cb2[1])], 0.5)
    track(boot, [p1, (p1[0], cb1[1]), cb1], 0.4)
    lo, hi = pin(rlo, 1), pin(rhi, 2)
    track(fb, [p5, (lo[0], p5[1]), lo, hi], 0.25)


def preroute_bb(c, u, l, n1, n2):
    """Дросель TPS63020: два широкі короткі відрізки під мікросхемою."""
    pin, track = local(c, u)
    for pins, pad, name in (((9, 8), 1, n1), ((6, 7), 2, n2)):
        pa, pb, pl = pin(u, pins[0]), pin(u, pins[1]), pin(l, pad)
        track(name, [pa, pb], 0.24)
        track(name, [pb, (pl[0], pb[1] + 0.75), pl], 0.45)


RF_W = 0.35                                 # 50 Ом над суцільною землею In2, типовий 4-шаровий стек
RF_NETS = ("/modem/RF_ANT", "Net-(C80-Pad2)", "Net-(J14-In)", "/modem/GNSS_ANT", "/modem/GNSS_RF")


def preroute_rf(c):
    """LTE: вивід 60 -> C80 -> R80 -> J14. GNSS: вивід 90 -> C83 -> J15. Усе на B.Cu."""
    b = pcbnew.B_Cu
    y = c.xy("C80", 1)[1]
    c.track("/modem/RF_ANT", [c.xy("U14", 60), c.xy("C80", 1)], RF_W, b)
    c.track("Net-(C80-Pad2)", [c.xy("C80", 2), c.xy("R80", 1)], RF_W, b)
    c.track("Net-(C80-Pad2)", [(c.xy("C81", 1)[0], y), c.xy("C81", 1)], RF_W, b)
    c.track("Net-(J14-In)", [c.xy("R80", 2), c.xy("J14", 1)], RF_W, b)
    c.track("Net-(J14-In)", [(c.xy("C82", 1)[0], y), c.xy("C82", 1)], RF_W, b)
    c.track("/modem/GNSS_ANT", [c.xy("U14", 90), c.xy("C83", 1)], RF_W, b)
    (x1, y1), (x2, y2) = c.xy("C83", 2), c.xy("J15", 1)
    k = abs(y2 - y1)
    c.track("/modem/GNSS_RF", [(x1, y1), (x2 - k, y1), (x2, y2)], RF_W, b)


def via_group(c, name, at, n, layers):
    """n переходів якнайближче до точки at, з'єднані з нею широкими доріжками на шарах layers."""
    cu, done = Copper(c.board), []
    spots = sorted((math.hypot(i, j), i, j) for i in range(-10, 11) for j in range(-10, 11))
    for d, i, j in spots:
        x, y = round(at[0] + i * 0.2, 3), round(at[1] + j * 0.2, 3)
        if len(done) < n and all(math.hypot(x - p, y - q) >= 0.75 for p, q in done) and cu.via_ok(x, y, name) and \
                all(cu.track_ok(at, (x, y), 0.6, name, l) for l in layers):
            c.via(name, x, y)
            done.append((x, y))
            for l in layers:
                c.track(name, [at, (x, y)], 0.6, l)
    if len(done) < n:
        raise SystemExit(f"{name}: only {len(done)} of {n} vias fit near {at}")
    return at


def preroute(c):
    if RADIO:
        preroute_bb(c, "U2", "L2", "/supply/L1_3V3", "/supply/L2_3V3")
        preroute_bb(c, "U3", "L4", "/supply/L1_3V8", "/supply/L2_3V8")
        preroute_rf(c)
        # V_SYS від роз'єму (до 2,2 А) - одразу широкою смугою на B.Cu, без переходів
        v, b = "V_SYS", pcbnew.B_Cu
        p1, p3, tp = c.xy("J21", 1), c.xy("J21", 3), c.xy("TP8", 1)
        c.track(v, [p1, p3], 1.2, b)
        c.track(v, [p3, (p3[0], p3[1] + 2.0), tp], 1.6, b)
        g1 = via_group(c, v, (26.0, 12.0), 4, (b, SIG))
        g2 = via_group(c, v, (15.0, 27.5), 4, (pcbnew.F_Cu, SIG))
        c.track(v, [tp, g1], 1.6, b)
        c.track(v, [g1, g2], 1.6, SIG)
        c.track(v, [g2, c.xy("C31", 1)], 0.8)
    else:
        preroute_buck(c, "U1", "/power/SW_SYS", "Net-(U1-BOOT)", "/power/FB_SYS", "C46", "D3", "L1", "R42", "R41")
        preroute_buck(c, "U9", "/power/SW_USB", "Net-(U9-BOOT)", "/power/FB_USB", "C50", "D10", "L3", "R48", "R47")


# ------------------------------------------------------------ трасувальник
LAYERS = (pcbnew.F_Cu, SIG, pcbnew.B_Cu)
# коло: (пів ширини біля площадок, пів ширини далі), мм
if RADIO:
    WIDE = {n: (0.15, 0.40) for n in ("V_SYS", "MODEM_3V8", "/modem/VBAT", "3V3")}
    WIDE.update({n: (0.15, 0.25) for n in ("Net-(Q5-D)", "/modem/GNSS_1V8", "/modem/VDD_1V8")})
    FIRST = ["/supply/FB_3V3", "/supply/FB_3V8", "/supply/VINA_3V3", "/supply/VINA_3V8"]
else:
    WIDE = {n: (0.15, 0.40) for n in ("VIN_PROT", "/power/VPLUG", "/power/VPLUG_RAW", "/power/VIN_F", "/power/VIN_U",
                                      "5V_USB", "/usb_phone/VBUS_PH", "5V_BUCK", "V_SYS", "/storage/VCAP",
                                      "/storage/VCAP_MID")}
    WIDE["/storage/CAP_CHG"] = (0.15, 0.25)
    FIRST = ["/power/COMP_SYS", "/power/COMP_USB", "/usb_phone/CC1", "/usb_phone/CC2", "/usb_phone/DCP"]


def polygon(item, layer):
    ps = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(ps, layer, 0, mm(0.005), pcbnew.ERROR_OUTSIDE)
    o = ps.Outline(0)
    return [(to_mm(o.CPoint(i).x) - OX, to_mm(o.CPoint(i).y) - OY) for i in range(o.PointCount())]


def export_router(board, path, iters):
    ids = {}

    def nid(name):
        return ids.setdefault(name, len(ids))

    lines = [f"board {W} {H} {CLR + 0.01} {EDGE}", *ROUTER_AREA, f"iters {iters}", f"tidy {int(TIDY)}"]
    cnt = {}

    def shape(net, mask, th, pts):
        lines.append(f"shape {net} {mask} {th} {len(pts)} " + " ".join(f"{x:.4f} {y:.4f}" for x, y in pts))

    for fp in board.GetFootprints():
        for p in fp.Pads():
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                r = to_mm(p.GetDrillSize().x) / 2 + 0.12
                x, y = to_mm(p.GetPosition().x) - OX, to_mm(p.GetPosition().y) - OY
                shape(-1, 7, 1, [(x + r * math.cos(k * math.pi / 12), y + r * math.sin(k * math.pi / 12))
                                 for k in range(24)])
                continue
            th = int(p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH)
            mask = sum(1 << i for i, l in enumerate(LAYERS) if p.IsOnLayer(l))
            if not mask:
                continue
            name = p.GetNetname()
            if name:
                cnt[name] = cnt.get(name, 0) + 1
            first = next(l for i, l in enumerate(LAYERS) if mask >> i & 1)
            shape(nid(name) if name else -1, mask, th, polygon(p, first))
        for z in fp.Zones():
            m = sum(1 << i for i, l in enumerate(LAYERS) if z.IsOnLayer(l))
            bb = z.GetBoundingBox()
            if m:
                lines.append(f"keep {m} {to_mm(bb.GetLeft()) - OX - .3:.3f} {to_mm(bb.GetTop()) - OY - .3:.3f} "
                             f"{to_mm(bb.GetRight()) - OX + .3:.3f} {to_mm(bb.GetBottom()) - OY + .3:.3f}")
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            shape(nid(t.GetNetname()), 7, 1, polygon(t, pcbnew.F_Cu))
        else:
            shape(nid(t.GetNetname()), 1 << LAYERS.index(t.GetLayer()), 0, polygon(t, t.GetLayer()))
    for x1, y1, x2, y2 in MODEM_KEEPOUT:
        lines.append(f"keep {1 << LAYERS.index(MODEM_LAYER)} {x1 - .2} {y1 - .2} {x2 + .2} {y2 + .2}")
    for name, n in sorted(cnt.items()):
        if n < 2 and name != "GND":
            continue
        a_, b_ = (0.10, 0.25) if name == "GND" else WIDE.get(name, (0.10, 0.10))
        order = 0 if name in FIRST else 1 if name == "GND" else 2 if name in WIDE else 3
        lines.append(f"net {nid(name)} {a_} {b_} {int(name == 'GND')} {order}")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    return {v: k for k, v in ids.items()}


def autoroute(board, iters=45):
    tmp = tempfile.mkdtemp(prefix="cab_router_")
    exe, inp, out = (os.path.join(tmp, n) for n in ("cab_router", "in.txt", "out.txt"))
    subprocess.run(["cc", "-O2", "-o", exe, os.path.join(HERE, "cab_router.c"), "-lm"], check=True)
    names = export_router(board, inp, iters)
    r = subprocess.run([exe, inp, out], stderr=subprocess.PIPE, text=True)
    print(r.stderr[-900:])
    bad = []
    for line in open(out):
        w = line.split()
        name = names[int(w[1])]
        if w[0] in ("fail", "conflict"):
            bad.append((w[0], name))
        elif w[0] == "via":
            a.add_via(board, board.FindNet(name), float(w[2]), float(w[3]), 0.5, 0.3, locked=False)
        else:
            x1, y1, x2, y2, wd = map(float, w[3:8])
            a.add_track(board, board.FindNet(name), LAYERS[int(w[2])], wd, [(x1, y1), (x2, y2)], locked=False)
    print("router problems:", bad or "none")
    return bad


# ------------------------------------------------------- доробка після трас
class Copper:
    """Швидка перевірка, чи можна поставити перехід або відрізок, не зачепивши чужого."""

    def __init__(self, board):
        self.board = board
        self.pads, self.tracks, self.keep, self.holes = [], [], [], []
        for fp in board.GetFootprints():
            for p in fp.Pads():
                self.pads.append((p, p.GetBoundingBox()))
                if p.GetDrillSize().x:
                    self.holes.append((p.GetPosition(), p.GetDrillSize().x / 2))
            for z in fp.Zones():
                self.keep.append((z.GetBoundingBox(), [l for l in LAYERS if z.IsOnLayer(l)], z.GetDoNotAllowVias(), z.GetDoNotAllowTracks()))
        for x1, y1, x2, y2 in MODEM_KEEPOUT:
            bb = pcbnew.BOX2I(P(x1, y1), pcbnew.VECTOR2I(mm(x2 - x1), mm(y2 - y1)))
            self.keep.append((bb, [MODEM_LAYER], True, True))
        for t in board.GetTracks():
            self.add(t)

    def add(self, t):
        self.tracks.append((t, t.GetBoundingBox()))
        if isinstance(t, pcbnew.PCB_VIA):
            self.holes.append((t.GetPosition(), t.GetDrillValue() / 2))

    def free(self, shape, box, net, layers, clr=CLR + 0.01, via=False):
        big = pcbnew.BOX2I(box.GetPosition(), box.GetSize())
        big.Inflate(mm(clr + 0.1))
        for k, on, no_vias, no_tracks in self.keep:
            if k.Intersects(big) and any(l in on for l in layers) and (no_vias if via else no_tracks):
                return False
        for p, bb in self.pads:
            if not bb.Intersects(big):
                continue
            own = p.GetNetname() == net
            if own and not via:
                continue
            for l in layers:
                if p.IsOnLayer(l) and p.GetEffectiveShape(l).Collide(shape, mm(0.08 if own else clr)):
                    return False
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH and p.GetEffectiveHoleShape().Collide(shape, mm(0.26)):
                return False
        for t, bb in self.tracks:
            if t.GetNetname() == net or not bb.Intersects(big):
                continue
            for l in layers:
                if t.IsOnLayer(l) and t.GetEffectiveShape(l).Collide(shape, mm(clr)):
                    return False
        return True

    def via_ok(self, x, y, net, r=0.25):
        pt = P(x, y)
        if edge_gap(x, y) < EDGE + r + 0.05:
            return False
        for h, hr in self.holes:
            if math.hypot(h.x - pt.x, h.y - pt.y) < hr + mm(0.15 + 0.27):
                return False
        s = pcbnew.SHAPE_CIRCLE(pt, mm(r))
        bb = pcbnew.BOX2I(P(x - r, y - r), pcbnew.VECTOR2I(mm(2 * r), mm(2 * r)))
        return self.free(s, bb, net, LAYERS, via=True)

    def track_ok(self, p, q, w, net, layer):
        s = pcbnew.SHAPE_SEGMENT(P(*p), P(*q), mm(w))
        x1, x2 = sorted((p[0], q[0]))
        y1, y2 = sorted((p[1], q[1]))
        bb = pcbnew.BOX2I(P(x1 - w / 2, y1 - w / 2), pcbnew.VECTOR2I(mm(x2 - x1 + w), mm(y2 - y1 + w)))
        return self.free(s, bb, net, [layer])


def twin_vias(board):
    """Силові переходи дублюємо: один отвір 0,3 мм надійно несе близько 1 А."""
    cu = Copper(board)
    heavy = {n for n, (_, k) in WIDE.items() if k >= 0.4}
    vias = [t for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() in heavy]
    weak = []
    need = {"5V_USB": 5, "/usb_phone/VBUS_PH": 5, "VIN_PROT": 5, "5V_BUCK": 4, "V_SYS": 4, "MODEM_3V8": 4, "/modem/VBAT": 4, "3V3": 2}
    for v in vias:
        net = v.GetNetname()
        x, y = to_mm(v.GetPosition().x) - OX, to_mm(v.GetPosition().y) - OY
        layers = {t.GetLayer() for t in board.GetTracks() if not isinstance(t, pcbnew.PCB_VIA) and
                  t.GetNetname() == net and v.GetPosition() in (t.GetStart(), t.GetEnd())}
        if v.IsLocked():                                        # групу переходів поставлено вручну
            continue
        got, want = 1, need.get(net, 3)
        for r in (0.65, 0.8, 1.0, 1.25, 1.5, 1.8):
            for k in sorted(range(24), key=lambda k: k % 3 > 0) if TIDY else range(24):
                if got >= want:
                    break
                q = (round(x + r * math.cos(k * math.pi / 12), 3), round(y + r * math.sin(k * math.pi / 12), 3))
                if cu.via_ok(q[0], q[1], net) and all(cu.track_ok((x, y), q, 0.4, net, l) for l in layers):
                    a.add_via(board, v.GetNet(), q[0], q[1], 0.5, 0.3, locked=False)
                    for l in layers:
                        a.add_track(board, v.GetNet(), l, 0.4, [(x, y), q], locked=False)
                    cu = Copper(board)
                    got += 1
        if got < want:
            weak.append(f"{net}@{x:.1f},{y:.1f}:{got}")
    print(f"power vias: {len(vias)}, with fewer holes than wanted:", " ".join(weak) or "none")


def stitch(board, step=3.0):
    cu = Copper(board)
    gnd = board.FindNet("GND")
    n = 0
    for j in range(int(H / step) + 1):
        for i in range(int(W / step) + 1):
            x, y = 1.0 + i * step, 1.0 + j * step
            if cu.via_ok(x, y, "GND") and all(math.hypot(h.x - P(x, y).x, h.y - P(x, y).y) > mm(1.3) for h, _ in cu.holes):
                a.add_via(board, gnd, x, y, 0.5, 0.3, locked=False)
                cu.add(board.GetTracks()[-1])
                n += 1
    print("stitching vias:", n)


def zone(board, netname, layer, outline, prio, name, solid=False):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(board.FindNet(netname))
    z.SetZoneName(name)
    z.SetAssignedPriority(prio)
    z.SetMinThickness(mm(0.2))
    z.SetLocalClearance(mm(0.2))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL if solid else pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(mm(0.25))
    z.SetThermalReliefSpokeWidth(mm(0.35))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    z.AddPolygon(outline)
    board.Add(z)


def facet(ps, p, q, e, square=False):
    """Смуга від p до q із полем e: краї рівні, кути зрізано під 45 градусів (square - лише трохи)."""
    k = e * (0.75 if square else math.tan(math.pi / 8))
    pts = [(v.x + i, v.y + j) for v in (p, q) for a_, b_ in ((e, k), (k, e)) for i in (a_, -a_) for j in (b_, -b_)]
    pts = sorted(set((int(x), int(y)) for x, y in pts))         # опукла оболонка двох восьмикутників

    def half(seq):
        h = []
        for c in seq:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (c[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (c[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(c)
        return h[:-1]

    one = pcbnew.SHAPE_POLY_SET()
    one.NewOutline()
    for x, y in half(pts) + half(pts[::-1]):
        one.Append(x, y)
    ps.BooleanAdd(one)


def power_pours(board, grow=0.8):
    """Навколо силових доріжок і площадок - полігон того самого кола: мідь займає все вільне місце поруч."""
    prio = 10
    for net in sorted(n for n, (_, k) in WIDE.items() if k >= 0.4):
        for layer in LAYERS:
            ps = pcbnew.SHAPE_POLY_SET()
            for t in board.GetTracks():
                if TIDY and t.GetNetname() == net and t.IsOnLayer(layer):
                    facet(ps, t.GetStart(), t.GetEnd(), t.GetWidth() / 2 + mm(grow))
                elif t.GetNetname() == net and t.IsOnLayer(layer):
                    t.TransformShapeToPolygon(ps, layer, mm(grow), mm(0.02), pcbnew.ERROR_INSIDE)
            for fp in board.GetFootprints():
                for p in fp.Pads():
                    if p.GetNetname() == net and p.IsOnLayer(layer) and p.GetSize().x > mm(0.9) and p.GetSize().y > mm(0.9):
                        if TIDY:
                            bb = p.GetBoundingBox()
                            e = mm(grow * 0.6)
                            h = min(bb.GetWidth(), bb.GetHeight()) / 2
                            facet(ps, pcbnew.VECTOR2I(int(bb.GetLeft() + h), int(bb.GetTop() + h)),
                                  pcbnew.VECTOR2I(int(bb.GetRight() - h), int(bb.GetBottom() - h)), h + e, square=True)
                            continue
                        p.TransformShapeToPolygon(ps, layer, mm(grow * 0.6), mm(0.02), pcbnew.ERROR_INSIDE)
            ps.Simplify()
            if TIDY:                                            # дрібні виїмки між сусідніми відрізками закриваємо
                ps.Inflate(mm(0.6), pcbnew.CORNER_STRATEGY_CHAMFER_ALL_CORNERS, mm(0.02))
                ps.Deflate(mm(0.6), pcbnew.CORNER_STRATEGY_CHAMFER_ALL_CORNERS, mm(0.02))
                ps.Simplify()
            ps.BooleanIntersection(disc(0.55))
            for i in range(ps.OutlineCount()):
                o = ps.Outline(i)
                pts = pcbnew.VECTOR_VECTOR2I()
                for k in range(o.PointCount()):
                    pts.append(o.CPoint(k))
                prio += 1
                zone(board, net, layer, pts, prio, f"{net.split('/')[-1]}_{board.GetLayerName(layer)}_{i}", solid=True)


def disc(e, n=180):
    """Коло плати, зменшене на e мм."""
    ps = pcbnew.SHAPE_POLY_SET()
    ps.NewOutline()
    for k in range(n):
        t = 2 * math.pi * k / n
        v = P(RAD + (RAD - e) * math.cos(t), RAD + (RAD - e) * math.sin(t))
        ps.Append(v.x, v.y)
    return ps


def ground(board):
    for layer, name in ((pcbnew.F_Cu, "F"), (pcbnew.In1_Cu, "In1"), (pcbnew.In2_Cu, "In2"), (pcbnew.B_Cu, "B")):
        pts = pcbnew.VECTOR_VECTOR2I()
        ps = disc(0.55)                     # тримати посилання: контур живе, доки живе набір
        o = ps.Outline(0)
        for k in range(o.PointCount()):
            pts.append(o.CPoint(k))
        zone(board, "GND", layer, pts, 0, f"GND_{name}")
    for i, (x1, y1, x2, y2) in enumerate(MODEM_KEEPOUT):
        z = pcbnew.ZONE(board)
        z.SetIsRuleArea(True)
        z.SetLayer(MODEM_LAYER)
        z.SetZoneName(f"A7670_forbidden_{i + 1}")
        for s in ("SetDoNotAllowZoneFills", "SetDoNotAllowCopperPour"):
            if hasattr(z, s):
                getattr(z, s)(True)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        pts = pcbnew.VECTOR_VECTOR2I()
        for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)):
            pts.append(P(x, y))
        z.AddPolygon(pts)
        board.Add(z)


def silk(board):
    def txt(s, x, y, size=0.8, layer=pcbnew.F_SilkS, angle=0):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s)
        t.SetPosition(P(x, y))
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
        t.SetTextThickness(mm(max(0.12, size * 0.15)))
        t.SetTextAngleDegrees(angle)
        t.SetMirrored(layer == pcbnew.B_SilkS)
        board.Add(t)

    f, bs = pcbnew.F_SilkS, pcbnew.B_SilkS
    for ref, s in TP_LABEL.items():
        x, y, _, side = PLACE[ref]
        dx, dy = TP_OFF.get(ref, (0, 1.75))
        txt(s, x + dx, y + dy, 0.8, f if side == F else bs)
    for s, x, y, size, layer, ang in SILK:
        txt(s, x + RAD, y + RAD, size, layer, ang)


def write_project():
    a.write_project()
    p = os.path.join(PRJ, NAME + ".kicad_pro")
    pro = json.load(open(p, encoding="utf-8"))
    for cl in pro["net_settings"]["classes"]:
        cl.update(clearance=CLR, via_diameter=0.5, via_drill=0.3)
    # Теплові отвори U1, U9 лежать під іоністорами C58, C59: корпус іоністора в ізоляції, отвори пласкі;
    # наскрізні штирі роз'ємів виходять під деталі лише там, де це дозволив розкладач
    sev = pro["board"]["design_settings"].setdefault("rule_severities", {})
    sev["pth_inside_courtyard"] = "ignore"
    # кожна земляна площадка має ще й власний перехід на In1, тому однієї теплової спиці досить
    pro["board"]["design_settings"]["rules"]["min_resolved_spokes"] = 1
    json.dump(pro, open(p, "w", encoding="utf-8"), indent=2)


def rf_fence(board, step=1.6, off=1.15):
    """Земляні переходи вздовж ліній антен."""
    cu, gnd, done = Copper(board), board.FindNet("GND"), []
    for t in [t for t in board.GetTracks() if t.GetNetname() in RF_NETS and not isinstance(t, pcbnew.PCB_VIA)]:
        x1, y1 = to_mm(t.GetStart().x) - OX, to_mm(t.GetStart().y) - OY
        x2, y2 = to_mm(t.GetEnd().x) - OX, to_mm(t.GetEnd().y) - OY
        d = math.hypot(x2 - x1, y2 - y1)
        if d < 0.8:
            continue
        ux, uy = (x2 - x1) / d, (y2 - y1) / d
        for k in range(int(d / step) + 1):
            for side in (1, -1):
                # точне місце може бути зайняте площадкою: шукаємо найближче вільне, не далі 2 мм від лінії
                spots = [(k * step + da, side * (off + do)) for do in (0, 0.15, 0.3, 0.45, 0.65, 0.85)
                         for da in (0, 0.3, -0.3, 0.6, -0.6)]
                for al, s in spots:
                    x, y = x1 + ux * al - s * uy, y1 + uy * al + s * ux
                    if any(math.hypot(x - p, y - q) < 0.9 for p, q in done):
                        break                    # біля цього місця перехід уже стоїть
                    if cu.via_ok(x, y, "GND"):
                        a.add_via(board, gnd, x, y, 0.5, 0.3, locked=False)
                        done.append((x, y))
                        break
    print("RF ground vias:", len(done))


def main(args):
    stage = args[0] if args else "place"
    comps, pad_net = a.load_netlist()
    if stage == "solve":
        save_table(solve(Geom(comps, pad_net), moves=float(args[1]) if len(args) > 1 else 3e7))
    if stage == "resolve":                                      # лише названі й нові деталі, решта стоїть де стояла
        was = json.load(open(PLACE_FILE, encoding="utf-8"))[BOARD]
        free = set(args[1:])
        unknown = sorted(free - set(comps))
        if unknown:
            raise SystemExit("немає у схемі: " + " ".join(unknown))
        keep = {ref: v for ref, v in was.items() if ref in comps and ref not in free}
        print("шукаємо місця для:", " ".join(sorted(set(comps) - set(keep) - set(fixed_table(None)))))
        save_table(solve(Geom(comps, pad_net), keep=keep))
    path = os.path.join(PRJ, NAME + ".kicad_pcb")
    board, net = build(comps, pad_net)
    err = verify_layout(board)
    print("\n".join(err) or "layout OK")
    preroute(Ctx(board, net))
    if stage != "route":
        write_project()
        pcbnew.SaveBoard(path, board)
        write_project()
        return
    if err:
        raise SystemExit("fix the placement first")
    bad = autoroute(board)
    twin_vias(board)
    if FENCE:
        rf_fence(board)
    stitch(board, STITCH)
    power_pours(board)
    ground(board)
    silk(board)
    write_project()
    pcbnew.SaveBoard(path, board)
    write_project()
    # заливаємо вже збережену плату: так заливка бачить правила з файла проєкту
    board = pcbnew.LoadBoard(path)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(path, board)
    write_project()
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main(sys.argv[2:])
