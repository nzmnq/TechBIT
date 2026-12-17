#!/usr/bin/env python3
"""Перевірка силових кіл плати cab_plug_v2: опір міді, спад напруги, струм через переходи.

Запуск інтерпретатором Python із KiCad: python3.9 scripts/check_cab_plug_v2_copper.py
Мідь: зовнішні шари 35 мкм (0,5 мОм на квадрат), внутрішній In2 - 17,5 мкм (1 мОм на квадрат).
"""
import os
import subprocess
import sys
import tempfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.join(HERE, "..", "kicad", "cab_plug_v2", "cab_plug_v2.kicad_pcb")
L = (pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu)
RS = (0.5, 1.0, 0.5)
OX, OY = 100.0, 60.0
#        коло, звідки, куди, струм у найгіршому випадку, А
CASES = [("/power/VPLUG_RAW", "J1.1", "F1.1", 2.6), ("/power/VPLUG", "F1.2", "D1.2", 2.6),
         ("VIN_PROT", "D1.1", "FB1.1", 1.0), ("VIN_PROT", "D1.1", "FB7.1", 2.0),
         ("5V_USB", "L3.2", "U4.2 U4.3", 3.0), ("/usb_phone/VBUS_PH", "U4.14 U4.15", "J11.A4 J11.A9 J11.B4 J11.B9", 3.0),
         ("5V_BUCK", "L1.2", "D4.2", 2.5), ("V_SYS", "D4.1", "U3.10 U3.11", 2.2), ("V_SYS", "D12.1", "U3.10 U3.11", 2.5),
         ("V_SYS", "D4.1", "U2.10 U2.11", 0.6), ("/storage/VCAP", "C58.1", "D12.2", 2.5),
         ("/storage/VCAP_MID", "C58.2", "C59.1", 2.5), ("MODEM_3V8", "U3.4 U3.5", "FB8.1", 2.0),
         ("/modem/VBAT", "FB8.2", "U14.55 U14.56 U14.57", 2.0), ("/modem/VBAT", "C70.1 C71.1", "U14.55 U14.56 U14.57", 2.0),
         ("3V3", "U2.4 U2.5", "U7.2", 0.5)]


def out(poly):
    for i in range(poly.OutlineCount()):
        o = poly.Outline(i)
        yield [(pcbnew.ToMM(o.CPoint(k).x) - OX, pcbnew.ToMM(o.CPoint(k).y) - OY) for k in range(o.PointCount())]


def main():
    b = pcbnew.LoadBoard(PCB)
    exe = os.path.join(tempfile.mkdtemp(), "cab_copper")
    subprocess.run(["cc", "-O2", "-o", exe, os.path.join(HERE, "cab_copper.c"), "-lm"], check=True)
    pads = {f"{fp.GetReference()}.{p.GetNumber()}": p for fp in b.GetFootprints() for p in fp.Pads()}
    bad = 0
    for net, src, dst, cur in CASES:
        s = [f"92 44 {cur}"]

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
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
