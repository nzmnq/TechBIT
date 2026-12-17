#!/usr/bin/env python3
"""Генератор плати пристрою в прикурювачі TechBIT v2 (KiCad 10), ревізія A.

Запускати інтерпретатором Python із KiCad (потрібен модуль pcbnew), з кореня репозиторію:

  PY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9
  $PY scripts/gen_cab_plug_v2_pcb.py place    # розміщення й ручні траси, перевірка накладень
  $PY scripts/gen_cab_plug_v2_pcb.py route    # усе: розміщення, трасування, полігони, перевірка

Плата 92 x 44 мм, 4 шари:
  F.Cu    мікросхеми й дрібні деталі (над серединою плати стоїть екран: тут усе не вище 3,2 мм)
  In1.Cu  суцільна земля
  In2.Cu  живлення й сигнали
  B.Cu    вхід 9-36 В, іоністори, базер, лоток SIM, тест-пади (бік штекера, до 10 мм)

Трасувальник свій: scripts/cab_router.c, скрипт сам збирає його компілятором cc.
Координати в таблицях - міліметри від лівого верхнього кута плати, вигляд згори.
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

NAME = "cab_plug_v2"
PRJ = os.path.normpath(os.path.join(HERE, "..", "kicad", NAME))
a.PRJ, a.NAME = PRJ, NAME
W, H = 92.0, 44.0
a.W, a.H = W, H
OX, OY = a.OX, a.OY
mm, to_mm, P = a.mm, a.to_mm, a.P
F, B = "F", "B"
CLR = 0.15                       # зазор за правилами плати
PLACE = {}

a.NETCLASSES = {
    "Power": dict(track=0.5, nets=[
        "3V3", "V_SYS", "5V_BUCK", "5V_USB", "MODEM_3V8", "VIN_PROT", "VBUS_SVC", "/modem/VBAT",
        "/power/VIN_F", "/power/VIN_U", "/power/VPLUG", "/power/VPLUG_RAW", "/power/SW_SYS", "/power/SW_USB",
        "/storage/VCAP", "/storage/VCAP_MID", "/storage/CAP_CHG", "/usb_phone/VBUS_PH",
        "/storage/L1_3V3", "/storage/L2_3V3", "/storage/L1_3V8", "/storage/L2_3V8"]),
}

MODEM = (75.5, 24.5)
S3C = (10.9, 27.35)


def put(ref, x, y, rot=0, side=F):
    if ref in PLACE:
        raise SystemExit(f"{ref} placed twice")
    PLACE[ref] = (round(x, 3), round(y, 3), rot % 360, side)


def cluster(ox, oy, turn, items):
    """Група деталей, описана відносно центра мікросхеми; turn = 0 або 180 градусів."""
    k = -1 if turn == 180 else 1
    for ref, dx, dy, rot in items:
        put(ref, ox + k * dx, oy + k * dy, rot + turn)


def buck(ox, oy, turn, u, boot, d, l, rt, rc, cc, cp, rlo, rhi, cin, fb, cout):
    """TPS54360B. Виводи при turn = 0: ліворуч 1 BOOT, 2 VIN, 3 EN, 4 RT; праворуч 8 SW, 7 GND, 6 COMP, 5 FB."""
    cluster(ox, oy, turn, [
        (u, 0, 0, 0), (boot, 0, -3.65, 0),
        (l, 5.2, -8.15, 0), (d, 7.55, -2.6, 0),
        (rc, 5.45, 0.05, 0), (cc, 8.6, 0.05, 0),
        (rlo, 5.45, 1.75, 0), (cp, 8.6, 1.75, 0), (rhi, 5.45, 3.45, 180),
        (rt, -1.3, 3.65, 0),
        (cin[0], -6.25, -1.75, 180), (cin[1], -6.25, 1.65, 180), (fb, -6.25, -4.4, 0),
        (cout[0], 12.2, -10.45, 0), (cout[1], 12.2, -8.0, 0), (cout[2], 12.2, -5.6, 0)])


def buckboost(ox, oy, u, l, ca, rt, rb, ci, co):
    """TPS63020. Ліворуч згори вниз 1 VINA, 2 GND, 3 FB, 4-5 VOUT, 6-7 L2; праворуч знизу вгору 8-9 L1, 10-11 VIN."""
    cluster(ox, oy, 0, [
        (u, 0, 0, 0), (l, 0, 5.25, 180), (ca, -1.2, -3.5, 0),
        (rt, -4.45, -2.85, 0), (rb, -4.45, -1.2, 180),
        (co[0], -5.35, 0.95, 180), (co[1], -5.35, 3.4, 180), (co[2], -5.35, 5.85, 180),
        (ci[0], 4.15, -0.25, 0), (ci[1], 4.75, 1.85, 0)])


def table():
    PLACE.clear()
    for ref, x, y in (("H1", 3.2, 3.2), ("H2", 88.8, 3.2), ("H3", 3.2, 40.8), ("H4", 88.8, 40.8)):
        put(ref, x, y)

    # ================================================= верхній бік
    # ---- USB-C на лівому торці, ключ U4 одразу за ним
    put("J11", 3.7, 11.75, 270)
    put("U4", 15.2, 11.2, 180)
    put("C28", 11.6, 15.4, 0)
    put("D5", 12.0, 6.9, 0)
    put("C27", 17.1, 6.95, 0)
    put("C29", 17.2, 15.4, 0)
    put("R32", 19.4, 9.7, 90)
    put("R36", 9.2, 4.6, 0)
    put("R35", 12.35, 4.6, 0)
    put("R33", 15.5, 4.6, 0)
    put("R34", 18.65, 4.6, 0)
    # дільники входу й іоністорів
    put("R57", 25.2, 20.3, 0)
    put("R58", 28.3, 22.0, 0)
    put("C61", 28.3, 23.7, 0)
    put("C60", 17.65, 1.35, 0)

    # ---- контролер: антенний роз'єм модуля дивиться в лівий торець
    put("U7", S3C[0], S3C[1], 90)
    put("C63", 8.0, 38.2, 0)
    put("C62", 11.4, 38.4, 0)
    put("R61", 14.8, 38.2, 0)
    put("C64", 18.0, 38.2, 0)
    put("R62", 22.4, 18.6, 90)
    put("J1", 8.2, 41.75, 0)
    put("J3", 16.3, 42.1, 90)

    # ---- понижувач телефона: вихід ліворуч, до U4
    buck(35.95, 4.95, 180, "U9", "C50", "D10", "L3", "R46", "R49", "C51", "C52", "R48", "R47",
         ("C43", "C44"), "FB7", ("C53", "C54", "C45"))
    # ---- понижувач системи: вихід праворуч, до TPS63020
    buck(30.4, 29.2, 0, "U1", "C46", "D3", "L1", "R40", "R43", "C47", "C48", "R42", "R41",
         ("C1", "C2"), "FB1", ("C4", "C5", "C49"))
    put("TH1", 25.0, 18.6, 0)
    put("R64", 28.3, 18.6, 0)
    put("C66", 28.3, 20.3, 0)

    # ---- 3,8 В модема згори, 3,3 В під ним
    buckboost(52.85, 4.95, "U3", "L4", "C32", "R30", "R31", ("C30", "C31"), ("C33", "C34", "C35"))
    buckboost(52.85, 17.75, "U2", "L2", "C22", "R20", "R21", ("C20", "C21"), ("C23", "C24", "C25"))

    # ---- модем
    mx, my = MODEM
    put("U14", mx, my)
    put("C80", mx, my - 14.4, 90)
    put("R80", mx, my - 17.0, 90)
    put("C81", mx + 1.5, my - 15.9, 0)
    put("C82", mx + 1.5, my - 18.35, 0)
    put("J14", mx, my - 21.5, 90)
    put("C75", mx + 3.5, my - 14.8, 90)
    put("C74", mx + 4.7, my - 14.8, 90)
    put("C73", mx + 6.15, my - 15.1, 90)
    put("C72", mx + 7.75, my - 15.1, 90)
    put("R84", mx + 9.4, my - 15.1, 90)
    put("C86", mx + 11.0, my - 15.1, 90)
    put("D15", mx + 5.4, my - 18.1, 0)
    put("FB8", mx + 5.2, my - 20.4, 180)
    put("R90", 90.15, 10.6, 90)
    put("R91", 90.15, 13.8, 90)
    # антена GNSS: вивід 90 ліворуч унизу
    put("C83", mx - 10.0, my + 14.4, 270)
    put("J15", 61.0, 40.9, 180)
    put("C84", 64.6, 42.2, 0)
    put("L5", 66.9, 40.4, 0)
    put("C85", 69.9, 40.4, 0)
    put("R83", 69.9, 42.2, 0)
    put("R85", 69.6, 38.65, 0)
    # SIM: захист і резистори під модемом, лоток на нижньому боці
    put("U17", 75.3, 40.9, 90)
    put("R93", 78.4, 40.2, 90)
    put("R94", 80.1, 40.2, 90)
    put("R95", 81.8, 40.2, 90)
    put("C78", 83.5, 40.2, 90)

    # ---- узгодження рівнів і керування модемом
    put("U15", 53.6, 29.4, 180)
    put("C76", 58.6, 34.0, 90)
    put("C77", 48.2, 27.6, 90)
    put("R81", 48.2, 30.68, 90)
    put("R82", 46.4, 30.68, 90)
    put("Q6", 57.0, 37.9, 0)
    put("R86", 53.3, 37.1, 0)
    put("R87", 53.3, 38.8, 0)
    put("Q7", 57.0, 41.7, 0)
    put("R88", 53.3, 40.9, 0)
    put("R89", 53.3, 42.6, 0)
    put("R44", 52.4, 33.6, 0)
    put("R45", 55.6, 33.6, 0)
    put("Q9", 49.4, 37.9, 180)
    put("R51", 49.2, 35.35, 0)
    put("Q5", 49.4, 41.7, 180)
    put("R50", 48.42, 33.4, 0)

    # ---- екран, кнопка, світлодіод, базер
    put("J4", 31.2, 42.24, 90)
    put("SW1", 26.4, 38.4, 90)
    put("D14", 22.2, 34.15, 90)
    put("R65", 22.2, 37.3, 90)
    put("R63", 31.6, 35.2, 0)
    put("C65", 31.6, 36.9, 0)
    put("R37", 34.8, 35.2, 0)
    put("R38", 34.8, 36.9, 0)
    put("C67", 38.1, 35.4, 0)
    put("C68", 38.2, 37.4, 0)
    put("R39", 41.4, 35.2, 0)
    put("R54", 44.5, 35.2, 0)
    put("R55", 38.2, 39.0, 0)
    put("R59", 41.4, 36.9, 0)
    put("R60", 41.4, 38.6, 0)
    put("Q4", 45.0, 38.9, 0)

    # ================================================= нижній бік
    put("C58", 60.6, 22.6, 180, B)
    put("C59", 60.6, 33.3, 180, B)
    put("BZ1", 60.6, 11.6, 90, B)
    put("J13", 75.3, 28.4, 0, B)
    put("C40", 14.0, 24.2, 0, B)
    put("D2", 8.0, 34.4, 0, B)
    put("F1", 17.6, 34.0, 90, B)
    put("D1", 22.3, 33.4, 90, B)
    put("C41", 24.0, 27.6, 90, B)
    put("C26", 19.7, 10.4, 90, B)
    put("D4", 36.5, 14.6, 180, B)
    put("D12", 44.2, 14.6, 0, B)
    put("C55", 44.2, 8.3, 0, B)
    put("D13", 28.8, 14.6, 0, B)
    put("R53", 28.8, 10.5, 0, B)
    put("D11", 36.5, 10.6, 180, B)
    put("D6", 50.8, 5.2, 90, B)
    put("C70", 82.5, 8.7, 0, B)
    put("C71", 82.5, 13.8, 0, B)
    for ref, x, y in (("TP1", 23.0, 3.6), ("TP2", 27.0, 3.6), ("TP3", 31.0, 3.6), ("TP4", 49.0, 10.8),
                      ("TP5", 41.0, 5.0), ("TP6", 45.0, 5.0), ("TP7", 20.5, 17.0),
                      ("TP17", 88.0, 18.0), ("TP18", 88.0, 21.5), ("TP19", 88.0, 25.0), ("TP20", 88.0, 28.5),
                      ("TP21", 88.0, 32.0), ("TP22", 88.0, 35.5)):
        put(ref, x, y, 0, B)


TP_LABEL = {"TP1": "5V", "TP2": "5VU", "TP3": "SYS", "TP4": "CAP", "TP5": "3V3", "TP6": "3V8", "TP7": "GND",
            "TP17": "VB", "TP18": "D+", "TP19": "D-", "TP20": "BT", "TP21": "LOG", "TP22": "1V8"}
SOLID_PADS = {("U1", "7"), ("U1", "9"), ("U9", "7"), ("U9", "9"), ("U2", "15"), ("U3", "15"), ("U4", "21"),
              ("J1", "2"), ("D2", "2"), ("D3", "2"), ("D10", "2")} | \
             {("J11", p) for p in ("A1", "A12", "B1", "B12")} | {("J3", "1"), ("J3", "10"), ("C62", "2"), ("J4", "2"), ("C40", "2")}
MODEM_KEEPOUT = [(-10.9, -9.2, -8.85, -6.8), (1.45, 2.1, 3.55, 4.2)]   # рис. 4 документа SIMCom


# ------------------------------------------------------------------- плата
def build():
    table()
    comps, pad_net = a.load_netlist()
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)
    nets = {}

    def net(name):
        if name not in nets:
            ni = pcbnew.NETINFO_ITEM(board, name)
            board.Add(ni)
            nets[name] = ni
        return nets[name]

    # контур зі скругленими кутами R2
    r = 2.0
    for p, q in (((r, 0), (W - r, 0)), ((W, r), (W, H - r)), ((W - r, H), (r, H)), ((0, H - r), (0, r))):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(P(*p)); s.SetEnd(P(*q)); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1))
        board.Add(s)
    k = r * (1 - math.sqrt(0.5))
    for p, m, q in (((0, r), (k, k), (r, 0)), ((W - r, 0), (W - k, k), (W, r)),
                    ((W, H - r), (W - k, H - k), (W - r, H)), ((r, H), (k, H - k), (0, H - r))):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
        s.SetArcGeometry(P(*p), P(*m), P(*q)); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1))
        board.Add(s)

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
        if side == B:
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(rot)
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


def courtyards(board):
    out = []
    for fp in board.GetFootprints():
        back = fp.GetLayer() == pcbnew.B_Cu
        bb = fp.GetCourtyard(pcbnew.B_CrtYd if back else pcbnew.F_CrtYd).BBox()
        if bb.GetWidth():
            out.append((fp.GetReference(), B if back else F, to_mm(bb.GetLeft()) - OX, to_mm(bb.GetTop()) - OY,
                        to_mm(bb.GetRight()) - OX, to_mm(bb.GetBottom()) - OY))
    return out


def verify_layout(board):
    """Накладення корпусів на кожному боці та наскрізних виводів на деталі іншого боку."""
    err = []
    boxes = courtyards(board)
    for i, (r1, s1, ax, ay, bx, by) in enumerate(boxes):
        for r2, s2, cx, cy, dx, dy in boxes[i + 1:]:
            both = r1.startswith("H") or r2.startswith("H")
            if (s1 == s2 or both) and ax < dx - 0.01 and cx < bx - 0.01 and ay < dy - 0.01 and cy < by - 0.01:
                err.append(f"courtyard: {r1} <-> {r2} "
                           f"({min(bx, dx) - max(ax, cx):.2f} x {min(by, dy) - max(ay, cy):.2f})")
    side = {r: s for r, s, *_ in boxes}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        for p in fp.Pads():
            if p.GetAttribute() not in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) or ref.startswith("U"):
                continue
            x, y = to_mm(p.GetPosition().x) - OX, to_mm(p.GetPosition().y) - OY
            rr = to_mm(max(p.GetSize().x, p.GetSize().y)) / 2
            for r2, s2, cx, cy, dx, dy in boxes:
                if r2 != ref and s2 != side.get(ref) and not r2.startswith("H") and \
                        cx - rr < x < dx + rr and cy - rr < y < dy + rr:
                    err.append(f"through pin {ref}.{p.GetNumber()} under {r2}")
    for ref, s, xa, ya, xb, yb in boxes:
        if ref not in ("J11",) and not ref.startswith("H") and (xa < 0.2 or ya < 0.2 or xb > W - 0.2 or yb > H - 0.2):
            err.append(f"{ref} too close to the edge ({xa:.2f} {ya:.2f} {xb:.2f} {yb:.2f})")
    return err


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


def preroute_buck(c, u, sw, boot, fb, cb, d, l, rlo, rhi):
    """SW, BOOT і FB понижувача: коротко, лише F.Cu, без переходів."""
    p8, p1, p5 = c.xy(u, 8), c.xy(u, 1), c.xy(u, 5)
    cb1, cb2, d1, l1 = c.xy(cb, 1), c.xy(cb, 2), c.xy(d, 1), c.xy(l, 1)
    c.track(sw, [p8, (p8[0], l1[1])], 1.2)
    c.track(sw, [(p8[0], d1[1]), d1], 1.2)
    c.track(sw, [cb2, (p8[0], cb2[1])], 0.5)
    c.track(boot, [p1, (p1[0], cb1[1]), cb1], 0.4)
    lo, hi = c.xy(rlo, 1), c.xy(rhi, 2)
    c.track(fb, [p5, (lo[0], p5[1]), lo, hi], 0.25)


def preroute_bb(c, u, l, n1, n2):
    """Дросель TPS63020: два широкі короткі відрізки під мікросхемою."""
    for pins, pad, name, s in (((9, 8), 1, n1, 1), ((6, 7), 2, n2, -1)):
        pa, pb, pl = c.xy(u, pins[0]), c.xy(u, pins[1]), c.xy(l, pad)
        c.track(name, [pa, pb], 0.3)
        c.track(name, [pb, (pl[0], pb[1] + 0.75), pl], 0.45)


def preroute_rf(c):
    """LTE: вивід 60 -> C80 -> R80 -> J14. GNSS: вивід 90 -> C83 -> J15. Ширина під 50 Ом над In1."""
    mx, my = MODEM
    w = 0.35
    c.track("/modem/RF_ANT", [c.xy("U14", 60), c.xy("C80", 1)], w)
    c.track("Net-(C80-Pad2)", [c.xy("C80", 2), c.xy("R80", 1)], w)
    y = c.xy("C81", 1)[1]
    c.track("Net-(C80-Pad2)", [(mx, y), c.xy("C81", 1)], w)
    c.track("Net-(J14-In)", [c.xy("R80", 2), c.xy("J14", 1)], w)
    y = c.xy("C82", 1)[1]
    c.track("Net-(J14-In)", [(mx, y), c.xy("C82", 1)], w)
    for x, y in ((mx - 1.4, 9.2), (mx - 1.4, 7.4), (mx - 1.4, 5.6), (mx - 3.0, 3.0), (mx + 3.0, 3.0)):
        c.via("GND", x, y)
    gx, gy = c.xy("C81", 2)
    c.via("GND", gx + 0.2, gy - 1.35)
    c.track("GND", [(gx, gy), (gx + 0.2, gy - 1.35), c.xy("C82", 2)], 0.25)
    p90, c1, c2, j = c.xy("U14", 90), c.xy("C83", 1), c.xy("C83", 2), c.xy("J15", 1)
    c.track("/modem/GNSS_ANT", [p90, c1], w)
    l1, c84 = c.xy("L5", 1), c.xy("C84", 1)
    c.track("/modem/GNSS_RF", [c2, (c2[0], l1[1]), (c2[0] - 0.5, j[1]), j], w)
    c.track("/modem/GNSS_RF", [(c2[0], l1[1]), l1], 0.25)
    c.track("/modem/GNSS_RF", [c84, (c84[0], j[1])], 0.25)


def preroute(c):
    preroute_buck(c, "U1", "/power/SW_SYS", "Net-(U1-BOOT)", "/power/FB_SYS", "C46", "D3", "L1", "R42", "R41")
    preroute_buck(c, "U9", "/power/SW_USB", "Net-(U9-BOOT)", "/power/FB_USB", "C50", "D10", "L3", "R48", "R47")
    preroute_bb(c, "U2", "L2", "/storage/L1_3V3", "/storage/L2_3V3")
    preroute_bb(c, "U3", "L4", "/storage/L1_3V8", "/storage/L2_3V8")
    preroute_rf(c)
    # VIN_PROT знизу нагору: шість отворів біля FB1, звідси живляться обидва понижувачі (до 2,6 А від 9 В)
    for x in (22.6, 23.4, 24.2):
        for y in (21.9, 22.7):
            c.via("VIN_PROT", x, y)
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        for y in (21.9, 22.7):
            c.track("VIN_PROT", [(22.6, y), (24.2, y)], 0.8, layer)
        c.track("VIN_PROT", [(23.4, 21.9), (23.4, 22.7)], 0.8, layer)
    c.track("VIN_PROT", [(22.6, 22.7), c.xy("FB1", 1)], 0.8)
    # далі по In2 широкою смугою до FB7 (до 2 А)
    for x in (42.4, 43.2, 44.0):
        for y in (10.9, 11.7):
            c.via("VIN_PROT", x, y)
    c.track("VIN_PROT", [(22.6, 22.3), (24.4, 22.3), (35.4, 11.3), (44.0, 11.3)], 2.2, pcbnew.In2_Cu)
    c.track("VIN_PROT", [(42.4, 11.3), (44.0, 11.3)], 1.2)
    c.track("VIN_PROT", [(43.2, 11.3), c.xy("FB7", 1)], 1.2)
    # MODEM_3V8 (2 А): вихідні конденсатори U3 -> шість отворів -> In2
    m = "MODEM_3V8"
    c.track(m, [c.xy("C33", 1), c.xy("C34", 1), c.xy("C35", 1), (c.xy("C35", 1)[0], 12.9)], 1.2)
    for x in (47.6, 48.4, 49.2):
        for y in (12.5, 13.3):
            c.via(m, x, y)
    for layer in (pcbnew.F_Cu, pcbnew.In2_Cu):
        c.track(m, [(47.6, 12.9), (49.2, 12.9)], 1.3, layer)
    for x in (82.9, 83.7, 84.5):
        for y in (3.3, 4.1):
            c.via(m, x, y)
    c.track(m, [c.xy("FB8", 1), (82.9, 3.7), (84.5, 3.7)], 1.2)
    # In2: між виводами базера, далі під лінією антени LTE між її земляними отворами (між ними суцільна земля In1)
    c.track(m, [(48.4, 12.9), (54.5, 12.9), (59.6, 7.8), (64.0, 7.8), (67.5, 4.3), (82.3, 4.3), (82.9, 3.7), (84.5, 3.7)],
            1.5, pcbnew.In2_Cu)
    # 5V_USB (3 А): від вихідних конденсаторів униз до C26, звідти нагору до U4
    u = "5V_USB"
    for x in (22.4, 23.2, 24.0):
        for y in (7.4, 8.2):
            c.via(u, x, y)
    for x in (18.1, 18.9):
        for y in (12.0, 12.8, 13.6):
            c.via(u, x, y)
    c.track(u, [(22.4, 7.8), (24.0, 7.8), (24.0, c.xy("C45", 1)[1]), c.xy("C45", 1)], 1.2)
    c.track(u, [c.xy("C45", 1), c.xy("C54", 1), c.xy("C53", 1)], 1.2)
    c.track(u, [(22.4, 7.8), (24.0, 7.8)], 1.4, pcbnew.B_Cu)
    c.track(u, [(23.2, 7.8), (23.2, 11.4), c.xy("C26", 1)], 1.6, pcbnew.B_Cu)
    c.track(u, [c.xy("C26", 1), (18.5, 13.5), (18.5, 12.0)], 1.4, pcbnew.B_Cu)
    for pin in (2, 3):
        x, y = c.xy("U4", pin)
        c.track(u, [(x, y), (18.1, y)], 0.25)
    c.track(u, [(18.5, 12.0), (18.5, 13.6)], 1.2)
    # V_SYS: катоди D4, D12 і D11 сходяться між діодами
    v = "V_SYS"
    c.track(v, [c.xy("D4", 1), c.xy("D12", 1)], 1.8, pcbnew.B_Cu)
    c.track(v, [c.xy("D11", 1), (40.3, c.xy("D11", 1)[1]), (40.3, 14.6)], 1.4, pcbnew.B_Cu)


# ------------------------------------------------------------ трасувальник
LAYERS = (pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu)
# коло: (пів ширини біля площадок, пів ширини далі), мм
WIDE = {n: (0.15, 0.40) for n in ("VIN_PROT", "/power/VPLUG", "/power/VPLUG_RAW", "/power/VIN_F", "/power/VIN_U",
                                  "5V_USB", "/usb_phone/VBUS_PH", "5V_BUCK", "V_SYS", "/storage/VCAP",
                                  "MODEM_3V8", "/modem/VBAT", "/storage/VCAP_MID")}
WIDE["3V3"] = (0.15, 0.40)
WIDE.update({n: (0.15, 0.25) for n in ("/storage/CAP_CHG", "Net-(Q5-D)", "VBUS_SVC", "/modem/GNSS_1V8",
                                       "/modem/VDD_1V8")})
FIRST = ["/power/COMP_SYS", "/power/COMP_USB", "/storage/FB_3V3", "/storage/FB_3V8", "/usb_phone/CC1",
         "/usb_phone/CC2", "/usb_phone/DCP", "/storage/VINA_3V3", "/storage/VINA_3V8"]


def polygon(item, layer):
    ps = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(ps, layer, 0, mm(0.005), pcbnew.ERROR_OUTSIDE)
    o = ps.Outline(0)
    return [(to_mm(o.CPoint(i).x) - OX, to_mm(o.CPoint(i).y) - OY) for i in range(o.PointCount())]


def export_router(board, path, iters):
    ids = {}

    def nid(name):
        return ids.setdefault(name, len(ids))

    lines = [f"board {W} {H} {CLR + 0.01} 0.5", f"iters {iters}"]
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
        lines.append(f"keep 1 {MODEM[0] + x1 - .2} {MODEM[1] + y1 - .2} {MODEM[0] + x2 + .2} {MODEM[1] + y2 + .2}")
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
                self.keep.append(z.GetBoundingBox())
        for x1, y1, x2, y2 in MODEM_KEEPOUT:
            bb = pcbnew.BOX2I(P(MODEM[0] + x1, MODEM[1] + y1), pcbnew.VECTOR2I(mm(x2 - x1), mm(y2 - y1)))
            self.keep.append(bb)
        for t in board.GetTracks():
            self.add(t)

    def add(self, t):
        self.tracks.append((t, t.GetBoundingBox()))
        if isinstance(t, pcbnew.PCB_VIA):
            self.holes.append((t.GetPosition(), t.GetDrillValue() / 2))

    def free(self, shape, box, net, layers, clr=CLR + 0.01, via=False):
        big = pcbnew.BOX2I(box.GetPosition(), box.GetSize())
        big.Inflate(mm(clr + 0.1))
        for k in self.keep:
            if k.Intersects(big):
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
        if not (0.8 < x < W - 0.8 and 0.8 < y < H - 0.8) or \
                min(x, W - x) + min(y, H - y) < 2.6:                    # кути скруглені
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
    need = {"5V_USB": 5, "/usb_phone/VBUS_PH": 5, "VIN_PROT": 5, "5V_BUCK": 4, "V_SYS": 4, "MODEM_3V8": 4, "3V3": 2}
    for v in vias:
        net = v.GetNetname()
        x, y = to_mm(v.GetPosition().x) - OX, to_mm(v.GetPosition().y) - OY
        layers = {t.GetLayer() for t in board.GetTracks() if not isinstance(t, pcbnew.PCB_VIA) and
                  t.GetNetname() == net and v.GetPosition() in (t.GetStart(), t.GetEnd())}
        if v.IsLocked():                                        # групу переходів поставлено вручну
            continue
        got, want = 1, need.get(net, 3)
        for r in (0.65, 0.8, 1.0, 1.25, 1.5, 1.8):
            for k in range(24):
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


def power_pours(board, grow=0.8):
    """Навколо силових доріжок і площадок - полігон того самого кола: мідь займає все вільне місце поруч."""
    prio = 10
    for net in sorted(n for n, (_, k) in WIDE.items() if k >= 0.4):
        for layer in LAYERS:
            ps = pcbnew.SHAPE_POLY_SET()
            for t in board.GetTracks():
                if t.GetNetname() == net and t.IsOnLayer(layer):
                    t.TransformShapeToPolygon(ps, layer, mm(grow), mm(0.02), pcbnew.ERROR_INSIDE)
            for fp in board.GetFootprints():
                for p in fp.Pads():
                    if p.GetNetname() == net and p.IsOnLayer(layer) and p.GetSize().x > mm(0.9) and p.GetSize().y > mm(0.9):
                        p.TransformShapeToPolygon(ps, layer, mm(grow * 0.6), mm(0.02), pcbnew.ERROR_INSIDE)
            ps.Simplify()
            for i in range(ps.OutlineCount()):
                o = ps.Outline(i)
                pts = pcbnew.VECTOR_VECTOR2I()
                for k in range(o.PointCount()):
                    v = o.CPoint(k)
                    pts.append(pcbnew.VECTOR2I(min(max(v.x, mm(OX + 0.55)), mm(OX + W - 0.55)),
                                               min(max(v.y, mm(OY + 0.55)), mm(OY + H - 0.55))))
                prio += 1
                zone(board, net, layer, pts, prio, f"{net.split('/')[-1]}_{board.GetLayerName(layer)}_{i}", solid=True)


def ground(board):
    e = 0.55
    for layer, name in ((pcbnew.F_Cu, "F"), (pcbnew.In1_Cu, "In1"), (pcbnew.In2_Cu, "In2"), (pcbnew.B_Cu, "B")):
        pts = pcbnew.VECTOR_VECTOR2I()
        for x, y in ((e, e), (W - e, e), (W - e, H - e), (e, H - e)):
            pts.append(P(x, y))
        zone(board, "GND", layer, pts, 0, f"GND_{name}")
    for i, (x1, y1, x2, y2) in enumerate(MODEM_KEEPOUT):
        z = pcbnew.ZONE(board)
        z.SetIsRuleArea(True)
        z.SetLayer(pcbnew.F_Cu)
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
            pts.append(P(MODEM[0] + x, MODEM[1] + y))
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

    bs = pcbnew.B_SilkS
    for ref, s in TP_LABEL.items():
        x, y, _, _ = PLACE[ref]
        if ref in ("TP17", "TP18", "TP19", "TP20", "TP21", "TP22"):
            txt(s, x, y - 1.6, 0.8, bs)
        else:
            txt(s, x, y + 1.7, 0.8, bs)
    x, y, _, _ = PLACE["J1"]
    txt("+IN", x, y - 3.0, 0.9, bs)
    txt("GND", x + 4.8, y - 3.0, 0.9, bs)
    x, y, _, _ = PLACE["J4"]
    for i, s in enumerate(("3V3", "GND", "SCL", "SDA", "RES", "DC", "CS", "BL")):
        txt(s, x + 2 * i, y - 2.2, 0.8, bs, 90)
    txt("LCD", x - 2.6, y, 0.9, bs, 90)
    txt("SVC", PLACE["J3"][0] + 2.5, 38.6, 0.8, bs)
    txt("TechBIT CAB PLUG v2 rev A", 36.0, 1.5, 1.0, bs)
    txt("nano-SIM", 75.3, 18.9, 1.0, bs)
    txt("LTE", 71.2, 1.6, 0.9)
    txt("GNSS", 61.0, 37.5, 0.8)
    txt("OK", 26.4, 43.2, 0.8)


def write_project():
    a.write_project()
    p = os.path.join(PRJ, NAME + ".kicad_pro")
    pro = json.load(open(p, encoding="utf-8"))
    for cl in pro["net_settings"]["classes"]:
        cl.update(clearance=CLR, via_diameter=0.5, via_drill=0.3)
    # Теплові отвори U1 лежать під іоністорами C58, C59: корпус іоністора в ізоляції, отвори пласкі
    sev = pro["board"]["design_settings"].setdefault("rule_severities", {})
    sev["pth_inside_courtyard"] = "ignore"
    # кожна земляна площадка має ще й власний перехід на In1, тому однієї теплової спиці досить
    pro["board"]["design_settings"]["rules"]["min_resolved_spokes"] = 1
    json.dump(pro, open(p, "w", encoding="utf-8"), indent=2)


def main():
    stage = sys.argv[1] if len(sys.argv) > 1 else "place"
    path = os.path.join(PRJ, NAME + ".kicad_pcb")
    board, net = build()
    err = verify_layout(board)
    print("\n".join(err) or "layout OK")
    preroute(Ctx(board, net))
    if stage == "place":
        write_project()
        pcbnew.SaveBoard(path, board)
        write_project()
        return
    if err:
        raise SystemExit("fix the placement first")
    bad = autoroute(board)
    twin_vias(board)
    stitch(board)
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
    main()
