#!/usr/bin/env python3
"""Генератор плати осьового модуля v1.1 (KiCad 10): 50 x 52,5 мм, 2 шари, домашнє травлення.

  PY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9
  $PY hardware/v1.1/scripts/gen_axle_amp_pcb.py

Правила плати (отвори без металізації):
  - усі виводи паяються лише знизу (B.Cu); на F.Cu довкола отворів міді немає;
  - F.Cu - земляний екран, із B.Cu його з'єднують дротяні переходи: шматок дроту, пайка з двох боків;
  - переходи не ставимо під клемниками, бо вони лежать на платі; під модулями можна, вони стоять вище.

J3 (зверху) і J4 (знизу) - та сама шина CAN і живлення наскрізь. На обох краях зліва направо йде CANL, CANH, GND, +12-24V,
тому кабель між платами прямий.

Деталі лише ті, що на v1, крім MCP6022 і LM2596. Резистори з виводами лежать зверху під піднятими модулями й працюють
містками над чужими доріжками, SMD стоять знизу. Тому розмір плати визначають модулі й клемники. Розкладку зроблено
вручну, потім уточнено перебором, де кожен варіант оцінював трасувальник.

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
W, H = 50.0, 52.5
OX, OY = 80.0, 80.0
CLEAR = 0.4            # мінімальний зазор між доріжками
ANTIPAD = 0.9          # від краю отвору до міді F.Cu: запас на зсув боків
VIA_D, VIA_DRILL = 2.0, 0.8
mm, to_mm = pcbnew.FromMM, pcbnew.ToMM
F, B = pcbnew.F_Cu, pcbnew.B_Cu


def P(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


# ref: (x, y, кут)
SMD = {
    "C11": (8.8, 3, 0), "C12": (5.3, 17.7, 0), "C13": (19.2, 20.5, 270), "C14": (15.1, 39.9, 270),
    "C15": (4.7, 26.4, 180), "C21": (41.9, 13.2, 270), "C22": (29.1, 14.8, 180), "C23": (34.4, 21.9, 270),
    "C24": (12.2, 39.4, 270), "C25": (24.5, 24.9, 90), "D11": (6.6, 20.5, 180), "D21": (25.4, 20.8, 0),
    "R12": (8.6, 15, 270), "R22": (26, 15.4, 270), "U1": (12.5, 18.9, 270), "U3": (30.1, 20, 270),
}
# вивідні резистори й електроліт стоять зверху; резистори лежать під піднятими модулями
AXIAL = {
    "C3": (15.8, 9.1, 90), "R2": (22, 22.7, 90), "R3": (19.2, 11.3, 0), "R11": (11.7, 6.1, 270),
    "R13": (16.1, 24, 180), "R14": (19.2, 24.3, 90), "R15": (9.6, 31.8, 0), "R16": (16.5, 20.5, 90),
    "R21": (41.9, 16.9, 180), "R23": (28.4, 33.2, 90), "R24": (31.2, 25.4, 270), "R25": (25.6, 28.7, 180),
    "R26": (34.1, 25.7, 270),
}
THT = {
    "MOD1": (25.0, 22.25, 90), "U2": (3.0, 50.6, 90), "MOD2": (24.7, 40.5, 90),
    "J1": (4.5, 2.9, 270), "J2": (45.5, 8.0, 90), "J3": (37.2, 4.5, 180), "J4": (27.6, 48.0, 0),
}
# куди не можна ставити переходи: клемники лежать просто на платі
NOVIA = [(0, 0, 10.9, 11.7), (39.1, 0, W, 11.7), (18.2, 0, 41.0, 10.9), (23.9, 41.6, 46.6, H)]
WIDTH = {                                                 # коло: (вузьке біля площадок, основне), мм
    "/VIN": (0.8, 1.2), "+5V": (0.8, 0.8),
    "+3V3": (0.6, 0.8), "GND": (0.6, 0.8)}
ORDER = {"/VIN": 0, "+5V": 0, "/SUM_L": 1, "/SUM_R": 1, "/CAN_H": 4, "/CAN_L": 4,
         "/CAN_RX": 4, "/CAN_TX": 4, "+3V3": 6, "GND": 9}
PADSIZE = {"R_1206": (1.5, 1.8), "C_1206": (1.5, 1.8), "C_0805": (1.4, 1.6), "SOT-23": (1.5, 0.8),
           "R_Axial": (2.2, 2.2), "CP_Radial": (2.1, 2.1), "TerminalBlock": (2.6, 2.6)}
DRILL = {"R_Axial": 0.9, "CP_Radial": 0.9}               # як на v1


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
        silk_edge_clearance="ignore",        # клемники й USB виступають за край плати
        silk_over_copper="ignore", silk_overlap="ignore",
        courtyards_overlap="ignore",         # модулі стоять впритул, резистори лежать під ними; корпуси перевіряє check()
        pth_inside_courtyard="ignore", npth_inside_courtyard="ignore")
    json.dump(pro, open(p, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    with open(os.path.join(PRJ, NAME + ".kicad_dru"), "w", encoding="utf-8") as f:
        f.write('(version 1)\n(rule "top_antipad"\n\t(layer "F.Cu")\n\t(condition "A.Type == \'Zone\'")\n'
                f'\t(constraint hole_clearance (min {ANTIPAD}mm)))\n'
                )


def build():
    comps, pad_net = load_netlist()
    lost = set(comps) ^ (set(SMD) | set(AXIAL) | set(THT))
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
            x, y, rot = SMD[ref]
            fp.SetPosition(P(x, y))
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
            fp.SetOrientationDegrees(rot)
        else:
            x, y, rot = {**AXIAL, **THT}[ref]
            fp.SetPosition(P(x, y)); fp.SetOrientationDegrees(rot)
        size = next((v for k, v in PADSIZE.items() if name.startswith(k)), None)
        hole = next((v for k, v in DRILL.items() if name.startswith(k)), None)
        for pad in fp.Pads():
            if size:
                pad.SetSize(pcbnew.VECTOR2I(mm(size[0]), mm(size[1])))
            if hole:
                pad.SetDrillSize(pcbnew.VECTOR2I(mm(hole), mm(hole)))
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                # KiCad тримає вивід на всіх шарах міді; кільце на F.Cu прибирають ці налаштування разом із keepouts()
                # (LSET.AllCuMask() тут не можна: це спільний об'єкт KiCad, AddLayer зіпсував би збереження маски)
                ls = pcbnew.LSET()
                for q in (F, B, pcbnew.B_Mask):
                    ls.AddLayer(q)
                pad.SetLayerSet(ls)
                pad.SetRemoveUnconnected(True); pad.SetKeepTopBottom(False)
            n = pad_net.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(net(n))
        fp.Reference().SetVisible(False); fp.Value().SetVisible(False)
    silk(board, comps)
    return board, net


def via(board, n, x, y):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(P(x, y)); v.SetWidth(mm(VIA_D)); v.SetDrill(mm(VIA_DRILL)); v.SetNet(n)
    v.SetFrontTentingMode(pcbnew.TENTING_MODE_NOT_TENTED)     # перехід паяють з обох боків
    v.SetBackTentingMode(pcbnew.TENTING_MODE_NOT_TENTED)
    board.Add(v)
    c = pcbnew.PCB_SHAPE(board)                           # кільце на шовкографії: тут іде дріт
    c.SetShape(pcbnew.SHAPE_T_CIRCLE); c.SetCenter(P(x, y)); c.SetEnd(P(x + 1.3, y))
    c.SetLayer(pcbnew.F_SilkS); c.SetWidth(mm(0.15)); board.Add(c)


def silk(board, comps):
    def t(s, x, y, size=0.9, layer=pcbnew.F_SilkS, rot=0):
        o = pcbnew.PCB_TEXT(board)
        o.SetText(s); o.SetPosition(P(x, y)); o.SetLayer(layer)
        o.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); o.SetTextThickness(mm(max(0.15, size * 0.16)))
        o.SetTextAngleDegrees(rot)
        o.SetMirrored(layer == pcbnew.B_SilkS)
        board.Add(o)

    t("TechBIT", 42.6, 20.4, 1.3); t("axle v1.1", 42.6, 22.4, 1.3); t("LM2596", 42.6, 24.8, 1.1); t("SET 5.0V!", 42.6, 26.6, 1.0)
    t("O = SOLDER BOTH SIDES", 12.6, 44.2, 0.9)
    t("IN+", 45.4, 28.6); t("IN-", 45.4, 16.4); t("OUT+", 5.2, 28.3); t("OUT-", 3.6, 16.6)
    t("S", 10.9, 2.9); t("J1 LEFT", 5.2, 5.5); t("L H G + >", 15.8, 1.8, 0.8)
    t("J2 RIGHT", 45.0, 5.5); t("BUS", 29.6, 8.2); t("BUS", 35.2, 44.0)
    t("<LHG+", 47.8, 46.4, 0.75); t("12-24V", 47.5, 48.2, 0.75)
    t("U2 ESP32-C3", 10.0, 47.0); t("<USB-C", 4.2, 42.2)
    t("C3", 18.3, 4.5, 0.8)
    for ref in AXIAL:                                     # номер і номінал там, де ляже резистор
        if ref[0] == "R":
            q = [p.GetPosition() for p in board.FindFootprintByReference(ref).Pads()]
            t(f"{ref} {comps[ref]['value']}", sum(to_mm(v.x) for v in q) / 2 - OX, sum(to_mm(v.y) for v in q) / 2 - OY, 0.8,
              rot=0 if q[0].y == q[1].y else 90)
    t("5V", 2.6, 37.1, 0.8); t("3V3", 9.4, 37.1, 0.75); t("G3", 13.16, 37.1, 0.8); t("G2", 15.7, 37.1, 0.8)
    t("CAN", 34.4, 37.2, 1.0); t("3V3", 25.4, 38.4, 0.75); t("H", 37.4, 38.4, 0.75)
    box = []
    for i, q in enumerate("LHG+"):                        # контакти шини, підписи знизу
        for u, v in ((THT["J3"][0] - 15.24 + 5.08 * i, 6.9), (THT["J4"][0] + 5.08 * i, 45.5)):
            t(q, u, v, 1.1, pcbnew.B_SilkS); box.append([OX + u - 0.6, OY + v - 0.6, OX + u + 0.6, OY + v + 0.6])
    for q, u, v in (("S", 2.1, 2.9), ("G", 2.1, 8.0), ("S", 47.9, 8.0), ("G", 47.9, 2.9)):
        t(q, u, v, 1.0, pcbnew.B_SilkS)
    # підписи SMD знизу: перше вільне місце поруч, а як немає - посередині деталі, впоперек
    for fp in board.GetFootprints():
        for p in fp.Pads():
            b = p.GetBoundingBox()
            box.append([to_mm(q) for q in (b.GetLeft(), b.GetTop(), b.GetRight(), b.GetBottom())])
    for ref in sorted(SMD, key=lambda q: (q[0] == "C", q)):
        fp = board.FindFootprintByReference(ref)
        xs = [to_mm(p.GetPosition().x) - OX for p in fp.Pads()]; ys = [to_mm(p.GetPosition().y) - OY for p in fp.Pads()]
        x, y = SMD[ref][:2]
        flat = max(xs) - min(xs) >= max(ys) - min(ys)
        wt = 0.72 * len(ref)
        dy, dx = (max(ys) - min(ys)) / 2 + 1.55, (max(xs) - min(xs)) / 2 + 1.55
        opts = [(0, dy, 0), (0, -dy, 0), (dx, 0, 90), (-dx, 0, 90), (0, 0, 90 if flat else 0)]
        for ox, oy, rot in opts:
            hw, hh = (wt / 2, 0.45) if not rot else (0.45, wt / 2)
            b = [OX + x + ox - hw, OY + y + oy - hh, OX + x + ox + hw, OY + y + oy + hh]
            inside = b[0] > OX + 0.3 and b[1] > OY + 0.3 and b[2] < OX + W - 0.3 and b[3] < OY + H - 0.3
            if inside and not any(b[0] < q[2] and q[0] < b[2] and b[1] < q[3] and q[1] < b[3] for q in box):
                break
        box.append(b)
        t(ref, x + ox, y + oy, 0.8, pcbnew.B_SilkS, rot)


def under(board):
    """Прямокутники під резисторами й електролітом: вони лежать на платі, дротяний перехід там не запаяти."""
    out = []
    for fp in board.GetFootprints():
        if fp.GetReference() in AXIAL:
            q = [d.GetBoundingBox() for d in fp.GraphicalItems() if d.GetLayer() == pcbnew.F_Fab and d.GetClass() == "PCB_SHAPE"]
            out.append((to_mm(min(b.GetLeft() for b in q)) - OX - 1, to_mm(min(b.GetTop() for b in q)) - OY - 1,
                        to_mm(max(b.GetRight() for b in q)) - OX + 1, to_mm(max(b.GetBottom() for b in q)) - OY + 1))
    return [tuple(round(v, 3) for v in b) for b in out]


def route(board, net):
    names = sorted({p.GetNetname() for fp in board.GetFootprints() for p in fp.Pads() if p.GetNetname()})
    ids = {n: i for i, n in enumerate(names)}
    L = [f"board {W} {H} {CLEAR + 0.01} 0.8", "cost 220 25 1.3"]

    def circle(x, y, r, n, mask, th):
        k = 24
        pts = " ".join(f"{x + r * math.cos(2 * math.pi * i / k):.4f} {y + r * math.sin(2 * math.pi * i / k):.4f}"
                       for i in range(k))
        L.append(f"shape {n} {mask} {th} {k} {pts}")

    for fp in board.GetFootprints():
        for pad in fp.Pads():
            c = pad.GetPosition()
            x, y = to_mm(c.x) - OX, to_mm(c.y) - OY
            n = ids.get(pad.GetNetname(), -1)
            poly = pcbnew.SHAPE_POLY_SET()
            pad.TransformShapeToPolygon(poly, B, 0, mm(0.02), pcbnew.ERROR_OUTSIDE)
            o = poly.Outline(0)
            pts = [(to_mm(o.CPoint(i).x) - OX, to_mm(o.CPoint(i).y) - OY) for i in range(o.PointCount())]
            tht = pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
            L.append(f"shape {n} 4 {2 if tht else 0} {len(pts)} " + " ".join(f"{a:.4f} {b:.4f}" for a, b in pts))
            if tht:
                circle(x, y, to_mm(pad.GetDrillSize().x) / 2 + ANTIPAD - CLEAR, -1, 1, 2)
    for a, b, c, d in NOVIA + under(board):
        L.append(f"keep 2 {a} {b} {c} {d}")
    for n, i in ids.items():
        a, b = WIDTH.get(n, (0.6, 0.6))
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
    print("переходи:", top)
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
    def box(q):
        return tuple(to_mm(f(g(e) for e in q)) for f, g in (
            (min, lambda e: e.GetLeft()), (min, lambda e: e.GetTop()), (max, lambda e: e.GetRight()), (max, lambda e: e.GetBottom())))

    body, feet = {}, []                                   # корпуси: деталі одного боку не впираються одна в одну
    for fp in b.GetFootprints():
        ref, back, lay = fp.GetReference(), fp.IsFlipped(), pcbnew.B_Fab if fp.IsFlipped() else pcbnew.F_Fab
        q = [d.GetBoundingBox() for d in fp.GraphicalItems() if d.GetLayer() == lay and d.GetClass() == "PCB_SHAPE"]
        q += [p.GetBoundingBox() for p in fp.Pads()] if back else []
        body[ref] = (back, *box(q))
        if ref in ("U2", "MOD1"):                         # модуль стоїть вище, на платі лише колодки й ніжки
            for p in fp.Pads():
                x, y = to_mm(p.GetPosition().x), to_mm(p.GetPosition().y); feet.append((ref, x - 1.27, y - 1.27, x + 1.27, y + 1.27))

    def gap(a, c):
        return max(a[0] - c[2], c[0] - a[2], a[1] - c[3], c[1] - a[3])

    refs = sorted(body)
    for i, a in enumerate(refs):
        for c in refs[i + 1:]:
            if body[a][0] != body[c][0] or {a, c} == {"U2", "MOD2"}:   # ESP32 у колодках вищий за модуль CAN
                continue
            low = [r for r in (a, c) if r in AXIAL and r[0] == "R"]
            if low and {a, c} & {"U2", "MOD1"}:
                continue
            d = gap(body[a][1:], body[c][1:])
            if d < (0.3 if body[a][0] else 0.05):
                err.append(f"{a} і {c}: між корпусами {d:.2f} мм")
    for n, *q in feet:
        for ref in AXIAL:
            if gap(q, body[ref][1:]) < 0.05:
                err.append(f"{ref} упирається в колодку або ніжку {n}")
    for v in vias:                                        # що лежить на платі, під тим перехід не запаяти
        x, y = to_mm(v.GetPosition().x), to_mm(v.GetPosition().y)
        for n in ("J1", "J2", "J3", "J4", *AXIAL):
            _, x1, y1, x2, y2 = body[n]
            if x1 - 0.95 < x < x2 + 0.95 and y1 - 0.95 < y < y2 + 0.95:
                err.append(f"перехід {v.GetNetname()} під {n}")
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
