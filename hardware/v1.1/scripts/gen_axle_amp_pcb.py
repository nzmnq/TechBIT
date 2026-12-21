#!/usr/bin/env python3
"""Генератор плати осьового модуля v1.1 (KiCad 10): 96 x 71 мм, 2 шари, домашнє травлення.

  PY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9
  $PY hardware/v1.1/scripts/gen_axle_amp_pcb.py

Правила плати (отвори без металізації):
  - усі виводи паяються лише знизу (B.Cu); на F.Cu довкола отворів міді немає;
  - F.Cu - земляний екран, із B.Cu його з'єднують дротяні переходи (VIAS): шматок дроту, пайка з двох боків;
  - переходи стоять у відкритих місцях, не під роз'ємами, колодками й електролітами.

Перезапуск заново розміщує деталі й розводить плату. Координати - мм від лівого верхнього кута, вигляд згори.
"""
import json
import math
import os
import subprocess
import sys
import tempfile

import pcbnew

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
PRJ = os.path.normpath(os.path.join(HERE, "..", "kicad"))
NAME = "Axle_Sensor_Amplifier"
KICAD = os.environ.get("KICAD_APP", "/Applications/KiCad/KiCad.app/Contents")
CLI = os.environ.get("KICAD_CLI", KICAD + "/MacOS/kicad-cli")
FPDIR = os.environ.get("KICAD_FOOTPRINT_DIR", KICAD + "/SharedSupport/footprints")
LIB = "TechBIT_v1_1"
W, H = 96.0, 71.0
OX, OY = 57.0, 113.0
CLEAR = 0.4            # мінімальний зазор між доріжками
ANTIPAD = 0.9          # від краю отвору до міді F.Cu: запас на зсув боків
VIA_D, VIA_DRILL = 2.2, 0.9
mm, to_mm = pcbnew.FromMM, pcbnew.ToMM
F, B = pcbnew.F_Cu, pcbnew.B_Cu


def P(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


# ref: (x, y, вивід, (dx, dy)) - центр деталі й куди від центра дивиться вивід; для THT - (x, y, кут)
SMD, THT = {}, {}


def channel(n, U, uy):
    ux = 68.0
    ys = uy - 0.6                                         # лінія датчик -> сумувальна точка (вивід 2)
    SMD.update({
        U: (ux, uy, "1", (1, -1)),
        f"C{n}1": (86.3, ys, "1", (1, 0)),
        f"R{n}1": (81.2, ys, "2", (-1, 0)),
        f"D{n}1": (77.6, uy - 4.9, "3", (0, 1)),
        f"R{n}2": (73.0, uy - 4.6, "2", (-1, 0)),
        f"C{n}2": (73.0, uy - 7.8, "2", (-1, 0)),
        f"C{n}5": (65.0, uy - 5.2, "1", (-1, 0)),
        f"R{n}3": (60.4, uy + 0.9, "2", (0, -1)),
        f"C{n}3": (57.4, uy + 0.9, "2", (0, -1)),
        f"R{n}4": (60.4, uy + 6.4, "1", (0, -1)),
    })


channel(2, "U3", 19.0)                                    # праве колесо (GPIO3) - вгорі
channel(1, "U1", 52.0)                                    # ліве колесо (GPIO2) - внизу
SMD.update({
    "D1": (10.6, 57.4, "1", (0, -1)), "D2": (9.6, 50.6, "1", (-1, 0)), "D3": (28.6, 13.0, "1", (0, -1)),
    "R1": (54.4, 5.4, "1", (-1, 0)),
    "R25": (54.6, 15.6, "2", (-1, 0)), "C24": (53.1, 11.4, "1", (0, 1)),
    "R15": (54.0, 47.0, "2", (0, -1)), "C14": (55.0, 23.4, "1", (-1, 0)),
    "R2": (63.4, 33.6, "1", (0, -1)), "R3": (67.0, 33.6, "1", (0, 1)), "C4": (70.6, 33.6, "1", (0, 1)),
})
THT.update({
    "J1": (91.5, 53.5, 90), "J2": (91.5, 20.5, 90), "J3": (10.6, 63.5, 0),
    "MOD1": (12.5, 32.0, 0), "U2": (34.5, 5.5, 0), "MOD2": (39.6, 40.0, 270),
    "C1": (28.6, 7.4, 90), "C2": (59.6, 5.0, 0), "C3": (74.6, 35.0, 0),
    "H1": (4, 4, 0), "H2": (92, 4, 0), "H3": (4, 67, 0), "H4": (92, 67, 0),
})
VIAS = [(83.5, 12.6), (74.0, 23.4), (69.0, 9.4), (56.6, 9.4), (65.6, 5.0), (56.4, 27.0),
        (83.5, 45.6), (74.0, 56.4), (69.0, 42.4), (68.8, 28.6), (80.6, 35.0),
        (46.0, 8.0), (42.6, 36.4), (17.4, 6.0), (24.4, 5.0), (5.4, 60.0)]
# куди не можна ставити переходи: під цими деталями зверху місця для припою немає
NOVIA = [(86, 11, 96, 24), (86, 44, 96, 57), (7, 57, 30, 71), (32.8, 3, 36.2, 25.5), (48, 3, 51.4, 25.5),
         (25, 38.4, 41, 41.6), (25.8, 2.8, 31.4, 8.6), (57.8, 2.2, 63.4, 7.8), (72.8, 32.2, 78.6, 37.8)]
WIDTH = {                                                 # коло: (вузьке біля площадок, основне), мм
    "/VIN": (1.0, 1.5), "/VIN_P": (1.0, 1.5), "/5V_BUCK": (1.0, 1.5), "+5V": (1.0, 1.5),
    "+3V3": (0.8, 1.0), "+3.3VA": (0.6, 0.8), "GND": (0.6, 1.0)}
ORDER = {"/VIN": 0, "/VIN_P": 0, "/5V_BUCK": 1, "+5V": 1, "/CAN_H": 2, "/CAN_L": 3, "GND": 9}
PADSIZE = {"R_1206": (1.5, 1.8), "C_1206": (1.5, 1.8), "C_0805": (1.4, 1.6), "SOT-23": (1.5, 0.8),
           "CP_Radial": (2.1, 2.1), "TerminalBlock": (2.6, 2.6)}
DRILL = {"CP_Radial": 0.9}


def parse(s):
    stack, i, n = [[]], 0, len(s)
    while i < n:
        c = s[i]
        if c == "(":
            stack.append([]); i += 1
        elif c == ")":
            t = stack.pop(); stack[-1].append(t); i += 1
        elif c.isspace():
            i += 1
        elif c == '"':
            j = i + 1
            while s[j] != '"':
                j += 2 if s[j] == "\\" else 1
            stack[-1].append(s[i + 1:j]); i = j + 1
        else:
            j = i
            while not s[j].isspace() and s[j] not in "()":
                j += 1
            stack[-1].append(s[i:j]); i = j
    return stack[0][0]


def child(t, name):
    return next((e for e in t if isinstance(e, list) and e and e[0] == name), None)


def load_netlist():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "n.net")
        subprocess.run([CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", p,
                        os.path.join(PRJ, NAME + ".kicad_sch")], check=True, capture_output=True)
        tree = parse(open(p, encoding="utf-8").read())
    comps, pad_net = {}, {}
    for c in child(tree, "components")[1:]:
        comps[child(c, "ref")[1]] = dict(
            value=child(c, "value")[1], fp=child(c, "footprint")[1],
            path=child(child(c, "sheetpath"), "tstamps")[1] + child(c, "tstamps")[1],
            fields={"Datasheet": (child(c, "datasheet") or ["", ""])[1],
                    "Description": (child(c, "description") or ["", ""])[1]})
    for n in child(tree, "nets")[1:]:
        for e in n:
            if isinstance(e, list) and e[0] == "node":
                pad_net[(child(e, "ref")[1], child(e, "pin")[1])] = child(n, "name")[1]
    return comps, pad_net


def write_project():
    p = os.path.join(PRJ, NAME + ".kicad_pro")
    pro = json.load(open(p, encoding="utf-8"))
    base = dict(name="Default", clearance=CLEAR, track_width=0.8, via_diameter=VIA_D, via_drill=VIA_DRILL,
                microvia_diameter=0.3, microvia_drill=0.1, diff_pair_width=0.8, diff_pair_gap=0.5,
                diff_pair_via_gap=0.5, bus_width=12, wire_width=6, line_style=0,
                pcb_color="rgba(0, 0, 0, 0.000)", schematic_color="rgba(0, 0, 0, 0.000)", priority=2147483647)
    pro["net_settings"] = dict(classes=[base], meta=dict(version=4), net_colors=None,
                               netclass_assignments=None, netclass_patterns=[])
    ds = pro.setdefault("board", {}).setdefault("design_settings", {})
    ds.setdefault("rules", {}).update(
        min_clearance=CLEAR, min_copper_edge_clearance=0.8, min_hole_clearance=0.4, min_hole_to_hole=1.0,
        min_track_width=0.6, min_via_annular_width=0.5, min_via_diameter=2.0, min_through_hole_diameter=0.8,
        min_silk_clearance=0.0, min_text_height=0.75, min_text_thickness=0.12, min_resolved_spokes=1,
        solder_mask_to_copper_clearance=0.0, max_error=0.005)
    ds.setdefault("rule_severities", {}).update(
        lib_footprint_mismatch="ignore",     # площадки навмисно збільшені, мідь зверху прибрана
        silk_edge_clearance="ignore",        # клемники виступають за край плати
        silk_over_copper="ignore", silk_overlap="ignore")
    json.dump(pro, open(p, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    with open(os.path.join(PRJ, NAME + ".kicad_dru"), "w", encoding="utf-8") as f:
        f.write('(version 1)\n(rule "top_antipad"\n\t(layer "F.Cu")\n\t(condition "A.Type == \'Zone\'")\n'
                f'\t(constraint hole_clearance (min {ANTIPAD}mm)))\n'
                '(rule "m3_head"\n\t(condition "A.Type == \'Zone\' && B.Pad_Type == \'NPTH, mechanical\'")\n'
                '\t(constraint hole_clearance (min 1.9mm)))\n')


def orient(fp, pin, d):
    """Повертає деталь так, щоб вивід дивився від центра в бік d."""
    best = None
    for rot in (0, 90, 180, 270):
        fp.SetOrientationDegrees(rot)
        v = fp.FindPadByNumber(pin).GetPosition() - fp.GetPosition()
        s = v.x * d[0] + v.y * d[1]
        if best is None or s > best[0] + 100:
            best = (s, rot)
    fp.SetOrientationDegrees(best[1])


def build():
    comps, pad_net = load_netlist()
    lost = set(comps) ^ (set(SMD) | set(THT))
    if lost:
        raise SystemExit("схема й розміщення не збігаються: " + " ".join(sorted(lost)))
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    board.GetDesignSettings().m_SolderMaskExpansion = mm(0.1)     # запас на зсув плівки маски
    nets = {}

    def net(name):
        if name not in nets:
            nets[name] = pcbnew.NETINFO_ITEM(board, name)
            board.Add(nets[name])
        return nets[name]

    edge = pcbnew.PCB_SHAPE(board)
    edge.SetShape(pcbnew.SHAPE_T_RECT)
    edge.SetStart(P(0, 0)); edge.SetEnd(P(W, H))
    edge.SetLayer(pcbnew.Edge_Cuts); edge.SetWidth(mm(0.2))
    board.Add(edge)
    for ref, c in sorted(comps.items()):
        lib, name = c["fp"].split(":")
        d = os.path.join(PRJ if lib == LIB else FPDIR, lib + ".pretty")
        fp = pcbnew.FootprintLoad(d, name)
        fp.SetReference(ref); fp.SetValue(c["value"])
        fp.SetFPID(pcbnew.LIB_ID(lib, name)); fp.SetPath(pcbnew.KIID_PATH(c["path"]))
        for k, v in c["fields"].items():
            fp.SetField(k, v); fp.GetField(k).SetVisible(False)
        board.Add(fp)
        if ref in SMD:
            x, y, pin, d = SMD[ref]
            fp.SetPosition(P(x, y))
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
            orient(fp, pin, d)
        else:
            x, y, rot = THT[ref]
            fp.SetPosition(P(x, y)); fp.SetOrientationDegrees(rot)
        size = next((v for k, v in PADSIZE.items() if name.startswith(k)), None)
        for pad in fp.Pads():
            if size:
                pad.SetSize(pcbnew.VECTOR2I(mm(size[0]), mm(size[1])))
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                # KiCad тримає вивід на всіх шарах міді; кільце на F.Cu прибирають ці налаштування разом із keepouts()
                # (LSET.AllCuMask() тут не можна: це спільний об'єкт KiCad, AddLayer зіпсував би збереження маски)
                ls = pcbnew.LSET()
                for q in (F, B, pcbnew.B_Mask):
                    ls.AddLayer(q)
                pad.SetLayerSet(ls)
                pad.SetRemoveUnconnected(True); pad.SetKeepTopBottom(False)
                dr = next((v for k, v in DRILL.items() if name.startswith(k)), None)
                if dr:
                    pad.SetDrillSize(pcbnew.VECTOR2I(mm(dr), mm(dr)))
            n = pad_net.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(net(n))
        fp.Reference().SetVisible(False); fp.Value().SetVisible(False)
    for x, y in VIAS:
        via(board, net("GND"), x, y)
    silk(board, comps)
    return board, net


def via(board, n, x, y):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(P(x, y)); v.SetWidth(mm(VIA_D)); v.SetDrill(mm(VIA_DRILL)); v.SetNet(n)
    v.SetFrontTentingMode(pcbnew.TENTING_MODE_NOT_TENTED)     # перехід паяють з обох боків
    v.SetBackTentingMode(pcbnew.TENTING_MODE_NOT_TENTED)
    board.Add(v)
    c = pcbnew.PCB_SHAPE(board)                           # кільце на шовкографії: тут іде дріт
    c.SetShape(pcbnew.SHAPE_T_CIRCLE); c.SetCenter(P(x, y)); c.SetEnd(P(x + 1.45, y))
    c.SetLayer(pcbnew.F_SilkS); c.SetWidth(mm(0.15)); board.Add(c)


def silk(board, comps):
    def t(s, x, y, size=0.9, layer=pcbnew.F_SilkS, rot=0):
        o = pcbnew.PCB_TEXT(board)
        o.SetText(s); o.SetPosition(P(x, y)); o.SetLayer(layer)
        o.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); o.SetTextThickness(mm(max(0.15, size * 0.16)))
        o.SetTextAngleDegrees(rot)
        o.SetMirrored(layer == pcbnew.B_SilkS)
        board.Add(o)

    t("TechBIT axle v1.1", 45, 64.5, 1.4); t("O = WIRE, SOLDER BOTH SIDES", 45, 67.4, 0.9)
    t("J1 LEFT WHEEL", 82.4, 53.6, 0.9, rot=90); t("SIG", 87.6, 53.5); t("GND", 87.6, 48.4)
    t("J2 RIGHT WHEEL", 82.4, 21, 0.9, rot=90); t("SIG", 87.6, 20.5); t("GND", 87.6, 15.4)
    for i, s in enumerate(("12-24V", "GND", "CANL", "CANH")):
        t(s, 10.6 + 5.08 * i, 57.2, 0.8)
    t("LM2596", 12.5, 30, 1.4); t("SET 5.0V FIRST", 12.5, 33, 1.0)
    t("IN+", 7.6, 52.0); t("IN-", 25.2, 53.0); t("OUT+", 8.0, 12.0); t("OUT-", 25.4, 11.4)
    t("U2 ESP32-C3", 42.1, 14); t("USB-C UP", 42.1, 4.6)
    t("5V", 46.9, 5.5, 0.8); t("G2", 46.9, 18.2, 0.8); t("G3", 46.9, 15.7, 0.8)
    t("MOD2 SN65HVD230", 33.2, 44)
    t("3V3", 39.6, 37.6, 0.75); t("H", 26.9, 37.6, 0.75); t("L", 29.4, 37.6, 0.75)
    t("C1 10u", 28.6, 1.6, 0.8); t("+", 30.8, 8.3, 1.0)
    t("C2 10u", 60.9, 1.4, 0.8); t("+", 57.4, 6.6, 1.0)
    t("C3 10u", 75.9, 31.4, 0.8); t("+", 72.4, 36.6, 1.0)
    # підписи SMD знизу: (dx, dy) від центра деталі
    off = {"R1": (0, 1.8), "R2": (-1.8, 0), "R3": (1.8, 0), "C4": (1.8, 0), "D1": (2.4, 0), "D2": (0, -2.2),
           "D3": (2.4, 0), "R25": (0, 1.8), "C24": (1.8, 0), "R15": (-1.8, 0), "C14": (0, 1.8)}
    for n in (1, 2):
        off.update({f"C{n}1": (0, 1.7), f"R{n}1": (0, 1.8), f"D{n}1": (3.0, 0), f"R{n}2": (0, -1.55),
                    f"C{n}2": (0, -1.6), f"C{n}5": (0, -1.8), f"R{n}3": (1.8, 0), f"C{n}3": (-1.7, 0),
                    f"R{n}4": (1.8, 0)})
    off.update({"U1": (0, 3.4), "U3": (0, 3.4)})
    for ref, (dx, dy) in off.items():
        x, y = SMD[ref][:2]
        vert = comps[ref]["fp"].startswith(("Resistor", "Capacitor", "Diode")) and SMD[ref][3][0] == 0
        t(ref, x + dx, y + dy, 0.8, pcbnew.B_SilkS, 90 if vert else 0)


def route(board, net):
    names = sorted({p.GetNetname() for fp in board.GetFootprints() for p in fp.Pads() if p.GetNetname()})
    ids = {n: i for i, n in enumerate(names)}
    L = [f"board {W} {H} {CLEAR + 0.01} 1.0"]

    def circle(x, y, r, n, mask, th):
        k = 24
        pts = " ".join(f"{x + r * math.cos(2 * math.pi * i / k):.4f} {y + r * math.sin(2 * math.pi * i / k):.4f}"
                       for i in range(k))
        L.append(f"shape {n} {mask} {th} {k} {pts}")

    for fp in board.GetFootprints():
        for pad in fp.Pads():
            c = pad.GetPosition()
            x, y = to_mm(c.x) - OX, to_mm(c.y) - OY
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                circle(x, y, 3.2, -1, 5, 2)               # під головку гвинта М3
                continue
            n = ids.get(pad.GetNetname(), -1)
            poly = pcbnew.SHAPE_POLY_SET()
            pad.TransformShapeToPolygon(poly, B, 0, mm(0.02), pcbnew.ERROR_OUTSIDE)
            o = poly.Outline(0)
            pts = [(to_mm(o.CPoint(i).x) - OX, to_mm(o.CPoint(i).y) - OY) for i in range(o.PointCount())]
            tht = pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
            L.append(f"shape {n} 4 {2 if tht else 0} {len(pts)} " + " ".join(f"{a:.4f} {b:.4f}" for a, b in pts))
            if tht:
                circle(x, y, to_mm(pad.GetDrillSize().x) / 2 + ANTIPAD - CLEAR, -1, 1, 2)
    for x, y in VIAS:
        circle(x, y, VIA_D / 2, ids["GND"], 5, 1)
    for a, b, c, d in NOVIA:
        L.append(f"keep 2 {a} {b} {c} {d}")
    for n, i in ids.items():
        a, b = WIDTH.get(n, (0.6, 0.8))
        L.append(f"net {i} {a / 2} {b / 2} {int(n == 'GND')} {ORDER.get(n, 5)}")
    L += ["iters 60", "tidy 1"]
    with tempfile.TemporaryDirectory() as d:
        exe, i, o = (os.path.join(d, q) for q in ("router", "in.txt", "out.txt"))
        subprocess.run(["cc", "-O2", "-o", exe, os.path.join(HERE, "axle_router.c"), "-lm"], check=True)
        open(i, "w").write("\n".join(L) + "\n")
        r = subprocess.run([exe, i, o], check=True, capture_output=True, text=True)
        print(r.stderr.strip().splitlines()[-1])
        res = [x.split() for x in open(o)]
    bad, top = 0, {}
    for r in res:
        name = names[int(r[1])]
        if r[0] in ("fail", "conflict"):
            print("НЕ РОЗВЕДЕНО" if r[0] == "fail" else "КОНФЛІКТ", name); bad += 1
        elif r[0] == "via":
            via(board, net(name), float(r[2]), float(r[3])); top[name] = top.get(name, 0) + 1
        else:
            t = pcbnew.PCB_TRACK(board)
            t.SetLayer(F if r[2] == "0" else B)
            t.SetStart(P(float(r[3]), float(r[4]))); t.SetEnd(P(float(r[5]), float(r[6])))
            t.SetWidth(mm(float(r[7]))); t.SetNet(net(name))
            board.Add(t)
    print("сигнальні переходи:", top or "немає")
    return bad


def keepouts(board):
    """Верхня земля не заходить до отворів: інакше KiCad з'єднав би з нею земляні виводи, а на платі цього немає."""
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() != pcbnew.PAD_ATTRIB_PTH:
                continue
            z = pcbnew.ZONE(board)
            z.SetIsRuleArea(True); z.SetLayer(F); z.SetZoneName("no_top_ring")
            z.SetDoNotAllowZoneFills(True)
            for f in (z.SetDoNotAllowTracks, z.SetDoNotAllowVias, z.SetDoNotAllowPads, z.SetDoNotAllowFootprints):
                f(False)
            c, r = pad.GetPosition(), pad.GetDrillSize().x / 2 + mm(ANTIPAD + 0.02)
            o = z.Outline(); o.NewOutline()
            for i in range(32):
                a = 2 * math.pi * i / 32
                o.Append(int(c.x + r * math.cos(a)), int(c.y + r * math.sin(a)))
            board.Add(z)


def keep_rings(board):
    """Вивід без доріжки KiCad лишив би без кільця й знизу; коротка доріжка всередині площадки його тримає."""
    ends = [q for t in board.GetTracks() if not isinstance(t, pcbnew.PCB_VIA) and t.GetLayer() == B
            for q in (t.GetStart(), t.GetEnd())]
    for fp in board.GetFootprints():
        pads = [p for p in fp.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
        for p in pads:
            c = p.GetPosition()
            twin = next((q.GetPosition() for q in pads if q.GetNumber() == p.GetNumber() and q.GetPosition() != c), None)
            if twin is None and any(p.HitTest(e) for e in ends):
                continue
            t = pcbnew.PCB_TRACK(board)
            t.SetLayer(B); t.SetNet(p.GetNet()); t.SetWidth(mm(1.0 if twin is None else 1.5))
            t.SetStart(c); t.SetEnd(twin or pcbnew.VECTOR2I(c.x + mm(0.2), c.y))
            if twin is None or (c.x, c.y) < (twin.x, twin.y):
                board.Add(t)


def zones(board, net):
    keep_rings(board)
    keepouts(board)
    for layer, clr, name in ((F, 0.6, "GND_top"), (B, 0.6, "GND_bottom")):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer); z.SetNet(net("GND")); z.SetZoneName(name)
        z.SetMinThickness(mm(0.6)); z.SetLocalClearance(mm(clr))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.6)); z.SetThermalReliefSpokeWidth(mm(0.9))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        o = z.Outline(); o.NewOutline()
        for x, y in ((1, 1), (W - 1, 1), (W - 1, H - 1), (1, H - 1)):
            o.Append(mm(OX + x), mm(OY + y))
        board.Add(z)


def check(path):
    """Перевірка під домашнє травлення: боки з'єднують лише дротяні переходи."""
    b = pcbnew.LoadBoard(path)
    err = []
    zf = {z.GetLayer(): z.GetFilledPolysList(z.GetLayer()) for z in b.Zones() if not z.GetIsRuleArea()}
    vias = [t for t in b.GetTracks() if isinstance(t, pcbnew.PCB_VIA)]
    top = [t for t in b.GetTracks() if not isinstance(t, pcbnew.PCB_VIA) and t.GetLayer() == F]
    for fp in b.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                continue
            tag, c, r0 = f"{fp.GetReference()}.{pad.GetNumber()}", pad.GetPosition(), pad.GetDrillSize().x / 2
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and pad.FlashLayer(F):
                err.append(f"{tag}: кільце на верхній міді")
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and not pad.FlashLayer(B):
                err.append(f"{tag}: немає кільця на нижній міді")
            if zf[F].Collide(c, int(r0 + mm(ANTIPAD - 0.05))):
                err.append(f"{tag}: верхня земля ближче {ANTIPAD} мм до отвору")
            for t in top:
                if t.HitTest(c, int(r0 + mm(0.4))):
                    err.append(f"{tag}: верхня доріжка біля отвору")
    for fp in b.GetFootprints():                          # де паяти, там маска відкрита
        for pad in fp.Pads():
            if not pad.IsOnLayer(pcbnew.B_Mask):
                err.append(f"{fp.GetReference()}.{pad.GetNumber()}: маска знизу закрита")
    for v in vias:
        if v.IsTented(pcbnew.F_Mask) or v.IsTented(pcbnew.B_Mask):
            err.append("перехід під маскою")
    for v in vias:                                        # перехід не ховається під корпусом
        c = v.GetPosition()
        for fp in b.GetFootprints():
            if fp.GetReference() in THT and fp.GetReference() != "U2":     # U2 у колодках, між рядами вільно
                yard = fp.GetCourtyard(pcbnew.F_CrtYd)
                if yard.OutlineCount() and yard.Collide(c, int(mm(VIA_D / 2))):
                    err.append(f"перехід {v.GetNetname()} під {fp.GetReference()}")
    for v in vias:                                        # біля переходу має бути місце для паяльника
        for fp in b.GetFootprints():
            for pad in fp.Pads():
                d = math.hypot(*(to_mm(q) for q in (v.GetPosition() - pad.GetPosition())))
                if d < 1.9 and pad.GetNetname() != v.GetNetname():
                    err.append(f"перехід {v.GetNetname()} за {d:.1f} мм від {fp.GetReference()}.{pad.GetNumber()}")
    # земля низу: кожен шматок полігона й кожна земляна площадка мають дійти до переходу лише по B.Cu
    gnd = [("via", v.GetPosition()) for v in vias if v.GetNetname() == "GND"]
    gnd += [(f"{fp.GetReference()}.{p.GetNumber()}", p.GetPosition()) for fp in b.GetFootprints()
            for p in fp.Pads() if p.GetNetname() == "GND"]
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            a = parent[a]
        return a

    items = [(n + f"@{q.x},{q.y}", q) for n, q in gnd]
    shapes = []
    for i in range(zf[B].OutlineCount()):
        one = pcbnew.SHAPE_POLY_SET(); one.AddPolygon(zf[B].CPolygon(i)); shapes.append((f"poly{i}", one))
    for i, t in enumerate(b.GetTracks()):
        if not isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() == "GND" and t.GetLayer() == B:
            one = pcbnew.SHAPE_POLY_SET()
            t.TransformShapeToPolygon(one, B, 0, mm(0.02), pcbnew.ERROR_INSIDE); shapes.append((f"trk{i}", one))
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetNetname() == "GND":
                one = pcbnew.SHAPE_POLY_SET()
                p.TransformShapeToPolygon(one, B, 0, mm(0.02), pcbnew.ERROR_INSIDE)
                q = p.GetPosition(); shapes.append((f"{fp.GetReference()}.{p.GetNumber()}@{q.x},{q.y}", one))
    for v in vias:
        if v.GetNetname() == "GND":
            one = pcbnew.SHAPE_POLY_SET(); q = v.GetPosition()
            v.TransformShapeToPolygon(one, B, 0, mm(0.02), pcbnew.ERROR_INSIDE); shapes.append((f"via@{q.x},{q.y}", one))
    for i, (a, pa) in enumerate(shapes):
        for c, pc in shapes[i + 1:]:
            if find(a) != find(c) and pa.BBox().Intersects(pc.BBox()):
                x = pcbnew.SHAPE_POLY_SET(pa); x.BooleanIntersection(pc)
                if x.OutlineCount():
                    parent[find(a)] = find(c)
    good = {find(n) for n, _ in items if n.startswith("via")}
    err += [f"{n}: земля не доходить до переходу по нижній міді" for n, _ in items if find(n) not in good]
    if zf[F].OutlineCount() != 1:
        err.append(f"верхня земля з {zf[F].OutlineCount()} шматків")
    holes = {}
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetDrillSize().x:
                d = round(to_mm(p.GetDrillSize().x), 2); holes[d] = holes.get(d, 0) + 1
    holes[VIA_DRILL] = holes.get(VIA_DRILL, 0) + len(vias)
    print("переходів:", len(vias), "| отвори:", dict(sorted(holes.items())),
          "| шматків землі знизу:", zf[B].OutlineCount(), "| груп землі знизу:", len(good))
    print("\n".join(err) if err else "перевірка під домашнє травлення: OK")
    return len(err)


def main():
    write_project()
    board, net = build()
    bad = route(board, net)
    zones(board, net)
    path = os.path.join(PRJ, NAME + ".kicad_pcb")
    pro = open(os.path.join(PRJ, NAME + ".kicad_pro"), encoding="utf-8").read()
    pcbnew.SaveBoard(path, board)
    board = pcbnew.LoadBoard(path)                        # тепер діють правила з .kicad_dru
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(path, board)
    open(os.path.join(PRJ, NAME + ".kicad_pro"), "w", encoding="utf-8").write(pro)
    print("saved", path)
    bad += check(path)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
