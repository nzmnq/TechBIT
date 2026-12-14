#!/usr/bin/env python3
"""Посадкові місця зв'язкового вузла, яких немає в бібліотеці KiCad.

Пише три файли в v2/kicad/comm_node_v2/TechBIT_v2.pretty/:
  SIMCom_A7670_LCC-124     - модем A7670E-FASE
  Ai-Thinker_Ra-01SH       - модуль LoRa
  Infineon_PG-TDSO-14_EP   - ключ BTT6050-1ERA

Розміри взято з документів виробників (вказані біля кожного посадкового місця).
Запуск:  python3 v2/scripts/gen_comm_node_v2_footprints.py
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "kicad", "comm_node_v2", "TechBIT_v2.pretty"))
SMD = '(layers "F.Cu" "F.Paste" "F.Mask")'


def f(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


def pad(num, shape, x, y, w, h, extra=""):
    rr = ' (roundrect_rratio 0.25)' if shape == "roundrect" else ""
    return f'\t(pad "{num}" smd {shape} (at {f(x)} {f(y)}) (size {f(w)} {f(h)}) {SMD}{rr}{extra})'


def rect(x1, y1, x2, y2, layer, width):
    return (f'\t(fp_rect (start {f(x1)} {f(y1)}) (end {f(x2)} {f(y2)}) '
            f'(stroke (width {width}) (type solid)) (fill no) (layer "{layer}"))')


def line(x1, y1, x2, y2, layer="F.SilkS", width=0.12):
    return (f'\t(fp_line (start {f(x1)} {f(y1)}) (end {f(x2)} {f(y2)}) '
            f'(stroke (width {width}) (type solid)) (layer "{layer}"))')


def circle(x, y, r, layer="F.SilkS", width=0.12, fill="solid"):
    return (f'\t(fp_circle (center {f(x)} {f(y)}) (end {f(x + r)} {f(y)}) '
            f'(stroke (width {width}) (type solid)) (fill {fill}) (layer "{layer}"))')


def write(name, descr, ref_y, val_y, body):
    os.makedirs(OUT, exist_ok=True)
    head = (f'(footprint "{name}"\n\t(version 20241229)\n\t(generator "techbit_gen")\n\t(layer "F.Cu")\n'
            f'\t(descr "{descr}")\n'
            f'\t(property "Reference" "REF**" (at 0 {f(ref_y)} 0) (layer "F.SilkS") '
            f'(effects (font (size 1 1) (thickness 0.15))))\n'
            f'\t(property "Value" "{name}" (at 0 {f(val_y)} 0) (layer "F.Fab") '
            f'(effects (font (size 1 1) (thickness 0.15))))\n\t(attr smd)\n')
    with open(os.path.join(OUT, name + ".kicad_mod"), "w", encoding="utf-8") as fh:
        fh.write(head + "\n".join(body) + "\n)\n")
    print("wrote", name, "-", sum(1 for b in body if b.startswith("\t(pad ")), "pads")


# ------------------------------------------------------------------ A7670E
def a7670():
    """«A7672X/A7670X Series Hardware Design» V1.03: рис. 2 (номери контактів, вигляд згори)
    і рис. 4 (рекомендоване посадкове місце). Корпус 24 x 24 мм, центр у (0, 0).
      периметр: площадки 2,0 x 0,6 мм по лінії краю корпусу, крок 1,0 мм;
                ліворуч і праворуч по 17 (y = -8..+8), згори і знизу по 23 (x = -11..+11);
      внутрішні малі: 1,1 x 0,9 мм, крок 1,4 мм, на відстані 9,8 мм від центру;
      внутрішні великі (GND 69-88): 2,1 x 2,1 мм, крок 3,8 мм."""
    b = []
    # ліворуч, згори вниз: 1..17
    for i in range(17):
        b.append(pad(1 + i, "oval", -12, -8 + i, 2.0, 0.6))
    # знизу, зліва направо
    bottom = [89, 90, 91, *range(18, 35), 92, 93, 94]
    for i, n in enumerate(bottom):
        b.append(pad(n, "oval", -11 + i, 12, 0.6, 2.0))
    # праворуч, знизу вгору: 35..51
    for i in range(17):
        b.append(pad(35 + i, "oval", 12, 8 - i, 2.0, 0.6))
    # згори, справа наліво
    top = [95, 96, 97, *range(52, 69), 98, 99, 100]
    for i, n in enumerate(top):
        b.append(pad(n, "oval", 11 - i, -12, 0.6, 2.0))
    assert len(bottom) == len(top) == 23
    small = [-3.5, -2.1, -0.7, 0.7, 2.1, 3.5]
    for i, n in enumerate((101, 102, 103, 104, 105, 106)):        # ліва колонка, згори вниз
        b.append(pad(n, "rect", -9.8, small[i], 1.1, 0.9))
    for i, n in enumerate((107, 108, 109, 110, 111, 112)):        # нижній ряд, зліва направо
        b.append(pad(n, "rect", small[i], 9.8, 0.9, 1.1))
    for i, n in enumerate((118, 117, 116, 115, 114, 113)):        # права колонка, згори вниз
        b.append(pad(n, "rect", 9.8, small[i], 1.1, 0.9))
    for i, n in enumerate((124, 123, 122, 121, 120, 119)):        # верхній ряд, зліва направо
        b.append(pad(n, "rect", small[i], -9.8, 0.9, 1.1))
    big = {  # (колонка, ряд) у кроках 3,8 мм від центру -> номер
        (-2, -2): 69, (-1, -2): 84, (0, -2): 83, (1, -2): 82, (2, -2): 81,
        (-2, -1): 70, (0, -1): 88, (2, -1): 80,
        (-2, 0): 71, (-1, 0): 85, (1, 0): 87, (2, 0): 79,
        (-2, 1): 72, (0, 1): 86, (2, 1): 78,
        (-2, 2): 73, (-1, 2): 74, (0, 2): 75, (1, 2): 76, (2, 2): 77,
    }
    assert sorted(big.values()) == list(range(69, 89))
    for (cx, cy), n in big.items():
        b.append(pad(n, "rect", 3.8 * cx, 3.8 * cy, 2.1, 2.1))
    nums = [x.split('"')[1] for x in b]
    assert sorted(map(int, nums)) == list(range(1, 125)), "має бути рівно 124 контакти"
    b.append(rect(-12, -12, 12, 12, "F.Fab", 0.1))
    b.append(rect(-13.25, -13.25, 13.25, 13.25, "F.CrtYd", 0.05))
    # шовкографія: кутики корпусу і мітка контакту 1
    for sx in (-1, 1):
        for sy in (-1, 1):
            b.append(line(sx * 12.15, sy * 12.15, sx * 12.15, sy * 9.0))
            b.append(line(sx * 12.15, sy * 12.15, sx * 11.7, sy * 12.15))
    b.append(circle(-13.6, -9.3, 0.2))
    b.append(circle(-10.6, -10.6, 0.3, "F.Fab", 0.1, "no"))
    write("SIMCom_A7670_LCC-124",
          "SIMCom A7670E / A7672 LTE Cat-1 module, LCC+LGA 124 pads, 24 x 24 mm. "
          "Land pattern from A7672X/A7670X Series Hardware Design V1.03, figure 4. "
          "Two forbidden areas under the module are added as rule areas by the board script",
          -14.6, 14.6, b)


# ----------------------------------------------------------------- Ra-01SH
def ra01sh():
    """Ra-01SH Specification V1.1, розділ 6.2: корпус 16,06 x 17,0 мм; по 8 площадок на бік,
    крок 2,0 мм, площадка 1,54 x 1,0 мм; між внутрішніми краями рядів 13,83 мм;
    перша площадка за 1,0 мм від верхнього краю; площадка 1 (ANT) збільшена: 2,26 x 1,27 мм."""
    inner, plen, pw = 13.8284 / 2, 1.5358, 1.0
    cx = inner + plen / 2
    outer = inner + plen
    b = []
    for i in range(8):
        y = -7.0 + 2.0 * i
        if i == 0:
            b.append(pad(1, "rect", -(outer - 2.262 / 2), y, 2.262, 1.27))
        else:
            b.append(pad(1 + i, "rect", -cx, y, plen, pw))
        b.append(pad(16 - i, "rect", cx, y, plen, pw))
    hw, hh = 16.0625 / 2, 8.5
    b.append(rect(-hw, -hh, hw, hh, "F.Fab", 0.1))
    b.append(rect(-(outer + 0.25), -(hh + 0.25), outer + 0.25, hh + 0.25, "F.CrtYd", 0.05))
    for sy in (-1, 1):
        b.append(line(-hw, sy * (hh + 0.12), hw, sy * (hh + 0.12)))
    b.append(circle(-(outer + 0.5), -7.0, 0.2))
    write("Ai-Thinker_Ra-01SH",
          "Ai-Thinker Ra-01SH LoRa module (SX1262), 16 castellated pads, pitch 2.0 mm. "
          "Land pattern from Ra-01SH Specification V1.1, section 6.2. Antenna via the IPEX socket on the module",
          -9.8, 9.8, b)


# ------------------------------------------------------------- PG-TDSO-14
def tdso14():
    """Infineon BTT6050-1ERA, даташит, рис. 53 (PG-TDSO-14): корпус 8,65 x 3,9 мм, розмах виводів
    6,0 +/-0,2 мм, довжина лапки 0,67 +/-0,25 мм, ширина 0,4 мм, крок 1,27 мм, термопад 6,4 x 2,65 мм.
    Площадки 1,7 x 0,6 мм із центром за 2,6 мм від осі: від 1,75 до 3,45 мм.
    Термопад (15) - це VS, не земля."""
    b = []
    for i in range(7):
        y = -3.81 + 1.27 * i
        b.append(pad(1 + i, "roundrect", -2.6, y, 1.7, 0.6))
        b.append(pad(14 - i, "roundrect", 2.6, y, 1.7, 0.6))
    b.append(pad(15, "rect", 0, 0, 2.65, 6.4))
    b.append(rect(-1.95, -4.325, 1.95, 4.325, "F.Fab", 0.1))
    b.append(rect(-3.7, -4.6, 3.7, 4.6, "F.CrtYd", 0.05))
    for sy in (-1, 1):
        b.append(line(-1.95, sy * 4.45, 1.95, sy * 4.45))
    b.append(circle(-3.9, -3.81, 0.15))
    write("Infineon_PG-TDSO-14_EP",
          "Infineon PG-TDSO-14 with exposed pad, 8.65 x 3.9 mm, pitch 1.27 mm (BTT6050-1ERA). "
          "Exposed pad 15 is VS, not GND",
          -5.6, 5.6, b)


if __name__ == "__main__":
    a7670()
    ra01sh()
    tdso14()
