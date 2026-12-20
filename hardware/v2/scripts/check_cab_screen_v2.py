#!/usr/bin/env python3
"""Перевірка плати cab_screen_v2: мідь силових кіл і стикування з модулем екрана MSP3525.

Запуск інтерпретатором Python із KiCad: python3.9 scripts/check_cab_screen_v2.py

1. Мідь: опір, спад напруги, струм через переходи (метод той самий, що в check_cab_round_v2.py).
2. Екран: виводи роз'єму й отвори стоять там, де вони на кресленні модуля; кожен вивід має потрібне коло;
   деталі під екраном не впираються в нього.
3. Модем: конденсатори розв'язки GNSS біля своїх виводів, лінії PWRKEY і RESET короткі, корпус U2 із кроком 0,5 мм.
"""
import os
import sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_cab_round_v2 import HERE, OX, OY, copper  # noqa: E402

VB = "J11.A4 J11.A9 J11.B4 J11.B9"
#        коло, звідки, куди, струм у найгіршому випадку, А
CASES = [("5V", VB, "U2.10 U2.11", 2.0), ("5V", VB, "U1.3", 0.6), ("5V", VB, "J4.1", 0.3), ("5V", VB, "BZ1.1", 0.1),
         ("MODEM_3V8", "U2.4 U2.5", "FB8.1", 2.0), ("/modem/VBAT", "FB8.2", "U14.55 U14.56 U14.57", 2.0),
         ("/modem/VBAT", "C70.1 C71.1", "U14.55 U14.56 U14.57", 2.0), ("3V3", "L1.2", "U7.2", 0.5)]
# Модуль MSP3525 (креслення LCDwiki), вигляд спереду, роз'єм праворуч: правий край плати модуля на x = 65, верх на y = 0,75
RIGHT, TOP, LENGTH, HIGH = 65.0, 0.75, 98.0, 55.5
PINS = {1: "5V", 2: "GND", 3: "/mcu/LCD_CS", 4: "/mcu/LCD_RST", 5: "/mcu/LCD_DC", 6: "/mcu/MOSI_R", 7: "/mcu/SCK_R",
        8: "/mcu/LCD_LED", 9: "/mcu/LCD_MISO", 14: "/mcu/SD_CS"}
GAP = 11.0                                  # від нашої плати до плати модуля: гніздо 8,5 мм + ізолятор штирів 2,5 мм
# деталі на зворотному боці модуля, мм від роз'ємного краю й від верху: (x1, x2, y1, y2, висота)
BACK = [(43, 60, 37, 55, 2.2), (83, 93, 21, 35, 2.2), (38, 46, 8, 19, 2.2), (18, 27, 8, 55, 2.0)]
TALL = {"BZ1": 9.5, "C70": 3.1, "C71": 3.1, "L1": 2.0, "L2": 2.0, "U14": 2.4, "J11": 3.3, "J14": 2.5, "J15": 2.5, "D6": 2.4, "J13": 1.6}


def display(b):
    err = []

    def at(x, y):
        return pcbnew.ToMM(x) - OX, pcbnew.ToMM(y) - OY

    pads = {p.GetNumber(): p for p in b.FindFootprintByReference("J4").Pads()}
    for n in range(1, 15):
        p = pads[str(n)]
        x, y = at(p.GetPosition().x, p.GetPosition().y)
        ex, ey = RIGHT - 2.0, TOP + 11.24 + (14 - n) * 2.54
        if abs(x - ex) > 0.05 or abs(y - ey) > 0.05:
            err.append(f"J4.{n} at ({x:.2f}, {y:.2f}), the module pin is at ({ex:.2f}, {ey:.2f})")
        if n in PINS and p.GetNetname() != PINS[n]:
            err.append(f"J4.{n} is {p.GetNetname()}, expected {PINS[n]}")
    for ref, ey in (("H1", TOP + 3), ("H2", TOP + HIGH - 3)):
        q = b.FindFootprintByReference(ref).GetPosition()
        x, y = at(q.x, q.y)
        if abs(x - RIGHT + 3) > 0.05 or abs(y - ey) > 0.05:
            err.append(f"{ref} is not under the module hole")
    worst = (99, "")
    for fp in b.GetFootprints():
        ref = fp.GetReference()
        if fp.IsFlipped() or ref in ("J4", "U7") or ref.startswith("H"):
            continue
        bb = fp.GetBoundingBox(False)
        x1, y1 = at(bb.GetLeft(), bb.GetTop())
        x2, y2 = at(bb.GetRight(), bb.GetBottom())
        if x1 > RIGHT:
            continue
        back = max([h for u1, u2, v1, v2, h in BACK if RIGHT - u2 < x2 and RIGHT - u1 > x1 and TOP + v1 < y2 and TOP + v2 > y1] or [0])
        worst = min(worst, (GAP - back - TALL.get(ref, 1.8), ref))
    if worst[0] < 1.0:
        err.append(f"{worst[1]}: only {worst[0]:.1f} mm to the display")
    print(f"display: 14 pins and 2 holes checked, smallest gap {worst[0]:.1f} mm ({worst[1]})")
    print("\n".join(err) or "display OK")
    return len(err)


# конденсатор, вивід модема, найбільша відстань між площадками, мм
NEAR = [("C87", 97, 4.0), ("C89", 97, 4.0), ("C88", 116, 6.0), ("C86", 15, 10.0)]
# високоомні кола керування модемом: найбільша довжина доріжок, мм
SHORT = {"/modem/PWRKEY": 20.0, "/modem/MDM_RST": 20.0}


def modem(b):
    """Розв'язка GNSS стоїть біля своїх виводів, лінії PWRKEY і RESET короткі, корпус U2 має крок 0,5 мм."""
    err = []

    def pad(ref, num):
        return next(p for p in b.FindFootprintByReference(ref).Pads() if p.GetNumber() == str(num)).GetPosition()

    def dist(p, q):
        return pcbnew.ToMM(((p.x - q.x) ** 2 + (p.y - q.y) ** 2) ** 0.5)

    for ref, pin, lim in NEAR:
        d = dist(pad(ref, 1), pad("U14", pin))
        if d > lim:
            err.append(f"{ref}: {d:.1f} mm from U14.{pin}, limit {lim} mm")
    for net, lim in SHORT.items():
        n = sum(pcbnew.ToMM(t.GetLength()) for t in b.GetTracks() if t.GetNetname() == net and t.Type() != pcbnew.PCB_VIA_T)
        if n > lim:
            err.append(f"{net}: {n:.1f} mm of track, limit {lim} mm")
    pitch = dist(pad("U2", 1), pad("U2", 2))
    if abs(pitch - 0.5) > 0.01:
        err.append(f"U2: pad pitch {pitch:.2f} mm, TPS63020DSJ needs 0.50 mm")
    print("\n".join(err) or "modem OK")
    return len(err)


def main():
    b = pcbnew.LoadBoard(os.path.join(HERE, "..", "kicad", "cab_screen_v2", "cab_screen_v2.kicad_pcb"))
    sys.exit(bool(copper(CASES, b, pcbnew.In2_Cu, (90, 57)) + display(b) + modem(b)))


if __name__ == "__main__":
    main()
