#!/usr/bin/env python3
"""Перевірка двох плат пристрою в прикурювачі: силові кола і стикування плат одна з одною.

Запуск інтерпретатором Python із KiCad: python3.9 scripts/check_cab_round_v2.py

1. Мідь: опір, спад напруги, струм через переходи. Зовнішні шари 35 мкм (0,5 мОм на квадрат),
   внутрішній - 17,5 мкм (1 мОм на квадрат).
2. Стикування: виводи J21 верхньої плати стоять над тими самими виводами J20 нижньої, кола однакові,
   стійки збігаються, високі деталі не впираються одна в одну.
"""
import math
import os
import subprocess
import sys
import tempfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
RS = (0.5, 1.0, 0.5)
OX, OY = 100.0, 60.0
#        коло, звідки, куди, струм у найгіршому випадку, А
CASES = {
    "power": [("/power/VPLUG_RAW", "J1.1", "F1.1", 2.6), ("/power/VPLUG", "F1.2", "D1.2", 2.6),
              ("VIN_PROT", "D1.1", "FB1.1", 1.0), ("VIN_PROT", "D1.1", "FB7.1", 2.0),
              ("/power/VIN_F", "FB1.2", "U1.2", 1.0), ("/power/VIN_U", "FB7.2", "U9.2", 2.0),
              ("5V_USB", "L3.2", "U4.2 U4.3", 3.0),
              ("/usb_phone/VBUS_PH", "U4.14 U4.15", "J11.A4 J11.A9 J11.B4 J11.B9", 3.0),
              ("5V_BUCK", "L1.2", "D4.2", 2.5), ("V_SYS", "D4.1", "J20.1 J20.2 J20.3", 2.5),
              ("V_SYS", "D12.1", "J20.1 J20.2 J20.3", 2.5), ("/storage/VCAP", "C58.1", "D12.2", 2.5),
              ("/storage/VCAP_MID", "C58.2", "C59.1", 2.5)],
    "radio": [("V_SYS", "J21.1 J21.2 J21.3", "U3.10 U3.11", 2.2), ("V_SYS", "J21.1 J21.2 J21.3", "U2.10 U2.11", 0.6),
              ("MODEM_3V8", "U3.4 U3.5", "FB8.1", 2.0), ("/modem/VBAT", "FB8.2", "U14.55 U14.56 U14.57", 2.0),
              ("/modem/VBAT", "C70.1 C71.1", "U14.55 U14.56 U14.57", 2.0), ("3V3", "U2.4 U2.5", "U7.24", 0.5)],
}
GAP = 6.3                                   # між платами: гніздо 4,3 мм + ізолятор штирів 2,0 мм
HEIGHT = {"L1": 3.0, "L3": 3.0, "C26": 2.9, "J11": 3.2, "U14": 2.4, "U1": 1.7, "U9": 1.7, "D1": 2.4, "D3": 2.4, "D4": 2.4,
          "D6": 2.4, "D10": 2.4, "D12": 2.4, "D13": 2.4, "C1": 2.5, "C2": 2.5, "C43": 2.5, "C44": 2.5, "J14": 2.5, "J15": 2.5,
          "J20": 0.0, "J21": 0.0}           # з ответною частиною антенного роз'єму; решта деталей до 1,8 мм


def out(poly):
    for i in range(poly.OutlineCount()):
        o = poly.Outline(i)
        yield [(pcbnew.ToMM(o.CPoint(k).x) - OX, pcbnew.ToMM(o.CPoint(k).y) - OY) for k in range(o.PointCount())]


def copper(cases, b, inner, size=(50, 50)):
    L = (pcbnew.F_Cu, inner, pcbnew.B_Cu)
    exe = os.path.join(tempfile.mkdtemp(), "cab_copper")
    subprocess.run(["cc", "-O2", "-o", exe, os.path.join(HERE, "cab_copper.c"), "-lm"], check=True)
    pads = {f"{fp.GetReference()}.{p.GetNumber()}": p for fp in b.GetFootprints() for p in fp.Pads()}
    bad = 0
    for net, src, dst, cur in cases:
        s = [f"{size[0]} {size[1]} {cur}"]

        def add(kind, i, pts):
            rs = f" {RS[i]}" if kind == "poly" else ""
            s.append(f"{kind} {i}{rs} {len(pts)} " + " ".join(f"{x:.3f} {y:.3f}" for x, y in pts))

        for z in b.Zones():
            if z.GetNetname() == net and not z.GetIsRuleArea():
                for i, l in enumerate(L):
                    if z.IsOnLayer(l):
                        ps = pcbnew.SHAPE_POLY_SET(z.GetFilledPolysList(l))
                        ps.Fracture()
                        for pts in out(ps):
                            add("poly", i, pts)
        items = [t for t in b.GetTracks() if t.GetNetname() == net] + [p for p in pads.values() if p.GetNetname() == net]
        for t in items:
            for i, l in enumerate(L):
                if t.IsOnLayer(l):
                    ps = pcbnew.SHAPE_POLY_SET()
                    t.TransformShapeToPolygon(ps, l, 0, 5000, pcbnew.ERROR_INSIDE)
                    for pts in out(ps):
                        add("poly", i, pts)
            th = isinstance(t, pcbnew.PCB_VIA) or (isinstance(t, pcbnew.PAD) and t.GetAttribute() == pcbnew.PAD_ATTRIB_PTH)
            if th:
                s.append(f"via {pcbnew.ToMM(t.GetPosition().x) - OX:.3f} {pcbnew.ToMM(t.GetPosition().y) - OY:.3f}")
        for kind, names in (("src", src), ("dst", dst)):
            for n in names.split():
                p = pads[n]
                for i, l in enumerate(L):
                    if p.IsOnLayer(l):
                        ps = pcbnew.SHAPE_POLY_SET()
                        p.TransformShapeToPolygon(ps, l, 0, 5000, pcbnew.ERROR_INSIDE)
                        for pts in out(ps):
                            add(kind, i, pts)
        s.append("end")
        r = subprocess.run([exe], input="\n".join(s), stdout=subprocess.PIPE, text=True).stdout.strip()
        print(f"{net:22s} {src} -> {dst}: {r}")
        bad += "NOT" in r
    return bad


def stack(top, bot):
    """Стикування: верхня плата над нижньою, обидві в одній системі координат."""
    err = []

    def pads(b, ref):
        return {p.GetNumber(): (pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y), p.GetNetname())
                for p in b.FindFootprintByReference(ref).Pads()}

    up, dn = pads(top, "J21"), pads(bot, "J20")
    for n, (x, y, net) in up.items():
        X, Y, NET = dn[n]
        if math.hypot(x - X, y - Y) > 0.05 or net != NET:
            err.append(f"J21.{n} {net} ({x:.2f} {y:.2f}) <-> J20.{n} {NET} ({X:.2f} {Y:.2f})")
    for p, q in (("H3", "H1"), ("H4", "H2")):
        u, v = top.FindFootprintByReference(p).GetPosition(), bot.FindFootprintByReference(q).GetPosition()
        if u != v:
            err.append(f"{p} is not above {q}")

    def boxes(b, layer, crt):
        out_ = []
        for fp in b.GetFootprints():
            ref = fp.GetReference()
            if fp.GetLayer() == layer and not ref.startswith(("TP", "H")):
                bb = fp.GetBoundingBox(False)
                out_.append((ref, HEIGHT.get(ref, 1.8 if ref[0] in "CRLQU" else 2.0),
                             *(pcbnew.ToMM(v) for v in (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom()))))
        return out_

    worst = (0, "", "")
    for r1, h1, ax, ay, bx, by in boxes(top, pcbnew.B_Cu, pcbnew.B_CrtYd):
        for r2, h2, cx, cy, dx, dy in boxes(bot, pcbnew.F_Cu, pcbnew.F_CrtYd):
            if min(bx, dx) > max(ax, cx) and min(by, dy) > max(ay, cy):
                worst = max(worst, (h1 + h2, r1, r2))
                if h1 + h2 > GAP - 0.5:
                    err.append(f"{r1} ({h1}) over {r2} ({h2}): {h1 + h2:.1f} mm in a {GAP} mm gap")
    print(f"stack: J21/J20 and standoffs checked, tallest pair {worst[1]} over {worst[2]}: {worst[0]:.1f} of {GAP} mm")
    print("\n".join(err) or "stack OK")
    return len(err)


def main():
    b = {n: pcbnew.LoadBoard(os.path.join(HERE, "..", "kicad", f"cab_{n}_v2", f"cab_{n}_v2.kicad_pcb")) for n in CASES}
    bad = sum(copper(CASES[n], b[n], pcbnew.In1_Cu if n == "radio" else pcbnew.In2_Cu) for n in CASES)
    bad += stack(b["radio"], b["power"])
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
