#!/usr/bin/env python3
"""Генератор схеми осьового модуля v1.1 (KiCad 10): два колеса на одній платі.

Відмінності від v1 (hardware/archive/v1, Wheel_Sensor_Amplifier):
  - один модуль на вісь: два входи датчиків детонації, по одній MCP6022 на колесо;
  - два каскади на колесо: зарядовий підсилювач (~3, як у v1) і підсилювач напруги (x3);
  - LM2596 замість Mini360: вхід до 30 В, захист від переполюсовки й викидів;
  - без датчика температури;
  - шина CAN і живлення наскрізні: клемник зверху (J3) і знизу (J4);
  - двостороння плата під домашнє травлення.

Клас аркуша й символи беремо з hardware/v2/scripts/gen_axle_node_v2.py.
Після генерації скрипт експортує нетлист і порівнює його з таблицею EXPECTED.

Запуск:  python3 hardware/v1.1/scripts/gen_axle_amp.py
"""
import json
import os
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "v2", "scripts")))
sys.dont_write_bytecode = True
import gen_axle_node_v2 as g  # noqa: E402

PROJECT = "Axle_Sensor_Amplifier"
OUT = os.path.normpath(os.path.join(HERE, "..", "kicad"))
LIB = "TechBIT_v1_1"

g.OUT, g.PROJECT, g.LIB = OUT, PROJECT, LIB
g.DATE, g.REV = "2026-12-22", "1.1"
g.NS = uuid.UUID("5b1f0c1e-6a55-4c35-9a0e-0f7d2f1d1c11")
g.ROOT_UUID = g.uid("root")
g.PARTS = {}
g.RAILS.clear()
g.STD_PWR.update({"+3V3": "power:+3V3", "+5V": "power:+5V", "+3.3VA": "power:+3.3VA"})

R, C, CP = "Device:R", "Device:C", "Device:C_Polarized"
g.V_OFF[CP] = g.V_OFF[C]

R1206 = "Resistor_SMD:R_1206_3216Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
TANT = "Capacitor_Tantalum_SMD:CP_EIA-3216-18_Kemet-A_HandSolder"
SOIC8 = g.SOIC8
MKDS = "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-{n}-5.08_1x0{n}_P5.08mm_Horizontal"


def build_custom():
    g.build_custom()
    keep = {k: g.CUSTOM[k] for k in ("ESP32-C3_SuperMini", "BAV199")}
    g.CUSTOM.clear()
    g.CUSTOM.update(keep)
    g.CUSTOM["LM2596_Module"] = g.mk_ic(
        "LM2596_Module", "MOD", 10.16, 7.62, -7.62,
        [("1", "IN+", "power_in", -12.7, 5.08, 0, False), ("2", "IN-", "passive", -12.7, -5.08, 0, False),
         ("3", "OUT+", "power_out", 12.7, 5.08, 180, False), ("4", "OUT-", "passive", 12.7, -5.08, 180, False)],
        "LM2596S adjustable DC-DC module, set to 5.0 V before soldering", fp=f"{LIB}:LM2596_Module")
    g.CUSTOM["SN65HVD230_Module"] = g.mk_ic(
        "SN65HVD230_Module", "MOD", 7.62, 10.16, -10.16,
        [("1", "3V3", "power_in", -10.16, 7.62, 0, False), ("2", "GND", "power_in", -10.16, -7.62, 0, False),
         ("3", "CTX", "input", -10.16, 2.54, 0, False), ("4", "CRX", "output", -10.16, -2.54, 0, False),
         ("5", "CANL", "passive", 10.16, -2.54, 180, False), ("6", "CANH", "passive", 10.16, 2.54, 180, False)],
        "SN65HVD230 CAN transceiver module, 1x6 header, pin order as on board v1",
        fp=f"{LIB}:SN65HVD230_Module")


class Root(g.Sheet):
    """Уся схема на одному аркуші: він і є кореневим."""

    def __init__(self, title):
        super().__init__("root", title, 1)
        self.path = f"/{g.ROOT_UUID}"

    def write(self):
        note = g.q("Модуль осі v1.1: два колеса, домашнє травлення")
        super().write(root=True)
        p = os.path.join(OUT, PROJECT + ".kicad_sch")
        s = open(p, encoding="utf-8").read()
        s = s.replace(g.q("Осьовий вузол v2 - тестовий варіант для збору даних"), note)
        open(p, "w", encoding="utf-8").write(s)


def channel(s, Y, side, n, J, U):
    """Один канал: датчик -> зарядовий каскад -> підсилювач x3 -> ФНЧ -> АЦП."""
    s.sym("Connector_Generic:Conn_01x02", J, f"KNOCK_{side}", (18, Y), mirror="y", fp=MKDS.format(n=2))
    s.wire((22, Y + 2), (25, Y + 2))
    s.pwr("GND", (25, Y + 2))
    s.wire((22, Y), (36, Y))
    s.lab(f"KNOCK_{side}", (24, Y))
    p = s.ser(C, f"C{n}1", "1n C0G", C0805, (36, Y))
    s.wire(p, (46, Y))
    p = s.ser(R, f"R{n}1", "10k", R1206, (46, Y))
    s.wire(p, (82, Y))
    s.lab(f"SUM_{side}", (54, Y))
    s.sym(f"{LIB}:BAV199", f"D{n}1", "BAV199", (66, Y + 4), mirror="x", fp=g.SOT23,
          ref_at=(-5.5, -3.2), val_at=(0, 3.6))
    s.wire((60, Y + 4), (60, Y + 6))
    s.pwr("GND", (60, Y + 6))
    s.wire((72, Y + 4), (72, Y + 6))
    s.pwr("+3.3VA", (72, Y + 6), rot=180)
    s.sym("Amplifier_Operational:MCP6022", U, "MCP6022", (88, Y + 2), mirror="x", unit=1, fp=SOIC8,
          ref_at=(2.5, 5.2), val_at=(4.5, 7.2))
    s.wire((76, Y), (76, Y - 7), (80, Y - 7))
    p = s.ser(R, f"R{n}2", "4.7M", R1206, (80, Y - 7))
    s.wire(p, (98, Y - 7), (98, Y + 2))
    s.wire((76, Y - 7), (76, Y - 15), (80, Y - 15))
    p = s.ser(C, f"C{n}2", "330p C0G", C0805, (80, Y - 15))
    s.wire(p, (98, Y - 15), (98, Y - 7))
    s.wire((82, Y + 4), (78, Y + 4), (78, Y + 9))
    s.lab("VREF", (78, Y + 9), 270)
    # другий каскад: неінвертувальний, 1 + R13/R14
    s.wire((94, Y + 2), (116, Y + 2))
    s.lab(f"AMP1_{side}", (102, Y + 2))
    s.sym("Amplifier_Operational:MCP6022", U, "MCP6022", (122, Y + 4), unit=2, fp=SOIC8,
          ref_at=(2.5, -5.2), val_at=(4.5, -7.2))
    s.wire((116, Y + 6), (112, Y + 6), (112, Y + 22))
    s.lab(f"INN2_{side}", (112, Y + 11), 90)
    s.wire((112, Y + 14), (118, Y + 14))
    p = s.ser(R, f"R{n}3", "20k 1%", R1206, (118, Y + 14))
    s.wire(p, (134, Y + 14), (134, Y + 4))
    s.wire((112, Y + 22), (118, Y + 22))
    p = s.ser(C, f"C{n}3", "330p C0G", C0805, (118, Y + 22))
    s.wire(p, (134, Y + 22), (134, Y + 14))
    b = s.two(R, f"R{n}4", "10k 1%", R1206, (112, Y + 22), "1", "D", ref_at=(-4.5, -1.27), val_at=(-6, 1.27))
    s.wire(b, (112, b[1] + 1), (118, b[1] + 1))
    s.lab("VREF", (118, b[1] + 1))
    s.wire((128, Y + 4), (142, Y + 4))
    s.lab(f"AMP2_{side}", (136, Y + 4))
    p = s.ser(R, f"R{n}5", "100R", R1206, (142, Y + 4))
    s.wire(p, (166, Y + 4))
    s.hang(C, f"C{n}4", "100n", C1206, (153, Y + 4))
    s.lab(f"ADC_{side}", (166, Y + 4))
    # живлення мікросхеми
    s.sym("Amplifier_Operational:MCP6022", U, "MCP6022", (150, Y - 12), unit=3, fp=SOIC8,
          ref_at=(-5.5, -1.3), val_at=(-7.5, 1.3))
    s.wire((148, Y - 18), (148, Y - 20), (160, Y - 20))
    s.pwr("+3.3VA", (148, Y - 20))
    s.pwr("GND", (148, Y - 6))
    s.hang(C, f"C{n}5", "100n", C1206, (160, Y - 20))


def draw():
    s = Root("TechBIT - модуль осі v1.1: два колеса, MCP6022 на кожне")
    # ---------------------------------------------------------------- живлення
    y = 38
    s.text("ЖИВЛЕННЯ: 12/24 В (до 30 В) -> 5 В -> 3,3 В", (12, 16), 2.2, True)
    s.text("LM2596 перед пайкою виставити на 5,0 В. D1 захищає від переполюсовки, D2 - від викидів бортмережі.\n"
           "D3 не пускає 5 В з USB у LM2596.", (12, 23))
    s.sym("Connector_Generic:Conn_01x04", "J3", "BUS_TOP", (18, y + 2), mirror="y", fp=MKDS.format(n=4))
    s.wire((22, y), (36, y))
    s.lab("VIN", (26, y))
    s.wire((22, y + 2), (26, y + 2))
    s.pwr("GND", (26, y + 2))
    s.wire((22, y + 4), (30, y + 4))
    s.lab("CAN_H", (30, y + 4))
    s.wire((22, y + 6), (30, y + 6))
    s.lab("CAN_L", (30, y + 6))
    # другий клемник шини: ті самі чотири кола, порядок дзеркальний, бо він повернутий до протилежного краю
    s.sym("Connector_Generic:Conn_01x04", "J4", "BUS_BOTTOM", (18, y + 20), mirror="y", fp=MKDS.format(n=4))
    for i, net in enumerate(("CAN_L", "CAN_H", None, "VIN")):
        yy = y + 18 + 2 * i
        s.wire((22, yy), (30 if net else 26, yy))
        if net:
            s.lab(net, (30, yy))
        else:
            s.pwr("GND", (26, yy))
    s.text("J3 і J4 з'єднані між собою: шина й живлення\nідуть крізь плату до наступної осі.", (12, y + 32))
    p = s.ser("Device:D_Schottky", "D1", "SS34", g.SMA, (36, y), pin="2", ref_at=(0, -3.2), val_at=(0, 3.2))
    s.wire(p, (62, y))
    s.lab("VIN_P", (43, y))
    s.pwr("PWR_FLAG", (50, y))
    s.hang("Device:D_Zener", "D2", "SMBJ28A", g.SMB, (55, y))
    s.sym(f"{LIB}:LM2596_Module", "MOD1", "LM2596 5.0V", (72, y + 4))
    s.wire((62, y + 8), (60, y + 8), (60, y + 12))
    s.pwr("GND", (60, y + 12))
    s.wire((82, y + 8), (84, y + 8), (84, y + 12))
    s.pwr("GND", (84, y + 12))
    s.wire((82, y), (88, y))
    s.lab("5V_BUCK", (82, y))
    s.wire((88, y), (90, y))
    p = s.ser("Device:D_Schottky", "D3", "SS34", g.SMA, (90, y), pin="2", ref_at=(0, -3.2), val_at=(0, 3.2))
    s.wire(p, (112, y))
    s.pwr("+5V", (100, y))
    s.pwr("PWR_FLAG", (112, y))
    s.hang(CP, "C1", "10u/16V", TANT, (106, y))
    # аналогове живлення й опорна
    s.text("АНАЛОГОВЕ 3,3 В І ОПОРНА 1,26 В", (124, 16), 2.2, True)
    s.text("АЦП ESP32-C3 міряє до ~2,5 В, тому середину зсунуто з 1,65 В на 1,26 В: запас ±1,26 В.", (124, 21))
    s.pwr("+3V3", (126, y))
    s.wire((126, y), (128, y))
    p = s.ser(R, "R1", "10R", R1206, (128, y))
    s.wire(p, (152, y))
    s.pwr("PWR_FLAG", (138, y))
    s.pwr("+3.3VA", (144, y))
    s.hang(CP, "C2", "10u/16V", TANT, (141, y))
    b = s.two(R, "R2", "100k 1%", R1206, (152, y), "1", "D")
    s.hang(R, "R3", "62k 1%", R1206, b)
    s.wire(b, (178, b[1]))
    s.lab("VREF", (172, b[1]))
    s.hang(CP, "C3", "10u/16V", TANT, (163, b[1]))
    s.hang(C, "C4", "100n", C1206, (178, b[1]))
    # ---------------------------------------------------------------- канали
    s.text("ЛІВЕ КОЛЕСО (J1 -> GPIO2)", (12, 82), 2.2, True)
    channel(s, 104, "L", 1, "J1", "U1")
    s.text("ПРАВЕ КОЛЕСО (J2 -> GPIO3)", (12, 144), 2.2, True)
    channel(s, 166, "R", 2, "J2", "U3")
    s.text("Каскад 1: заряд датчика через 1 нФ, підсилення C11/C12 = 1000/330 = 3, нижня частота 1/(2*pi*4,7 МОм*330 пФ) = 103 Гц (як у v1).\n"
           "Каскад 2: 1 + R13/R14 = 3. Без R14/R24 підсилення 1, тобто рівні старої плати v1; з R14/R24 = 20 кОм підсилення 2.\n"
           "Прошивка: kMvToMmPerSec = 0,045 / 3 = 0,015 і TECHBIT_NODE_HAS_RIGHT_VIB = 1.\n"
           "BAV199 замість BAT54S: витік BAT54S через 4,7 МОм зсуває нуль першого каскаду, особливо на теплі.", (12, 208))
    # ---------------------------------------------------------------- MCU, CAN
    s.text("ESP32-C3 SUPERMINI", (212, 16), 2.2, True)
    s.sym(f"{LIB}:ESP32-C3_SuperMini", "U2", "ESP32-C3_SuperMini", (250, 50))
    left = {16: "+5V", 15: "GND", 14: "+3V3", 12: "ADC_R", 11: "ADC_L"}
    for pin in range(9, 17):
        x, yy = s.P("U2", pin)
        net = left.get(pin)
        if net is None:
            s.nc((x, yy))
        elif net == "GND":
            s.wire((x, yy), (x - 4, yy))
            s.pwr("GND", (x - 4, yy))
        elif net == "+5V":
            s.wire((x, yy), (x - 4, yy))
            s.pwr(net, (x - 4, yy))
        elif net == "+3V3":
            s.wire((x, yy), (x - 10, yy))
            s.pwr(net, (x - 10, yy))
        else:
            s.wire((x, yy), (x - 10, yy))
            s.lab(net, (x - 10, yy), 180)
    right = {7: "CAN_RX", 8: "CAN_TX"}
    for pin in range(1, 9):
        x, yy = s.P("U2", pin)
        if pin in right:
            s.wire((x, yy), (x + 10, yy))
            s.lab(right[pin], (x + 10, yy))
        else:
            s.nc((x, yy))
    s.text("CAN", (212, 88), 2.2, True)
    s.sym(f"{LIB}:SN65HVD230_Module", "MOD2", "SN65HVD230", (250, 104))
    for pin, net in ((3, "CAN_TX"), (4, "CAN_RX")):
        x, yy = s.P("MOD2", pin)
        s.wire((x, yy), (x - 12, yy))
        s.lab(net, (x - 12, yy), 180)
    x, yy = s.P("MOD2", 1)
    s.wire((x, yy), (x - 4, yy))
    s.pwr("+3V3", (x - 4, yy))
    x, yy = s.P("MOD2", 2)
    s.wire((x, yy), (x - 4, yy))
    s.pwr("GND", (x - 4, yy))
    for pin, net in ((5, "CAN_L"), (6, "CAN_H")):
        x, yy = s.P("MOD2", pin)
        s.wire((x, yy), (x + 10, yy))
        s.lab(net, (x + 10, yy))
    s.text("GPIO20/21 - ті самі, що на платі v1.\n"
           "Порядок виводів модуля CAN теж як на v1: 3V3, GND, CTX, CRX, CANL, CANH.", (212, 122))
    s.pwr("PWR_FLAG", (218, 134))
    s.pwr("GND", (218, 134))
    return s


def chan_expected(side, n, J, U, adc_pin):
    return f"""
KNOCK_{side}: {J}.1 C{n}1.1
IN1_{side}: C{n}1.2 R{n}1.1
SUM_{side}: R{n}1.2 D{n}1.3 {U}.2 R{n}2.1 C{n}2.1
AMP1_{side}: {U}.1 R{n}2.2 C{n}2.2 {U}.5
INN2_{side}: {U}.6 R{n}3.1 C{n}3.1 R{n}4.1
AMP2_{side}: {U}.7 R{n}3.2 C{n}3.2 R{n}5.1
ADC_{side}: R{n}5.2 C{n}4.1 U2.{adc_pin}"""


g.EXPECTED = f"""
VIN: J3.1 J4.4 D1.2
VIN_P: D1.1 D2.1 MOD1.1
5V_BUCK: MOD1.3 D3.2
+5V: D3.1 C1.1 U2.16
+3V3: U2.14 R1.1 MOD2.1
+3.3VA: R1.2 C2.1 R2.1 D11.2 D21.2 U1.8 U3.8 C15.1 C25.1
VREF: R2.2 R3.1 C3.1 C4.1 U1.3 U3.3 R14.2 R24.2
CAN_TX: U2.8 MOD2.3
CAN_RX: U2.7 MOD2.4
CAN_L: MOD2.5 J3.4 J4.1
CAN_H: MOD2.6 J3.3 J4.2
GND: J1.2 J2.2 J3.2 J4.3 D2.2 MOD1.2 MOD1.4 C1.2 C2.2 R3.2 C3.2 C4.2 D11.1 D21.1 U1.4 U3.4 C14.2 C24.2 C15.2 C25.2 U2.15 MOD2.2
""" + chan_expected("L", 1, "J1", "U1", 11) + chan_expected("R", 2, "J2", "U3", 12)
g.EXPECTED = "\n".join(x for x in g.EXPECTED.splitlines() if x.strip())
g.EXPECTED_NC = [f"U2.{n}" for n in (1, 2, 3, 4, 5, 6, 9, 10, 13)]


# ---------------------------------------------------------- посадкові місця модулів
def write_footprints():
    d = os.path.join(OUT, f"{LIB}.pretty")
    os.makedirs(d, exist_ok=True)
    f1 = "(effects (font (size 1 1) (thickness 0.15)))"

    def rect(x1, y1, x2, y2, layer, w):
        return (f'\t(fp_rect (start {x1:g} {y1:g}) (end {x2:g} {y2:g}) (stroke (width {w}) (type solid)) '
                f'(fill no) (layer "{layer}"))')

    def pad(n, x, y, sx, sy, drill, shape="circle"):
        rr = " (roundrect_rratio 0.25)" if shape == "roundrect" else ""
        return (f'\t(pad "{n}" thru_hole {shape} (at {x:g} {y:g}) (size {sx:g} {sy:g}) (drill {drill:g}) '
                f'(layers "*.Cu" "*.Mask"){rr})')

    def write(name, descr, body, model, ref_at):
        with open(os.path.join(d, name + ".kicad_mod"), "w", encoding="utf-8") as f:
            f.write(f'(footprint "{name}"\n\t(version 20241229)\n\t(generator "techbit_gen")\n\t(layer "F.Cu")\n'
                    f'\t(descr "{descr}")\n'
                    f'\t(property "Reference" "REF**" (at {ref_at[0]} {ref_at[1]} 0) (layer "F.SilkS") {f1})\n'
                    f'\t(property "Value" "{name}" (at {ref_at[0]} {ref_at[1] + 2} 0) (layer "F.Fab") {f1})\n'
                    f'\t(attr through_hole)\n' + "\n".join(body) + "\n" + model + ")\n")

    def model(name, rz=0):
        return (f'\t(model "${{KIPRJMOD}}/../../archive/v1/3dmodels/{name}" (offset (xyz 0 0 0)) '
                f'(scale (xyz 1 1 1)) (rotate (xyz 0 0 {rz})))\n')

    # ESP32-C3 SuperMini: нумерація як на v1, 1-8 лівий ряд, 9-16 правий знизу вгору, USB-C вгорі
    pads = [pad(i + 1, 0, 2.54 * i, 1.9, 1.9, 0.9, "roundrect" if i == 0 else "circle") for i in range(8)]
    pads += [pad(9 + i, 15.24, 17.78 - 2.54 * i, 1.9, 1.9, 0.9) for i in range(8)]
    write("ESP32-C3_SuperMini", "ESP32-C3 SuperMini in 2x8 sockets, 2.54 mm pitch, rows 15.24 mm apart, USB-C at top",
          pads + [rect(-1.4, -2.4, 16.64, 20.2, "F.SilkS", 0.15), rect(-1.7, -2.7, 16.94, 20.5, "F.CrtYd", 0.05),
                  rect(-1.4, -2.4, 16.64, 20.2, "F.Fab", 0.1)], model("ESP32_C3_SuperMini.wrl"), (7.62, 9))

    # SN65HVD230: гребінка 1x6, модуль 15,5 x 8 мм (як 3D-модель v1)
    pads = [pad(i + 1, 0, 2.54 * i, 1.9, 1.9, 0.9, "roundrect" if i == 0 else "circle") for i in range(6)]
    write("SN65HVD230_Module", "SN65HVD230 CAN module, 1x6 header 2.54 mm, module body 15.5 x 8 mm",
          pads + [rect(-1.8, -1.4, 6.2, 14.1, "F.SilkS", 0.15), rect(-2.05, -1.65, 6.45, 14.35, "F.CrtYd", 0.05),
                  rect(-1.8, -1.4, 6.2, 14.1, "F.Fab", 0.1)], model("SN65HVD230_Module.wrl"), (3.6, 6.35))

    # LM2596: два поширені розміри модуля. Для кожного виводу два отвори:
    #   малий модуль 43 x 21 мм - отвори 40,0 x 17,8 мм (вимір користувача GrabCAD)
    #   великий 48,5 x 23 мм - отвори 44,8 x 19,4 мм (креслення HobbyComponents HCMODU0024)
    # Вхід унизу, вихід угорі, «+» ліворуч. Свердлити лише ту пару, що збіглася з модулем.
    pads = []
    for n, sx, sy in ((1, -1, 1), (2, 1, 1), (3, -1, -1), (4, 1, -1)):
        pads.append(pad(n, sx * 8.9, sy * 20.0, 3.4, 3.4, 1.2, "roundrect" if n == 1 else "circle"))
        pads.append(pad(n, sx * 9.7, sy * 22.4, 3.4, 3.4, 1.2))
    write("LM2596_Module", "LM2596S DC-DC module, holes for the 43x21 mm and the 48.5x23 mm board",
          pads + [rect(-10.5, -21.5, 10.5, 21.5, "F.SilkS", 0.15), rect(-11.6, -24.35, 11.6, 24.35, "F.CrtYd", 0.05),
                  rect(-11.5, -24.25, 11.5, 24.25, "F.Fab", 0.1)], "", (0, 0))
    with open(os.path.join(OUT, "fp-lib-table"), "w", encoding="utf-8") as f:
        f.write(f'(fp_lib_table\n  (version 7)\n  (lib (name "{LIB}")(type "KiCad")'
                f'(uri "${{KIPRJMOD}}/{LIB}.pretty")(options "")(descr "TechBIT v1.1"))\n)\n')


def main():
    os.makedirs(OUT, exist_ok=True)
    build_custom()
    draw().write()
    with open(os.path.join(OUT, f"{LIB}.kicad_sym"), "w", encoding="utf-8") as f:
        f.write('(kicad_symbol_lib\n\t(version 20251024)\n\t(generator "techbit_gen")\n'
                '\t(generator_version "10.0")\n')
        for name in g.CUSTOM:
            f.write(g.dump(g.CUSTOM[name], 1) + "\n")
        f.write(")\n")
    with open(os.path.join(OUT, "sym-lib-table"), "w", encoding="utf-8") as f:
        f.write(f'(sym_lib_table\n  (version 7)\n  (lib (name "{LIB}")(type "KiCad")'
                f'(uri "${{KIPRJMOD}}/{LIB}.kicad_sym")(options "")(descr "TechBIT v1.1"))\n)\n')
    write_footprints()
    pro = os.path.join(OUT, f"{PROJECT}.kicad_pro")
    if not os.path.exists(pro):
        with open(pro, "w", encoding="utf-8") as f:
            json.dump({"meta": {"filename": f"{PROJECT}.kicad_pro", "version": 3}, "sheets": [],
                       "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []}, "text_variables": {}}, f, indent=2)
    print("generated", OUT)
    sys.exit(0 if g.verify() else 1)


if __name__ == "__main__":
    main()
