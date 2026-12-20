#!/usr/bin/env python3
"""Генератор плати кабінного приладу TechBIT v2 `cab_screen_v2` (KiCad 10), ревізія A.

Запускати інтерпретатором Python із KiCad (потрібен модуль pcbnew), з кореня репозиторію:

  PY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9
  $PY scripts/gen_cab_screen_v2_pcb.py solve    # шукає місця деталям, пише scripts/cab_round_place.json (розділ screen)
  $PY scripts/gen_cab_screen_v2_pcb.py resolve U2 L2   # те саме лише для названих і нових деталей; решта не рухається
  $PY scripts/gen_cab_screen_v2_pcb.py place    # розміщення з файла й ручні траси, перевірка накладень
  $PY scripts/gen_cab_screen_v2_pcb.py route    # усе: розміщення, трасування, полігони

Плата 90 x 57 мм, 4 шари, усі деталі згори, знизу лише тест-пади. Правий верхній кут вирізано під антену ESP32.
  F.Cu = деталі, лінії антен; In1 = суцільна земля; In2 = живлення й сигнали; B.Cu = сигнали, земля.
Згори над платою на 11 мм стоїть модуль екрана MSP3525: у координатах плати він займає x від -33 до 65 мм.

Координати - міліметри від лівого верхнього кута плати, вигляд згори (з боку екрана), вісь Y униз.
Розкладання, трасування й полігони - спільні з gen_cab_round_v2_pcb.py; тут таблиці й контур цієї плати.
"""
import os
import sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_cab_round_v2_pcb as r  # noqa: E402

a, F, B, mm, P = r.a, r.F, r.B, r.mm, r.P
W, H = 90.0, 57.0
NX, NY = 67.5, 6.5                          # виріз під антену ESP32: від x = NX до правого краю, від верху до y = NY
OUTLINE = [(0, 0), (NX, 0), (NX, NY), (W, NY), (W, H), (0, H)]
NAME = "cab_screen_v2"

r.BOARD, r.NAME, r.RAD, r.W, r.H = "screen", NAME, 0.0, W, H
r.PRJ = os.path.normpath(os.path.join(r.HERE, "..", "kicad", NAME))
a.PRJ, a.NAME, a.W, a.H = r.PRJ, NAME, W, H
r.SIDES = (F,)
r.MODEM_LAYER = pcbnew.F_Cu
r.FENCE = True
r.STITCH = 3.5
r.TIDY = True
r.SOLVER_AREA = f"box 0.4 0.4 {W - 0.4} {H - 0.4}"
r.ROUTER_AREA = [f"keep 7 {NX - 0.8} -1 {W + 1} {NY + 0.8}"]

a.NETCLASSES = {"Power": dict(track=0.5, nets=["5V", "3V3", "MODEM_3V8", "/modem/VBAT", "/power/SW_3V3", "/power/L1_3V8",
                                                "/power/L2_3V8"])}

# ------------------------------------------------------------------ місця


def buck(u, cin, cb, l, rt, rb, cout):
    """TPS563201: вхідний конденсатор стоїть сторч біля VIN і GND, доріжка SW виходить між його площадками в дросель."""
    return [(u, 0, 0, 0), (cin, -3.6, 0, 90), (l, -8.0, 0, 180), (cb, 0.8, -2.75, 180), (rb, 3.95, 0.95, 0), (rt, 3.95, 2.6, 180),
            (cout[0], -12.4, 1.9, 270), (cout[1], -15.0, 1.9, 270)]


r.BLOCKS = {"B33": buck("U1", "C10", "C11", "L1", "R10", "R11", ("C12", "C13")),
            "B38": r.buckboost("U2", "L2", "C24", "R20", "R21", ("C20", "C21"), ("C22", "C23", "C25"))}

MX, MY = 14.0, 24.0                         # центр модема; верх його креслення (LTE, VBAT) - угору
MODEM_NEAR = [("C80", 0, -14.4, 90), ("R80", 0, -16.4, 90), ("C81", 1.6, -15.4, 0), ("C82", 1.6, -17.3, 0),
              ("J14", 0, -20.4, 90), ("C75", 3.5, -14.8, 90), ("C74", 4.7, -14.8, 90), ("C73", 6.15, -15.1, 90),
              ("C72", 7.75, -15.1, 90), ("C83", -10.0, 14.4, 270), ("L5", -8.93, 16.3, 0), ("C84", -11.07, 16.3, 180),
              ("J15", -10.0, 19.6, 270)]
r.FIXED = {"U14": (MX, MY, 0, F), "U7": (79.0, 13.25, 0, F), "J4": (63.0, 45.01, 180, F), "J11": (50.0, 53.5, 0, F),
           "SW3": (70.0, 31.6, 0, F), "SW1": (74.25, 50.25, 0, F), "BZ1": (26.7, 48.0, 0, F),
           "H1": (62.0, 3.75, 0, F), "H2": (62.0, 53.25, 0, F),
           "H3": (3.5, 3.5, 0, F), "H4": (3.5, 53.5, 0, F), "H5": (86.5, 53.5, 0, F)}
r.FIXED.update({ref: (MX + dx, MY + dy, rot, F) for ref, dx, dy, rot in MODEM_NEAR})
r.fixed_table = lambda geom: dict(r.FIXED)
r.ONLY_F = set()
r.ONLY_B = {f"TP{i}" for i in (1, 2, 3, 4, 5, 6, 7, 17, 18, 19, 20, 21, 22)}
r.TALL = set()
r.KEEP = [(3, NX - 0.4, -2, 69.2, NY + 0.4), (3, 88.8, -2, W + 1, NY + 0.4)]     # решту вирізу займає сам модуль ESP32
r.BARE = set()
r.SPRINGS = """C1.1 J11.A4 2; C2.1 J11.A4 2; D5.1 J11.A4 3; U5.1 J11.A6 3; U5.3 J11.A7 2; R1.1 J11.A5 2; R2.1 J11.B5 2;
    C62.1 U7.2 2; C63.1 U7.2 4; C64.1 U7.3 3; R61.2 U7.3 1; C3.1 U7.4 2; R4.1 C3.1 1; R3.2 C3.1 1; C67.1 J4.1 2; C68.1 J4.1 3;
    R37.1 U7.20 2; R38.1 U7.19 2; C70.1 U14.55 3; C71.1 U14.55 3; FB8.2 C70.1 2; D15.1 U14.55 2; C86.1 U14.15 2;
    C78.1 J13.1 3; U17.1 J13.1 1; C85.1 L5.2 5; R83.1 C85.1 3; C65.1 SW1.1 1; C40.1 SW3.A 1; C41.1 SW3.B 1; C42.1 SW3.S1 1;
    U2.10 J11.A4 1; U1.3 J11.A4 0.5; FB8.1 C22.1 2; D6.1 BZ1.1 1; J13.1 U14.30 1;
    C87.1 U14.97 4; C88.1 U14.116 4; C89.1 U14.97 3; Q6.3 U14.1 3; Q7.3 U14.16 3;
    R86.2 Q6.1 3; R87.1 Q6.1 3; R88.2 Q7.1 3; R89.1 Q7.1 3"""
r.NETW = {"GND": 0, "3V3": 0.15, "5V": 0.3, "/modem/VBAT": 0.3, "MODEM_3V8": 0.5}

r.TP_LABEL = {"TP1": "5V", "TP2": "3V3", "TP3": "3V8", "TP4": "GND", "TP5": "TX0", "TP6": "RX0", "TP7": "EN38", "TP17": "VB",
              "TP18": "D+", "TP19": "D-", "TP20": "BT", "TP21": "LOG", "TP22": "1V8"}
r.TP_OFF = {"TP5": (-2.6, 0), "TP6": (-2.6, 0), "TP20": (2.2, 0)}
r.SOLID_PADS = {("U1", "1"), ("U2", "2"), ("U2", "15"), ("C10", "2"), ("C20", "2"), ("C21", "2"), ("C22", "2"), ("C23", "2"),
                ("C25", "2"), ("D5", "2")} | \
               {("J11", p) for p in ("A1", "A12", "B1", "B12")}
# рис. 4 документа SIMCom: під модемом дві ділянки без міді
r.MODEM_KEEPOUT = [(MX + x1, MY + y1, MX + x2, MY + y2) for x1, y1, x2, y2 in ((-10.9, -9.2, -8.85, -6.8), (1.45, 2.1, 3.55, 4.2))]
f_, b_ = pcbnew.F_SilkS, pcbnew.B_SilkS
r.SILK = [("TechBIT CAB SCREEN v2 A", 46.5, 2.6, 1.2, f_, 0), ("LTE", 9.2, 3.5, 1.0, f_, 0), ("GNSS", 3.2, 47.4, 0.9, f_, 0),
          ("14", 60.6, 9.6, 0.8, f_, 0), ("1 VCC", 63.0, 48.2, 0.8, f_, 0), ("BTN", 79.0, 47.9, 0.8, f_, 0),
          ("BOOT", 85.6, 48.2, 0.8, f_, 0), ("TechBIT CAB SCREEN v2 A", 46.5, 4.0, 1.2, b_, 0)]

r.WIDE = {n: (0.15, 0.40) for n in ("5V", "MODEM_3V8", "/modem/VBAT", "3V3")}
r.WIDE.update({n: (0.15, 0.25) for n in ("/mcu/BUZ_D", "/modem/GNSS_1V8", "/modem/VDD_1V8")})
r.FIRST = ["/power/FB_3V3", "/power/FB_3V8", "/power/VINA_3V8", "/power/USB_CON_DP", "/power/USB_CON_DN"]


# ------------------------------------------------------------------ контур
def outline(board):
    for p, q in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1]):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(P(*p)); s.SetEnd(P(*q)); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1))
        board.Add(s)


def edge_gap(x, y):
    g = min(x, y, W - x, H - y)
    if x > NX and y < NY:
        return -min(x - NX, NY - y)
    if x <= NX and y < NY:
        return min(g, NX - x)
    return min(g, y - NY) if x > NX else g


def area(e, n=0):
    """Контур плати, зменшений на e мм."""
    ps = pcbnew.SHAPE_POLY_SET()
    ps.NewOutline()
    for x, y in ((e, e), (NX - e, e), (NX - e, NY + e), (W - e, NY + e), (W - e, H - e), (e, H - e)):
        v = P(x, y)
        ps.Append(v.x, v.y)
    return ps


# ------------------------------------------------------------------ ручні траси
def preroute_buck(c, u, k, cb, l, rt, rb):
    """SW, VBST і FB: коротко, лише F.Cu, без переходів."""
    pin, track = r.local(c, u)
    p2, p6, p4, l1, b1, b2 = pin(u, 2), pin(u, 6), pin(u, 4), pin(l, 1), pin(cb, 1), pin(cb, 2)
    sw = f"/power/SW_{k}"
    track(sw, [p2, (p2[0] - 1.4, 0)], 0.6)
    track(sw, [(p2[0] - 1.4, 0), l1], 1.2)
    track(sw, [p2, (b2[0], 0), b2], 0.3)
    track(f"/power/BST_{k}", [p6, (b1[0], p6[1] - (b1[0] - p6[0])), b1], 0.3)
    lo, hi = pin(rb, 1), pin(rt, 2)
    track(f"/power/FB_{k}", [p4, (lo[0], p4[1]), hi], 0.25)


def preroute(c):
    preroute_buck(c, "U1", "3V3", "C11", "L1", "R10", "R11")
    r.preroute_bb(c, "U2", "L2", "/power/L1_3V8", "/power/L2_3V8")
    w = r.RF_W
    c.track("/modem/RF_ANT", [c.xy("U14", 60), c.xy("C80", 1)], w)
    c.track("Net-(C80-Pad2)", [c.xy("C80", 2), c.xy("R80", 1)], w)
    c.track("Net-(C80-Pad2)", [(MX, c.xy("C81", 1)[1]), c.xy("C81", 1)], w)
    c.track("Net-(J14-In)", [c.xy("R80", 2), c.xy("J14", 1)], w)
    c.track("Net-(J14-In)", [(MX, c.xy("C82", 1)[1]), c.xy("C82", 1)], w)
    c.track("/modem/GNSS_ANT", [c.xy("U14", 90), c.xy("C83", 1)], w)
    c.track("/modem/GNSS_RF", [c.xy("C83", 2), c.xy("J15", 1)], w)
    c.track("/modem/GNSS_RF", [c.xy("C84", 1), c.xy("L5", 1)], w)


MODELS = {"J11": "USB_C_Receptacle_HRO_TYPE-C-31-M-12.step", "SW2": "SW_Push_1P1T_XKB_TS-1187A.step"}
base_build = r.build


def build(comps, pad_net):
    """3D-моделі, яких немає в бібліотеці KiCad, лежать поруч із платою."""
    board, net = base_build(comps, pad_net)
    for ref, name in MODELS.items():
        board.FindFootprintByReference(ref).Models()[0].m_Filename = "${KIPRJMOD}/3dmodels/" + name
    return board, net


r.build = build
r.outline, r.edge_gap, r.disc, r.preroute = outline, edge_gap, area, preroute

if __name__ == "__main__":
    r.main(sys.argv[1:])
