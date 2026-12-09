#!/usr/bin/env python3
"""Генератор плати осьового вузла TechBIT v2 (KiCad 10).

Запускати інтерпретатором Python із KiCad (потрібен модуль pcbnew):

  PY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9
  $PY scripts/gen_axle_node_v2_pcb.py place    # лише розміщення
  $PY scripts/gen_axle_node_v2_pcb.py route    # розміщення + Freerouting + полігони

Кроки:
  1. нетлист зі схеми (kicad-cli);
  2. плата 68 x 68 мм, 4 шари, розміщення за таблицею PLACE;
  3. полігони землі на In1 (GND і GNDA), зшивальні переходи;
  4. експорт .dsn -> Freerouting -> імпорт .ses;
  5. полігони GND/GNDA на решті шарів, заливка, збереження.

Координати в таблицях - міліметри від лівого верхнього кута плати.
Для деталей на нижньому боці координати теж «вид зверху».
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
FREEROUTING = os.environ.get(
    "FREEROUTING_JAR",
    os.path.normpath(os.path.join(HERE, "..", "..", "..", "tools", "freerouting",
                                  "freerouting-2.6.0.jar")))

W = H = 68.0          # розмір плати, мм
OX, OY = 100.0, 60.0  # зсув плати на аркуші KiCad
EDGE_TO_PINS = 8.0    # від краю плати до ряду виводів клемника

mm = pcbnew.FromMM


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
        comps[ref] = dict(value=child(c, "value")[1], fp=child(c, "footprint")[1],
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
    # ---- кріплення й модуль
    put("H1", 4, 4)
    put("H2", 64, 4)
    put("H3", 4, 64)
    put("H4", 64, 64)
    put("U7", 39.9, 2.6, 0)                 # USB-C модуля дивиться у верхній край

    # ---- аналоговий тракт (верх, зона GNDA по центру)
    dy = 2.0
    put("U4", 34.0, 28 + dy)
    put("C17", 34.0, 23.9 + dy)
    put("C18", 34.0, 22.2 + dy)
    for ref, x, y, rot in (("R11", 23.0, 27.4, 0), ("C19", 26.6, 27.4, 0), ("C20", 27.6, 23.2, 0),
                           ("R12", 27.6, 25.3, 0), ("D8", 27.0, 30.8, 0), ("R13", 27.6, 33.6, 0),
                           ("R14", 23.8, 33.6, 0), ("R15", 31.2, 32.8, 90), ("C21", 31.2, 35.9, 90),
                           ("C22", 32.9, 35.9, 90), ("TP6", 23.2, 23.6, 0)):
        put(ref, x, y + dy, rot)
    for ref, x, y, rot in (("R17", 45.0, 27.4, 180), ("C24", 41.4, 27.4, 180),
                           ("C25", 40.4, 23.2, 180), ("R18", 40.4, 25.3, 180),
                           ("D9", 41.0, 30.8, 180), ("R19", 40.4, 33.6, 180),
                           ("R20", 44.2, 33.6, 180), ("R21", 36.8, 32.8, 90),
                           ("C26", 36.8, 35.9, 90), ("C27", 35.1, 35.9, 90), ("TP7", 44.8, 23.6, 0)):
        put(ref, x, y + dy, rot)
    put("D6", 16.5, 20.5, 0)                # TVS біля KNOCK_L
    put("D7", 51.5, 27.5, 180)              # TVS біля KNOCK_R
    # АЦП
    put("U5", 34.0, 44.0, 90)
    put("C33", 29.2, 45.2)
    put("C32", 28.8, 47.4)
    put("C28", 29.6, 50.0)
    put("C29", 32.2, 49.6, 90)
    put("C30", 34.2, 49.6, 90)
    put("C31", 37.0, 50.0)
    put("R25", 40.3, 38.6)
    put("NT1", 48.0, 44.0, 180)
    # AVDD і VREF
    put("FB2", 22.5, 39.0)
    put("C13", 22.5, 41.0)
    put("C14", 22.5, 42.9)
    put("C16", 22.5, 44.6)
    put("R9", 26.0, 39.0)
    put("R10", 26.0, 40.7)
    put("C15", 26.2, 42.6)

    # ---- термопари: мікросхеми зверху біля клемників, пасивні знизу
    put("U6", 14.6, 45.25, 0)
    put("C34", 14.6, 49.6)
    put("C36", 14.6, 51.3)
    put("U8", 53.4, 45.25, 180)
    put("C35", 53.4, 49.6)
    put("C37", 53.4, 51.3)
    for ref, x, y, rot in (("FB3", 11.8, 43.0, 0), ("FB4", 11.8, 47.5, 0), ("R33", 14.9, 41.4, 0),
                           ("R26", 14.9, 43.0, 0), ("R27", 14.9, 47.5, 0), ("R34", 14.9, 49.1, 0),
                           ("R32", 18.0, 41.4, 0), ("C38", 18.0, 45.25, 90)):
        put(ref, x, y, rot, B)
    for ref, x, y, rot in (("FB5", 56.2, 47.5, 180), ("FB6", 56.2, 43.0, 180),
                           ("R36", 53.1, 49.1, 180), ("R28", 53.1, 47.5, 180),
                           ("R29", 53.1, 43.0, 180), ("R37", 53.1, 41.4, 180),
                           ("R35", 50.0, 49.1, 180), ("C39", 50.0, 45.25, 90)):
        put(ref, x, y, rot, B)

    # ---- тест-пади (верх, праворуч) і перемички термінатора
    grid = [["TP8", "TP9", "TP10"], ["TP13", "TP11", "TP12"],
            ["TP1", "TP4", "TP5"], ["TP14", "TP2", "TP3"]]
    for r, row in enumerate(grid):
        for c, ref in enumerate(row):
            put(ref, 48.2 + 3.6 * c, 31.4 + 3.0 * r)
    put("JP1", 13.5, 59.0)
    put("JP2", 13.5, 62.5)

    # ---- живлення (низ, під клемником BUS_IN і нижче)
    for ref, x, y, rot in (("F1", 33.5, 3.2, 180), ("D1", 26.0, 3.2, 0), ("D2", 17.5, 3.2, 180),
                           ("FB1", 11.8, 3.2, 0), ("C1", 11.0, 13.0, 90), ("C2", 14.3, 12.0, 90),
                           ("R1", 14.3, 15.2, 90), ("U1", 18.0, 14.4, 0), ("C3", 18.0, 11.6, 0),
                           ("D3", 18.5, 18.7, 0), ("L1", 25.0, 13.2, 0), ("R2", 25.0, 17.6, 0),
                           ("R3", 28.3, 17.6, 0), ("C4", 31.5, 11.6, 90), ("C5", 34.2, 11.6, 90),
                           ("D4", 33.5, 16.2, 0), ("C6", 31.0, 19.8, 0), ("C7", 34.6, 19.8, 0),
                           ("U2", 25.5, 22.0, 0), ("C8", 21.6, 21.7, 0), ("C9", 29.6, 22.6, 0)):
        put(ref, x, y, rot, B)

    # ---- біля модуля (низ, між рядами його виводів)
    for ref, x, y, rot in (("D10", 47.5, 4.2, 180), ("D11", 47.5, 8.2, 0), ("R22", 51.5, 11.8, 0),
                           ("R23", 43.5, 11.8, 0), ("R24", 43.5, 13.5, 0), ("R38", 51.5, 15.3, 0),
                           ("R30", 51.5, 24.0, 0), ("R31", 51.5, 25.7, 0)):
        put(ref, x, y, rot, B)

    # ---- CAN (низ, над клемником BUS_OUT)
    for ref, x, y, rot in (("U3", 40.5, 50.5, 0), ("C10", 45.9, 49.5, 90), ("C11", 45.9, 52.8, 90),
                           ("R4", 40.5, 54.6, 0), ("R7", 34.6, 48.6, 0), ("R8", 34.6, 50.3, 0),
                           ("L2", 33.9, 54.0, 0), ("D5", 28.5, 54.5, 0), ("R5", 28.5, 48.4, 0),
                           ("R6", 28.5, 50.9, 0), ("C12", 24.0, 49.6, 90)):
        put(ref, x, y, rot, B)


# клемники: (перший вивід x, y, кут); корпус має дивитися назовні
CONNECTORS = {
    "J5": (29.5, EDGE_TO_PINS, 180),       # BUS_IN, верхній край
    "J6": (27.0, H - EDGE_TO_PINS, 0),     # BUS_OUT, нижній край
    "J1": (EDGE_TO_PINS, 20.5, 270),       # KNOCK_L, лівий край
    "J2": (EDGE_TO_PINS, 43.5, 270),       # TC_L
    "J3": (W - EDGE_TO_PINS, 27.5, 90),    # KNOCK_R, правий край
    "J4": (W - EDGE_TO_PINS, 47.0, 90),    # TC_R
}

# GNDA на In1: блок під аналоговим трактом і два вузькі «рукави» до виводів
# повернення датчиків (J1.2 і J3.2)
GNDA_IN1 = [(5.5, 22.6), (20, 22.6), (20, 23.3), (48, 23.3), (48, 22.6), (62.5, 22.6),
            (62.5, 25.4), (48, 25.4), (48, 54), (20, 54), (20, 25.4), (5.5, 25.4)]
GNDA_TOP = [(20, 23.3), (48, 23.3), (48, 54), (20, 54)]

TP_LABEL = {"TP1": "5V", "TP2": "AVDD", "TP3": "VREF", "TP4": "3V3", "TP5": "GND", "TP6": "AMPL",
            "TP7": "AMPR", "TP8": "BCK", "TP9": "LRCK", "TP10": "DIN", "TP11": "CANH",
            "TP12": "CANL", "TP13": "BOOT", "TP14": "VIN"}

# зшивальні переходи: (x, y, коло)
STITCH = [
    (21.2, 33.0, "GNDA"), (46.6, 31.5, "GNDA"), (34.0, 34.6, "GNDA"), (40.5, 43.0, "GNDA"),
    (23.0, 46.8, "GNDA"), (46.9, 46.4, "GNDA"),
    (9.0, 17.0, "GND"), (59.0, 37.5, "GND"), (9.0, 37.5, "GND"), (17.5, 57.0, "GND"),
    (50.5, 57.5, "GND"), (49.4, 42.6, "GND"), (13.0, 31.0, "GND"), (56.0, 31.0, "GND"),
]

NETCLASSES = {
    "Power": dict(track=0.5, nets=["/power/VIN_PROT", "/power/VIN_F", "/power/SW", "/power/+5V3",
                                   "5V_MOD", "/mcu/5V_ESP", "3V3_P", "AVDD", "Net-(D1-A)"]),
    "Bus24": dict(track=0.8, nets=["+24V_BUS"]),
}


def lib_path(lib):
    local = os.path.join(PRJ, lib + ".pretty")
    return local if os.path.isdir(local) else os.path.join(FPDIR, lib + ".pretty")


def build():
    table()
    comps, pad_net = load_netlist()
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)   # шар землі: трасувальник його не чіпає
    nets = {}

    def net(name):
        if name not in nets:
            ni = pcbnew.NETINFO_ITEM(board, name)
            board.Add(ni)
            nets[name] = ni
        return nets[name]

    # контур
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
        if "DNP" in c["value"]:
            fp.SetDNP(True)
        # шовкографія: позначення дрібних деталей ідуть на шар Fab (складальне креслення),
        # на платі лишаються тільки роз'єми, мікросхеми й перемички
        refo, val = fp.Reference(), fp.Value()
        val.SetVisible(False)
        fab = pcbnew.B_Fab if side == B else pcbnew.F_Fab
        if ref.startswith(("TP", "H", "NT")):
            refo.SetVisible(False)
        elif not ref.startswith(("U", "JP")):
            refo.SetLayer(fab)
            refo.SetTextSize(pcbnew.VECTOR2I(mm(0.6), mm(0.6)))
            refo.SetTextThickness(mm(0.1))
            refo.SetPosition(fp.GetPosition())
        else:
            refo.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
            refo.SetTextThickness(mm(0.12))
            if ref.startswith("U"):
                refo.SetPosition(fp.GetPosition())     # усередині контуру мікросхеми

    # перевірка: клемники в межах плати й дивляться назовні
    for ref in CONNECTORS:
        fp = board.FindFootprintByReference(ref)
        bb = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        l, r = pcbnew.ToMM(bb.GetLeft()) - OX, pcbnew.ToMM(bb.GetRight()) - OX
        t, b = pcbnew.ToMM(bb.GetTop()) - OY, pcbnew.ToMM(bb.GetBottom()) - OY
        pads = [(p.GetNumber(), round(pcbnew.ToMM(p.GetPosition().x) - OX, 2),
                 round(pcbnew.ToMM(p.GetPosition().y) - OY, 2)) for p in fp.Pads()]
        print(f"{ref}: courtyard x[{l:.2f},{r:.2f}] y[{t:.2f},{b:.2f}] pads {pads}")

    # ---- підписи на шовкографії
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

    for ref, text in TP_LABEL.items():
        x, y, _, _ = PLACE[ref]
        silk(text, x, y - 1.45, 0.6)
    for i, t in enumerate(("24V", "GND", "H", "L", "SH")):
        silk(t, 29.5 - 3.5 * i, 11.5)
        silk(t, 27.0 + 3.5 * i, 56.7)
    silk("BUS IN", 10.6, 13.3, 0.9, "left")
    silk("BUS OUT", 43.4, 56.7, 0.9, "left")
    silk("KNOCK L", 14.5, 17.4, 0.9)
    silk("SIG", 10.8, 20.5, 0.8, "left")
    silk("RET", 10.8, 24.0, 0.8, "left")
    silk("SH", 10.8, 27.5, 0.8, "left")
    silk("KNOCK R", 50.5, 24.3, 0.9)
    silk("SIG", 57.2, 27.5, 0.8, "right")
    silk("RET", 57.2, 24.9, 0.8, "right")
    silk("TC L", 13.0, 53.4, 0.9)
    silk("+", 10.9, 42.2, 0.9)
    silk("-", 10.9, 48.4, 0.9)
    silk("TC R", 55.0, 53.4, 0.9)
    silk("+", 57.1, 48.3, 0.9)
    silk("-", 57.1, 42.1, 0.9)
    silk("TERM", 15.8, 60.75, 0.8, "left")
    silk("TechBIT  AXLE NODE v2  rev A", 34.0, 54.4, 1.0)

    # ---- полігони землі на In1 (до трасування)
    def zone(netname, layer, pts, prio, name, hole=None):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(net(netname))
        z.SetZoneName(name)
        z.SetAssignedPriority(prio)
        z.SetMinThickness(mm(0.2))
        z.SetLocalClearance(mm(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.25))
        z.SetThermalReliefSpokeWidth(mm(0.4))
        o = z.Outline()
        o.NewOutline()
        for x, y in pts:
            o.Append(mm(OX + x), mm(OY + y))
        if hole:
            o.NewHole()
            for x, y in hole:
                o.Append(mm(OX + x), mm(OY + y))
        board.Add(z)
        return z

    full = [(0.3, 0.3), (W - 0.3, 0.3), (W - 0.3, H - 0.3), (0.3, H - 0.3)]
    # у полігоні GND вирізано місце під GNDA: так трасувальник знає, що перехід
    # GND у цій зоні до шару землі не дістане
    zone("GND", pcbnew.In1_Cu, full, 0, "GND_In1", hole=GNDA_IN1)
    zone("GNDA", pcbnew.In1_Cu, GNDA_IN1, 1, "GNDA_In1")

    for x, y, n in STITCH:
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(P(x, y))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        v.SetDrill(mm(0.3))
        v.SetWidth(pcbnew.F_Cu, mm(0.6))
        v.SetNet(net(n))
        board.Add(v)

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
    ds["rules"] = dict(min_clearance=0.15, min_copper_edge_clearance=0.3, min_hole_clearance=0.25,
                       min_hole_to_hole=0.25, min_track_width=0.15, min_via_annular_width=0.1,
                       min_via_diameter=0.45, min_through_hole_diameter=0.2,
                       min_silk_clearance=0.0, min_text_height=0.6, min_text_thickness=0.08,
                       min_microvia_diameter=0.2, min_microvia_drill=0.1,
                       min_connection=0.0, min_resolved_spokes=1, max_error=0.005,
                       solder_mask_to_copper_clearance=0.0, min_groove_width=0.0,
                       use_height_for_length_calcs=True)
    # шовкографію поверх площадок і за краєм плати завод обрізає сам
    ds["rule_severities"] = dict(silk_edge_clearance="ignore", silk_over_copper="ignore")
    json.dump(pro, open(pro_path, "w", encoding="utf-8"), indent=2)


def save(board, suffix=""):
    path = os.path.join(PRJ, NAME + suffix + ".kicad_pcb")
    pcbnew.SaveBoard(path, board)
    return path


def main():
    stage = sys.argv[1] if len(sys.argv) > 1 else "place"
    path = os.path.join(PRJ, NAME + ".kicad_pcb")
    full = [(0.3, 0.3), (W - 0.3, 0.3), (W - 0.3, H - 0.3), (0.3, H - 0.3)]
    if stage == "place":
        write_project()
        board, nets, zone, full = build()
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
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
    passes = os.environ.get("FR_PASSES", "30")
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

    # ---- решта полігонів і заливка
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
        z.SetThermalReliefSpokeWidth(mm(0.4))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        o = z.Outline()
        o.NewOutline()
        for x, y in pts:
            o.Append(mm(OX + x), mm(OY + y))
        board.Add(z)

    zone2("GND", pcbnew.F_Cu, full, 0, "GND_F")
    zone2("GNDA", pcbnew.F_Cu, GNDA_TOP, 1, "GNDA_F")
    zone2("GND", pcbnew.In2_Cu, full, 0, "GND_In2")
    zone2("GND", pcbnew.B_Cu, full, 0, "GND_B")
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(path, board)
    print("routed and saved", path)


if __name__ == "__main__":
    main()
