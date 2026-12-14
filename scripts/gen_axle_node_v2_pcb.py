#!/usr/bin/env python3
"""Генератор плати осьового вузла TechBIT v2 (KiCad 10).

Запускати інтерпретатором Python із KiCad (потрібен модуль pcbnew):

  PY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9
  $PY v2/scripts/gen_axle_node_v2_pcb.py place    # лише розміщення і пре-трасування
  $PY v2/scripts/gen_axle_node_v2_pcb.py route    # розміщення + Freerouting + полігони + перевірки

Кроки:
  1. нетлист зі схеми (kicad-cli);
  2. плата 74 x 74 мм, 4 шари, усі SMD на верхньому боці (F.Cu, Economic PCBA);
  3. суцільний полігон GND на In1.Cu, теплові переходи під QFN (U6/U8), зшивальні переходи;
  4. пре-трасування і блокування критичних кіл (/power/SW, /power/FB, /power/CB, /power/+5V3,
     +24V_BUS, диференційна пара CANH/CANL, SHIELD);
  5. експорт .dsn -> Freerouting -> імпорт .ses -> виправлення вузьких сегментів;
  6. полігони GND на F.Cu, In2.Cu, B.Cu, заливка, автоперевірка геометрії, збереження.

Координати в таблицях - міліметри від лівого верхнього кута плати.
"""
import json
import os
import subprocess
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PRJ = os.path.normpath(os.path.join(HERE, "..", "kicad", "axle_node_v2"))
NAME = "axle_node_v2"
KICAD = os.environ.get("KICAD_APP", "/Applications/KiCad/KiCad.app/Contents")
CLI = os.environ.get("KICAD_CLI", KICAD + "/MacOS/kicad-cli")
FPDIR = os.environ.get("KICAD_FOOTPRINT_DIR", KICAD + "/SharedSupport/footprints")
JAVA = os.environ.get("JAVA", "/opt/homebrew/opt/openjdk/bin/java")
def _find_freerouting():
    for up in ("..", "../..", "../../..", "../../../..", "../../../../.."):
        for sub in ("tools/freerouting/freerouting-2.6.0.jar",
                    ".claude/tools/freerouting/freerouting-2.6.0.jar"):
            p = os.path.normpath(os.path.join(HERE, up, sub))
            if os.path.exists(p):
                return p
    return os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", "tools",
                                         "freerouting", "freerouting-2.6.0.jar"))


FREEROUTING = os.environ.get("FREEROUTING_JAR") or _find_freerouting()

W = H = 74.0          # розмір плати, мм
OX, OY = 100.0, 60.0  # зсув плати на аркуші KiCad
EDGE_TO_PINS = 8.0    # від краю плати до ряду виводів клемника

mm = pcbnew.FromMM
to_mm = pcbnew.ToMM


def P(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


# ------------------------------------------------------------------ нетлист
def parse(s):
    stack = [[]]
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == "(":
            stack.append([])
            i += 1
        elif c == ")":
            done = stack.pop()
            stack[-1].append(done)
            i += 1
        elif c.isspace():
            i += 1
        elif c == '"':
            j = i + 1
            while s[j] != '"':
                j += 2 if s[j] == "\\" else 1
            stack[-1].append(s[i + 1:j])
            i = j + 1
        else:
            j = i
            while j < n and not s[j].isspace() and s[j] not in "()":
                j += 1
            stack[-1].append(s[i:j])
            i = j
    return stack[0][0]


def child(t, name):
    for e in t:
        if isinstance(e, list) and e and e[0] == name:
            return e
    return None


def load_netlist():
    path = os.path.join(PRJ, NAME + ".net")
    subprocess.run([CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", path,
                    os.path.join(PRJ, NAME + ".kicad_sch")], check=True, capture_output=True)
    tree = parse(open(path, encoding="utf-8").read())
    os.remove(path)
    comps = {}
    for c in child(tree, "components")[1:]:
        ref = child(c, "ref")[1]
        sp = child(c, "sheetpath")
        ds = child(c, "datasheet")
        de = child(c, "description")
        extra = {}
        for f in (child(c, "fields") or [])[1:]:
            fname = child(f, "name")[1]
            if fname in ("LCSC", "MPN") and len(f) > 2:
                extra[fname] = f[2]
        comps[ref] = dict(value=child(c, "value")[1], fp=child(c, "footprint")[1], extra=extra,
                          sheet=child(sp, "tstamps")[1], uuid=child(c, "tstamps")[1],
                          datasheet=ds[1] if ds else "", description=de[1] if de else "")
    pad_net = {}
    for n in child(tree, "nets")[1:]:
        name = child(n, "name")[1]
        for e in n:
            if isinstance(e, list) and e[0] == "node":
                pad_net[(child(e, "ref")[1], child(e, "pin")[1])] = name
    return comps, pad_net


# --------------------------------------------------------------- розміщення
T, B = "F", "B"
PLACE = {}


def put(ref, x, y, rot=0, side=T):
    PLACE[ref] = (x, y, rot, side)


def table():
    PLACE.clear()
    # ---- кріплення, модуль і сервіс (усе на F.Cu)
    put("H1", 4.0, 4.0)
    put("H2", 70.0, 4.0)
    put("H3", 4.0, 70.0)
    put("H4", 70.0, 70.0)
    put("U7", 42.5, 2.6, 0)                  # USB-C модуля дивиться у верхній край; під модулем порожньо
    put("J7", 61.6, 3.5, 0)                  # перемичка ізоляції 5V_MOD <-> 5V_ESP поруч із U7.16
    put("JP3", 64.8, 3.6, 90)                # запаювана перемичка паралельно J7 (для вузлів на машині)
    put("R38", 61.5, 11.8, 90)               # підтяжка GPIO2 поруч із U7.14/U7.11

    # ---- живлення: вхід і понижувач LMR16006X (верхній лівий кут, із зазором під написи BUS_IN)
    put("F1", 34.4, 14.0, 180)
    put("D1", 27.6, 14.0, 180)
    put("D2", 20.0, 14.1, 0)
    put("FB1", 13.8, 13.6, 0)
    put("C1", 13.2, 16.6, 0)
    put("C2", 13.2, 19.4, 0)
    put("R1", 17.0, 18.2, 90)
    put("TP14", 16.2, 21.8, 0)               # VIN_F поруч із входом

    # U1 (rot=180): зліва SHDN/VIN/SW, справа FB/GND/CB; R2/R3 подалі від L1 і SW
    put("U1", 21.3, 19.1, 180)
    put("C3", 21.3, 21.9, 180)
    put("D3", 21.3, 24.7, 180)
    put("R3", 25.0, 18.0, 270)
    put("R2", 27.4, 18.0, 90)
    put("L1", 29.2, 23.9, 0)
    put("C4", 34.6, 23.7, 270)
    put("C5", 37.3, 23.7, 270)
    put("D4", 35.4, 18.0, 180)

    # 5V_MOD і LDO 3,3 В (під U7)
    put("C6", 42.3, 24.1, 0)
    put("C7", 45.8, 24.1, 0)
    put("C8", 49.1, 24.1, 0)
    put("U2", 53.0, 24.9, 0)
    put("C9", 57.2, 24.3, 0)

    # тест-пади живлення та I2S/BOOT (рознесені від роз'ємів, із місцем під шовкографію >= 0,8 мм)
    put("TP5", 39.2, 14.0, 0)                # GND
    put("TP1", 56.6, 26.8, 0)                # 5V
    put("TP4", 52.8, 28.0, 0)                # 3V3
    put("TP13", 65.0, 9.0, 0)                # BOOT
    put("TP8", 69.5, 9.0, 0)                 # BCK
    put("TP9", 65.0, 13.0, 0)                # LRCK
    put("TP10", 69.5, 13.0, 0)               # DIN

    # демпфери I2S і підтяжки I2C
    put("R22", 42.3, 26.2, 0)
    put("R23", 45.6, 26.2, 0)
    put("R24", 48.9, 26.2, 0)
    put("R30", 56.4, 33.4, 0)
    put("R31", 56.4, 35.6, 0)

    # ---- аналоговий тракт (симетрично по центру x = 37,0, на F.Cu)
    put("D6", 14.8, 24.5, 0)                 # PESD15VL1BA біля KNOCK_L (подалі від TP14 і написів SIG/RET)
    put("D7", 59.6, 29.5, 180)               # PESD15VL1BA біля KNOCK_R

    put("U4", 37.0, 33.0, 0)
    put("C17", 35.3, 29.0, 0)
    put("C18", 38.7, 29.0, 0)
    for ref, x, y, rot in (
        ("R11", 20.9, 33.6, 0), ("C19", 25.0, 33.6, 0),
        ("C20", 30.0, 28.95, 0), ("R12", 30.0, 31.0, 0),
        ("D8",  29.5, 34.4, 0), ("R13", 29.4, 37.4, 0), ("R14", 25.8, 37.4, 0),
        ("R15", 33.4, 37.6, 270), ("C21", 31.2, 40.0, 270), ("C22", 29.0, 40.3, 270),
        ("TP6", 24.5, 29.6, 0),
    ):
        put(ref, x, y, rot)
    for ref, x, y, rot in (
        ("R17", 53.1, 33.6, 180), ("C24", 49.0, 33.6, 180),
        ("C25", 44.0, 28.95, 180), ("R18", 44.0, 31.0, 180),
        ("D9",  44.5, 34.4, 180), ("R19", 44.6, 37.4, 180), ("R20", 48.2, 37.4, 180),
        ("R21", 40.6, 37.6, 270),  ("C26", 42.8, 40.0, 270),  ("C27", 45.0, 40.3, 270),
        ("TP7", 49.5, 29.6, 0),
    ):
        put(ref, x, y, rot)

    # АЦП PCM1808 і фільтри AVDD / VREF
    put("U5", 37.0, 45.4, 90)
    put("C33", 31.6, 46.0, 0)
    put("C32", 31.6, 48.1, 0)
    put("C28", 32.0, 51.2, 0)
    put("C29", 35.4, 51.2, 90)
    put("C30", 37.4, 51.2, 90)
    put("C31", 40.6, 51.2, 0)
    put("R25", 43.0, 44.2, 0)

    put("FB2", 22.8, 41.0, 0)
    put("C13", 22.8, 43.2, 0)
    put("C14", 22.8, 45.4, 0)
    put("R9",  26.3, 41.0, 0)
    put("R10", 26.3, 42.8, 0)
    put("C15", 26.3, 45.0, 0)
    put("C16", 26.3, 47.2, 0)
    put("TP2", 22.8, 48.2, 0)                # AVDD
    put("TP3", 26.3, 49.8, 0)                # VREF

    # ---- термопари: дзеркально біля TC_L / TC_R (F.Cu, <= 5 мм від клемника, зазор під +/-)
    put("U6", 15.3, 49.75, 0)
    put("FB3", 12.6, 44.8, 0)
    put("FB4", 12.6, 54.7, 0)
    put("R26", 16.0, 44.8, 0)
    put("R27", 16.0, 54.7, 0)
    put("R32", 19.2, 44.3, 0)
    put("R33", 19.5, 47.2, 90)
    put("C38", 19.5, 50.6, 90)
    put("R34", 19.5, 54.4, 0)
    put("C34", 15.0, 56.6, 0)
    put("C36", 15.0, 58.3, 0)

    put("U8", 58.7, 49.75, 180)
    put("FB5", 61.4, 54.7, 180)
    put("FB6", 61.4, 44.8, 180)
    put("R28", 58.0, 54.7, 180)
    put("R29", 58.0, 44.8, 180)
    put("R37", 54.8, 44.3, 180)
    put("R36", 54.5, 47.2, 270)
    put("C39", 54.5, 50.6, 90)
    put("R35", 54.5, 54.4, 180)
    put("C35", 59.0, 56.6, 0)
    put("C37", 59.0, 58.3, 0)

    # ---- CAN, захист, розділений термінатор і TP11/TP12 (з зазором над BUS_OUT)
    put("U3", 45.0, 56.0, 180)               # CANH_T/CANL_T вліво, CAN_TX/CAN_RX вправо
    put("C10", 50.2, 54.6, 90)
    put("C11", 50.2, 57.9, 90)
    put("R4", 45.0, 59.8, 0)
    put("R7", 38.8, 53.9, 0)
    put("R8", 38.8, 55.6, 0)
    put("L2", 38.2, 58.8, 0)                 # DNP
    put("D5", 32.5, 59.0, 90)                # 1=CANH зліва, 2=CANL справа, 3=GND угорі
    put("R5", 26.2, 54.6, 0)
    put("R6", 26.2, 57.2, 0)
    put("C12", 22.5, 55.9, 90)
    put("JP1", 21.0, 60.2, 0)
    put("JP2", 25.0, 60.2, 0)
    put("TP11", 54.2, 62.4, 0)               # CANH
    put("TP12", 59.2, 62.4, 0)               # CANL


# клемники: (перший вивід x, y, кут); корпус дивиться назовні
CONNECTORS = {
    "J5": (30.0, EDGE_TO_PINS, 180),       # BUS_IN, верхній край
    "J6": (30.0, H - EDGE_TO_PINS, 0),     # BUS_OUT, нижній край
    "J1": (EDGE_TO_PINS, 22.5, 270),       # KNOCK_L, лівий край
    "J2": (EDGE_TO_PINS, 48.0, 270),       # TC_L
    "J3": (W - EDGE_TO_PINS, 29.5, 90),    # KNOCK_R, правий край
    "J4": (W - EDGE_TO_PINS, 51.5, 90),    # TC_R
}

TP_LABEL = {
    "TP1": ("5V", 2.2, 0.0), "TP2": ("AVDD", 0, 1.65), "TP3": ("VREF", 0, 1.65),
    "TP4": ("3V3", 0, 1.65), "TP5": ("GND", 0, -1.65), "TP6": ("AMPL", 0, -1.65),
    "TP7": ("AMPR", 0, -1.65), "TP8": ("BCK", 0, -1.65), "TP9": ("LRCK", 0, -2.0),
    "TP10": ("DIN", 0, -2.0), "TP11": ("CANH", 0, 1.65), "TP12": ("CANL", 0, 1.65),
    "TP13": ("BOOT", 0, -1.65), "TP14": ("VIN", -2.2, 0.0),
}

# Зшивальні переходи (крім 5 теплових під кожним EP U6/U8).
# Смуга x=[20.0..22.5] на In2.Cu зарезервована під CANH/CANL і SHIELD.
STITCH = [
    # теплові переходи всередині EP (pad 21) обох MCP9600 (U6, U8)
    (15.3, 49.75), (14.45, 48.90), (16.15, 48.90), (14.45, 50.60), (16.15, 50.60),
    (58.7, 49.75), (57.85, 48.90), (59.55, 48.90), (57.85, 50.60), (59.55, 50.60),
    # симетричні теплові переходи вирівнювання біля клемників термопар
    (10.8, 48.0), (10.8, 51.5), (63.2, 48.0), (63.2, 51.5),
    # захисний ряд між дроселем L1 (/power/SW) і вхідним вузлом лівого підсилювача (INN_L);
    # x = 30,0 пропущено: там на In2.Cu йде транзит +24V_BUS
    (26.4, 27.1), (28.4, 27.1), (31.6, 27.1), (33.2, 27.1),
    # повернення біля входу живлення, понижувача й LDO
    (9.8, 17.5), (18.0, 22.4), (24.5, 20.5), (35.5, 26.8), (50.8, 25.0),
    # біля AFE, PCM1808 і CAN (у т.ч. біля U5.5 DGND і J6.2 GND для повних термоспиць)
    (27.6, 34.4), (46.4, 34.4), (35.7, 45.4), (37.65, 45.4), (33.5, 41.2), (40.5, 41.2),
    (25.2, 10.2), (33.5, 64.2), (47.5, 58.8),
    # периметр
    (9.5, 12.0), (9.5, 39.0), (9.5, 62.0), (64.5, 39.0), (64.5, 62.0), (64.5, 16.0),
]

NETCLASSES = {
    "Power": dict(track=0.5, nets=[
        "/power/VIN_PROT", "/power/VIN_F", "/power/SW", "/power/+5V3",
        "5V_MOD", "/mcu/5V_ESP", "3V3_P", "/mcu/3V3_ESP", "AVDD", "Net-(D1-A)"]),
    "Bus24": dict(track=0.8, nets=["+24V_BUS"]),
}


def lib_path(lib):
    local = os.path.join(PRJ, lib + ".pretty")
    return local if os.path.isdir(local) else os.path.join(FPDIR, lib + ".pretty")


def add_track(board, net_item, layer, width_mm, pts, locked=True):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if (x1, y1) == (x2, y2):
            continue
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(P(x1, y1))
        t.SetEnd(P(x2, y2))
        t.SetLayer(layer)
        t.SetWidth(mm(width_mm))
        t.SetNet(net_item)
        t.SetLocked(locked)
        board.Add(t)


def add_via(board, net_item, x, y, dia_mm=0.6, drill_mm=0.3, locked=True):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(P(x, y))
    v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetDrill(mm(drill_mm))
    v.SetWidth(pcbnew.F_Cu, mm(dia_mm))
    v.SetNet(net_item)
    v.SetLocked(locked)
    board.Add(v)
    return (x, y)


def pad_xy(board, ref, pin):
    fp = board.FindFootprintByReference(ref)
    for p in fp.Pads():
        if p.GetNumber() == str(pin):
            pos = p.GetPosition()
            return (round(to_mm(pos.x) - OX, 3), round(to_mm(pos.y) - OY, 3))
    raise KeyError(f"{ref}.{pin}")


def preroute_critical(board, net):
    """Жорстко розводить і блокує критичні траси до запуску Freerouting."""
    # 1. /power/SW (тільки F.Cu, без переходів)
    u1_6 = pad_xy(board, "U1", 6)
    c3_2 = pad_xy(board, "C3", 2)
    d3_1 = pad_xy(board, "D3", 1)
    l1_1 = pad_xy(board, "L1", 1)
    add_track(board, net("/power/SW"), pcbnew.F_Cu, 0.6, [
        u1_6, c3_2, (c3_2[0], c3_2[1] + 1.3), (d3_1[0] - 1.3, d3_1[1]), d3_1,
        (l1_1[0] - 0.8, d3_1[1]), l1_1,
    ])

    # 2. /power/CB (тільки F.Cu)
    u1_1 = pad_xy(board, "U1", 1)
    c3_1 = pad_xy(board, "C3", 1)
    add_track(board, net("/power/CB"), pcbnew.F_Cu, 0.3, [u1_1, (u1_1[0], c3_1[1] - 0.36), c3_1])

    # 3. /power/FB (< 6 мм, тільки F.Cu, зверху від U1 — подалі від L1/SW)
    u1_3 = pad_xy(board, "U1", 3)
    r3_1 = pad_xy(board, "R3", 1)
    r2_2 = pad_xy(board, "R2", 2)
    add_track(board, net("/power/FB"), pcbnew.F_Cu, 0.25, [
        u1_3, (u1_3[0] + 0.97, r3_1[1]), r3_1, r2_2,
    ])

    # 4. /power/+5V3 (тільки F.Cu, R2 бере напругу з вихідного боку, не повз L1)
    l1_2 = pad_xy(board, "L1", 2)
    c4_1 = pad_xy(board, "C4", 1)
    c5_1 = pad_xy(board, "C5", 1)
    d4_2 = pad_xy(board, "D4", 2)
    r2_1 = pad_xy(board, "R2", 1)
    add_track(board, net("/power/+5V3"), pcbnew.F_Cu, 0.5, [l1_2, (l1_2[0], c4_1[1]), c4_1, c5_1])
    add_track(board, net("/power/+5V3"), pcbnew.F_Cu, 0.5, [c4_1, (c4_1[0], d4_2[1] + 1.2), (d4_2[0], d4_2[1] + 1.2), d4_2])
    add_track(board, net("/power/+5V3"), pcbnew.F_Cu, 0.25, [r2_1, (d4_2[0], r2_1[1]), d4_2])

    # 5. Транзит +24V_BUS: 1.0 мм на In2.Cu + короткий перехід на B.Cu біля J6, щоб не перетинати CAN
    j5_1 = pad_xy(board, "J5", 1)
    j6_1 = pad_xy(board, "J6", 1)
    f1_1 = pad_xy(board, "F1", 1)
    v24 = add_via(board, net("+24V_BUS"), 30.0, 59.8, dia_mm=0.8, drill_mm=0.4)
    add_track(board, net("+24V_BUS"), pcbnew.In2_Cu, 1.0, [j5_1, v24])
    add_track(board, net("+24V_BUS"), pcbnew.B_Cu, 1.0, [v24, j6_1])
    add_track(board, net("+24V_BUS"), pcbnew.F_Cu, 0.8, [j5_1, (j5_1[0], 10.6), (f1_1[0], 10.6), f1_1])

    # 6. Диференційна пара CANH / CANL на In2.Cu (крок 0,50 мм, зазор 0,25 мм)
    j5_3 = pad_xy(board, "J5", 3)   # CANH (23.0, 8.0)
    j5_4 = pad_xy(board, "J5", 4)   # CANL (19.5, 8.0)
    j6_3 = pad_xy(board, "J6", 3)   # CANH (37.0, 66.0)
    j6_4 = pad_xy(board, "J6", 4)   # CANL (40.5, 66.0)
    # Розводимо перехрестя J5 на різних шарах (B.Cu vs In2.Cu) із великим зазором до переходу CANH
    vh = add_via(board, net("CANH"), 20.5, 12.5)
    add_track(board, net("CANH"), pcbnew.B_Cu, 0.25, [j5_3, (23.0, 10.0), (20.5, 12.5)])
    add_track(board, net("CANL"), pcbnew.In2_Cu, 0.25, [j5_4, (22.2, 10.7), (22.2, 12.8), (21.75, 13.25)])
    add_track(board, net("CANH"), pcbnew.In2_Cu, 0.25, [
        vh, (21.25, 13.25), (21.25, 53.5), (30.25, 62.5), (34.5, 62.5), (37.0, 65.0), j6_3,
    ])
    add_track(board, net("CANL"), pcbnew.In2_Cu, 0.25, [
        (21.75, 13.25), (21.75, 53.3), (30.45, 62.0), (37.5, 62.0), (40.5, 65.0), j6_4,
    ])

    # 7. Транзит SHIELD на In2.Cu (по x=20.0 повз U6/CAN і знизу від контактів J6)
    j5_5 = pad_xy(board, "J5", 5)
    j6_5 = pad_xy(board, "J6", 5)
    add_track(board, net("SHIELD"), pcbnew.In2_Cu, 0.4, [
        j5_5, (16.0, 10.8), (19.6, 14.4), (19.6, 67.5), (21.6, 69.5), (42.0, 69.5), (44.0, 67.5), j6_5,
    ])


def build():
    table()
    comps, pad_net = load_netlist()
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)   # суцільна земля: трасувальник не чіпає
    nets = {}

    def net(name):
        if name not in nets:
            ni = pcbnew.NETINFO_ITEM(board, name)
            board.Add(ni)
            nets[name] = ni
        return nets[name]

    # контур плати
    rect = pcbnew.PCB_SHAPE(board)
    rect.SetShape(pcbnew.SHAPE_T_RECT)
    rect.SetStart(P(0, 0))
    rect.SetEnd(P(W, H))
    rect.SetLayer(pcbnew.Edge_Cuts)
    rect.SetWidth(mm(0.1))
    board.Add(rect)

    missing = [r for r in comps if r not in PLACE and r not in CONNECTORS]
    if missing:
        raise SystemExit("no placement for: " + " ".join(sorted(missing)))

    # зсуви шовкографічних референсів мікросхем, щоб не перекривали пади
    ic_ref_offset = {
        "U3": (0.0, -3.6),
        "U4": (0.0, 0.0),
        "U5": (0.0, 0.0),
        "U6": (0.0, -3.6),
        "U7": (7.62, 19.2),
        "U8": (0.0, -3.6),
    }

    for ref, c in sorted(comps.items()):
        lib, name = c["fp"].split(":")
        fp = pcbnew.FootprintLoad(lib_path(lib), name)
        if fp is None:
            raise SystemExit(f"footprint not found: {c['fp']}")
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetPath(pcbnew.KIID_PATH(c["sheet"] + c["uuid"]))
        board.Add(fp)
        if ref in CONNECTORS:
            x, y, rot = CONNECTORS[ref]
            side = T
        else:
            x, y, rot, side = PLACE[ref]
        fp.SetPosition(P(x, y))
        if side == B:
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(rot)
        for pad in fp.Pads():
            n = pad_net.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(net(n))
        for fname, key in (("Datasheet", "datasheet"), ("Description", "description")):
            if fp.HasField(fname):
                fp.GetField(fname).SetText(c[key])
            else:
                fp.SetField(fname, c[key])
                fp.GetField(fname).SetVisible(False)
        for fname, fval in c["extra"].items():      # номери LCSC і типи деталей для монтажу
            fp.SetField(fname, fval)
            fp.GetField(fname).SetVisible(False)
        if "DNP" in c["value"]:
            fp.SetDNP(True)

        # шовкографія: дрібні деталі та тісні мікросхеми (U1, U2) -> Fab;
        # великі мікросхеми, J7 і перемички JP -> чисті підписи поза падами (>= 0,8 мм)
        refo, val = fp.Reference(), fp.Value()
        val.SetVisible(False)
        fab = pcbnew.B_Fab if side == B else pcbnew.F_Fab
        if ref.startswith(("TP", "H", "NT")):
            refo.SetVisible(False)
        elif ref in ic_ref_offset:
            dx, dy = ic_ref_offset[ref]
            refo.SetLayer(pcbnew.F_SilkS)
            refo.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
            refo.SetTextThickness(mm(0.12))
            refo.SetPosition(P(x + dx, y + dy))
            if ref == "U5":
                refo.SetTextAngleDegrees(0)
        elif ref == "J7":
            refo.SetLayer(pcbnew.F_SilkS)
            refo.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
            refo.SetTextThickness(mm(0.12))
            refo.SetPosition(P(x, y - 2.4))
        elif ref.startswith("JP"):
            refo.SetLayer(pcbnew.F_SilkS)
            refo.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
            refo.SetTextThickness(mm(0.12))
            refo.SetPosition(P(x, y + (-2.5 if rot else 1.9)))
            refo.SetTextAngleDegrees(0)
        else:
            refo.SetLayer(fab)
            refo.SetTextSize(pcbnew.VECTOR2I(mm(0.6), mm(0.6)))
            refo.SetTextThickness(mm(0.1))
            refo.SetPosition(fp.GetPosition())

    # ---- підписи на шовкографії (усі >= 0,8 мм, товщина >= 0,12 мм)
    def silk(text, x, y, size=0.8, just=None, layer=pcbnew.F_SilkS):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(text)
        t.SetPosition(P(x, y))
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
        t.SetTextThickness(mm(max(0.12, size * 0.15)))
        if just == "left":
            t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
        elif just == "right":
            t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_RIGHT)
        board.Add(t)

    for ref, (text, dx, dy) in TP_LABEL.items():
        x, y, _, _ = PLACE[ref]
        silk(text, x + dx, y + dy, 0.8)

    for i, t in enumerate(("24V", "GND", "H", "L", "SH")):
        silk(t, 30.0 - 3.5 * i, 11.4, 0.8)
        silk(t, 30.0 + 3.5 * i, 62.6, 0.8)
    silk("BUS IN", 9.0, 11.4, 0.85, "left")
    silk("BUS OUT", 47.0, 62.6, 0.85, "left")

    silk("KNOCK L", 11.2, 32.5, 0.9, "left")
    silk("SIG", 10.7, 22.5, 0.8, "left")
    silk("RET", 10.7, 26.0, 0.8, "left")
    silk("SH", 10.7, 29.5, 0.8, "left")

    silk("KNOCK R", 63.6, 37.8, 0.85, "right")
    silk("SH", 63.3, 22.5, 0.8, "right")
    silk("RET", 63.3, 26.0, 0.8, "right")
    silk("SIG", 63.3, 29.5, 0.8, "right")

    silk("TC L", 14.5, 41.8, 0.9)
    silk("+", 10.7, 48.0, 0.8, "left")
    silk("-", 10.7, 51.5, 0.8, "left")

    silk("TC R", 59.5, 41.8, 0.9)
    silk("-", 63.3, 48.0, 0.8, "right")
    silk("+", 63.3, 51.5, 0.8, "right")

    silk("5V", 61.6, 8.5, 0.8)
    silk("TERM", 23.0, 63.7, 0.8)
    silk("TechBIT", 14.8, 69.0, 0.9)
    silk("AXLE v2 rev B", 14.8, 70.8, 0.8)

    # ---- суцільний полігон GND на In1.Cu (зазор 0,55 мм від краю плати)
    def zone(netname, layer, pts, prio, name):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(net(netname))
        z.SetZoneName(name)
        z.SetAssignedPriority(prio)
        z.SetMinThickness(mm(0.2))
        z.SetLocalClearance(mm(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.25))
        z.SetThermalReliefSpokeWidth(mm(0.35))
        o = z.Outline()
        o.NewOutline()
        for x, y in pts:
            o.Append(mm(OX + x), mm(OY + y))
        board.Add(z)
        return z

    full = [(0.55, 0.55), (W - 0.55, 0.55), (W - 0.55, H - 0.55), (0.55, H - 0.55)]
    zone("GND", pcbnew.In1_Cu, full, 0, "GND_In1")

    for x, y in STITCH:
        add_via(board, net("GND"), x, y, dia_mm=0.55, drill_mm=0.30, locked=True)

    preroute_critical(board, net)
    return board, nets, zone, full


def write_project():
    pro_path = os.path.join(PRJ, NAME + ".kicad_pro")
    pro = json.load(open(pro_path, encoding="utf-8"))
    classes = [dict(name="Default", clearance=0.2, track_width=0.25, via_diameter=0.6, via_drill=0.3,
                    microvia_diameter=0.3, microvia_drill=0.1, diff_pair_width=0.2,
                    diff_pair_gap=0.25, diff_pair_via_gap=0.25, bus_width=12, wire_width=6,
                    line_style=0, pcb_color="rgba(0, 0, 0, 0.000)",
                    schematic_color="rgba(0, 0, 0, 0.000)", priority=2147483647)]
    patterns = []
    for i, (cname, c) in enumerate(NETCLASSES.items()):
        d = dict(classes[0])
        d.update(name=cname, track_width=c["track"], priority=i)
        classes.append(d)
        patterns += [dict(netclass=cname, pattern=n) for n in c["nets"]]
    pro["net_settings"] = dict(classes=classes, meta=dict(version=4), net_colors=None,
                               netclass_assignments=None, netclass_patterns=patterns)
    board = pro.setdefault("board", {})
    ds = board.setdefault("design_settings", {})
    rules = ds.setdefault("rules", {})
    rules.update(dict(
        min_clearance=0.15, min_copper_edge_clearance=0.5, min_hole_clearance=0.25,
        min_hole_to_hole=0.25, min_track_width=0.2, min_via_annular_width=0.1,
        min_via_diameter=0.5, min_through_hole_diameter=0.2,
        min_silk_clearance=0.0, min_text_height=0.8, min_text_thickness=0.12,
        min_microvia_diameter=0.2, min_microvia_drill=0.1,
        min_connection=0.0, min_resolved_spokes=2, max_error=0.005,
        solder_mask_to_copper_clearance=0.0, min_groove_width=0.0,
        use_height_for_length_calcs=True,
    ))
    sev = ds.setdefault("rule_severities", {})
    # кромка корпусів кутових клемників MC-GF-3.5 перекриває Edge.Cuts на 0,17 мм - завод обрізає
    sev["silk_edge_clearance"] = "ignore"
    sev["silk_over_copper"] = "warning"
    json.dump(pro, open(pro_path, "w", encoding="utf-8"), indent=2)


def widen_narrow_tracks(board, min_w_mm=0.20):
    """Розширює мікросегменти, які автотрасувальник міг звузити нижче min_w_mm."""
    changed = 0
    min_w = mm(min_w_mm)
    for t in board.GetTracks():
        if not isinstance(t, pcbnew.PCB_VIA) and t.GetWidth() < min_w:
            t.SetWidth(min_w)
            changed += 1
    if changed:
        print(f"widened {changed} narrow track segments to {min_w_mm} mm")


def verify_layout(board):
    """Автоперевірка якості розміщення й критичного трасування."""
    errors = []
    # 1. Жодної SMD-деталі на B.Cu
    for fp in board.GetFootprints():
        if board.GetLayerName(fp.GetLayer()) != "F.Cu":
            errors.append(f"Footprint {fp.GetReference()} is on {board.GetLayerName(fp.GetLayer())} instead of F.Cu")

    # 2. Перекриття зон (courtyard) на F.Cu
    boxes = []
    for fp in board.GetFootprints():
        bb = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        l, r = to_mm(bb.GetLeft()) - OX, to_mm(bb.GetRight()) - OX
        t, b = to_mm(bb.GetTop()) - OY, to_mm(bb.GetBottom()) - OY
        boxes.append((fp.GetReference(), l, t, r, b))
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            r1, x1a, y1a, x1b, y1b = boxes[i]
            r2, x2a, y2a, x2b, y2b = boxes[j]
            if x1a < x2b - 0.01 and x2a < x1b - 0.01 and y1a < y2b - 0.01 and y2a < y1b - 0.01:
                errors.append(f"Courtyard overlap: {r1} <-> {r2}")

    # 3. Зазор U7 від J5 та J3 >= 2.5 мм
    u7 = next(b for b in boxes if b[0] == "U7")
    j5 = next(b for b in boxes if b[0] == "J5")
    j3 = next(b for b in boxes if b[0] == "J3")
    gap_j5 = u7[1] - j5[3]
    gap_j3 = j3[1] - u7[3]
    if gap_j5 < 2.5:
        errors.append(f"U7 to J5 gap too small: {gap_j5:.2f} mm")
    if gap_j3 < 2.5:
        errors.append(f"U7 to J3 gap too small: {gap_j3:.2f} mm")

    # 4. Жодної доріжки на In1.Cu; немає переходів на /power/SW і /power/FB; довжина FB < 10 мм і без перетину з L1
    l1_bb = next(b for b in boxes if b[0] == "L1")
    fb_len = 0.0
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            if t.GetNetname() in ("/power/SW", "/power/FB"):
                errors.append(f"Forbidden via on {t.GetNetname()}")
        else:
            if board.GetLayerName(t.GetLayer()) == "In1.Cu":
                errors.append(f"Track on In1.Cu: {t.GetNetname()}")
            if t.GetNetname() == "/power/FB":
                fb_len += to_mm(t.GetLength())
                sx, sy = to_mm(t.GetStart().x) - OX, to_mm(t.GetStart().y) - OY
                ex, ey = to_mm(t.GetEnd().x) - OX, to_mm(t.GetEnd().y) - OY
                if not (max(sx, ex) < l1_bb[1] or min(sx, ex) > l1_bb[3] or
                        max(sy, ey) < l1_bb[2] or min(sy, ey) > l1_bb[4]):
                    errors.append("/power/FB crosses L1 courtyard")
    if fb_len <= 0 or fb_len >= 10.0:
        errors.append(f"/power/FB length invalid: {fb_len:.2f} mm")

    # 5. Теплові переходи всередині EP обох MCP9600 (>= 4 на кожен)
    for uref in ("U6", "U8"):
        fp = board.FindFootprintByReference(uref)
        ep = [p for p in fp.Pads() if p.GetNumber() == "21"][0]
        ex, ey = to_mm(ep.GetPosition().x) - OX, to_mm(ep.GetPosition().y) - OY
        ew, eh = to_mm(ep.GetSize().x), to_mm(ep.GetSize().y)
        cnt = 0
        for t in board.GetTracks():
            if isinstance(t, pcbnew.PCB_VIA):
                vx, vy = to_mm(t.GetPosition().x) - OX, to_mm(t.GetPosition().y) - OY
                if abs(vx - ex) <= ew / 2 and abs(vy - ey) <= eh / 2:
                    cnt += 1
        if cnt < 4:
            errors.append(f"{uref} EP has only {cnt} thermal vias (need >= 4)")

    # 6. Усі зшивальні переходи зберегли мережу GND
    gnd_vias = {
        (round(to_mm(t.GetPosition().x) - OX, 2), round(to_mm(t.GetPosition().y) - OY, 2)): t.GetNetname()
        for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA)
    }
    for sx, sy in STITCH:
        netn = gnd_vias.get((round(sx, 2), round(sy, 2)))
        if netn != "GND":
            errors.append(f"Stitch via at ({sx}, {sy}) has net {netn!r} instead of GND")

    if errors:
        raise SystemExit("Layout verification FAILED:\n  - " + "\n  - ".join(errors))
    print(f"Layout verification OK: U7-J5={gap_j5:.2f}mm, U7-J3={gap_j3:.2f}mm, FB={fb_len:.2f}mm, 100% F.Cu SMD")


def save(board, suffix=""):
    path = os.path.join(PRJ, NAME + suffix + ".kicad_pcb")
    pcbnew.SaveBoard(path, board)
    return path


def main():
    stage = sys.argv[1] if len(sys.argv) > 1 else "place"
    path = os.path.join(PRJ, NAME + ".kicad_pcb")
    full = [(0.55, 0.55), (W - 0.55, 0.55), (W - 0.55, H - 0.55), (0.55, H - 0.55)]
    if stage == "place":
        write_project()
        board, nets, zone, full = build()
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        verify_layout(board)
        save(board)
        print("saved", path)
        return
    # ---- трасування: розміщення робимо окремим процесом, щоб плата
    # завантажилась разом із класами кіл із файла проєкту
    subprocess.run([sys.executable, os.path.abspath(__file__), "place"], check=True)
    board = pcbnew.LoadBoard(path)
    for n in ("+24V_BUS", "5V_MOD"):
        print("netclass", n, board.FindNet(n).GetNetClassName())
    dsn = os.path.join(PRJ, NAME + ".dsn")
    ses = os.path.join(PRJ, NAME + ".ses")
    if os.path.exists(ses):
        os.remove(ses)
    if not pcbnew.ExportSpecctraDSN(board, dsn):
        raise SystemExit("DSN export failed")
    passes = os.environ.get("FR_PASSES", "40")
    r = subprocess.run([JAVA, "-jar", FREEROUTING, "-de", dsn, "-do", ses, "-mp", passes,
                        "--gui.enabled=false"], capture_output=True, text=True)
    open(os.path.join(PRJ, "freerouting.log"), "w").write(r.stdout + r.stderr)
    if not os.path.exists(ses):
        raise SystemExit("Freerouting produced no session file; see freerouting.log")
    if not pcbnew.ImportSpecctraSES(board, ses):
        raise SystemExit("SES import failed")
    if not os.environ.get("KEEP_DSN"):
        os.remove(dsn)
        os.remove(ses)

    widen_narrow_tracks(board, 0.20)

    # ---- полігони GND на F.Cu, In2.Cu, B.Cu і заливка
    def zone2(netname, layer, pts, prio, name):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(board.FindNet(netname))
        z.SetZoneName(name)
        z.SetAssignedPriority(prio)
        z.SetMinThickness(mm(0.2))
        z.SetLocalClearance(mm(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.25))
        z.SetThermalReliefSpokeWidth(mm(0.35))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        o = z.Outline()
        o.NewOutline()
        for x, y in pts:
            o.Append(mm(OX + x), mm(OY + y))
        board.Add(z)

    zone2("GND", pcbnew.F_Cu, full, 0, "GND_F")
    zone2("GND", pcbnew.In2_Cu, full, 0, "GND_In2")
    zone2("GND", pcbnew.B_Cu, full, 0, "GND_B")
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    verify_layout(board)
    pcbnew.SaveBoard(path, board)
    print("routed and saved", path)


if __name__ == "__main__":
    main()
