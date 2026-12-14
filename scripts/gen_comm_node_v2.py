#!/usr/bin/env python3
"""Генератор схеми зв'язкового вузла TechBIT v2 (KiCad 10).

Зв'язковий вузол = осьовий вузол + ESP32-S3 + модем LTE + LoRa + microSD.
Специфікація: v2/docs/comm-node-v2-spec.md.

Скрипт бере з генератора осьового вузла (gen_axle_node_v2.py) клас аркуша, власні
символи й аркуші `afe` і `temp` без змін номіналів, а решту аркушів малює сам:
  power / bus_can / mcu / modem / lora_sd.

Після генерації скрипт перевіряє себе: експортує нетлист через kicad-cli
і порівнює його з таблицею EXPECTED (кожен вивід -> очікуване коло).

Запуск:  python3 v2/scripts/gen_comm_node_v2.py
"""
import copy
import json
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_axle_node_v2 as g  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "kicad", "comm_node_v2"))
PROJECT = "comm_node_v2"
LIB = g.LIB
Q, q, parse, child, mm = g.Q, g.q, g.parse, g.child, g.mm

# --- переналаштовуємо модуль осьового вузла під цей проєкт
g.OUT = OUT
g.PROJECT = PROJECT
g.DATE = "2026-12-10"
g.REV = "A"
g.NS = uuid.UUID("3d0f6a52-8f0b-4a53-9c1d-5b7c1b0a77e1")
g.ROOT_UUID = g.uid("root")
g._pwr_n[0] = 0
g._flg_n[0] = 0

RAILS = {"+24V_BUS", "5V_MOD", "AVDD", "3V3", "VIN_PROT", "MODEM_3V8"}
g.RAILS.clear()
g.RAILS.update(RAILS)
RAIL_ALIAS = {"3V3_P": "3V3"}          # в осьовому вузлі периферійна шина звалась 3V3_P

TITLE_NOTE = "Зв'язковий вузол v2: осьовий вузол + ESP32-S3 + LTE + LoRa + microSD"


class Sheet(g.Sheet):
    def pwr(self, name, at, rot=0):
        super().pwr(RAIL_ALIAS.get(name, name), at, rot)

    def write(self, extra_items=(), root=False):
        self.junctions()
        libs = []
        for lib_id in self.used:
            t = copy.deepcopy(g.get_symbol(lib_id))
            t[1] = Q(lib_id)
            libs.append(g.dump(t, 2))
        head = (f'(kicad_sch\n\t(version {g.SCH_VERSION})\n\t(generator "techbit_gen")\n'
                f'\t(generator_version "10.0")\n\t(uuid "{g.ROOT_UUID if root else self.uuid}")\n'
                f'\t(paper "{self.paper}")\n'
                f'\t(title_block (title "{q(self.title)}") (date "{g.DATE}") (rev "{g.REV}") '
                f'(company "TechBIT") (comment 1 "{q(TITLE_NOTE)}"))\n')
        body = "\t(lib_symbols\n" + "\n".join(libs) + "\n\t)\n"
        body += "\n".join("\t" + it.replace("\n", "\n\t") for it in list(self.items) + list(extra_items))
        tail = "\n\t(sheet_instances (path \"/\" (page \"1\")))\n" if root else "\n"
        tail += "\t(embedded_fonts no)\n)\n"
        with open(os.path.join(OUT, f"{PROJECT}.kicad_sch" if root else self.fname), "w",
                  encoding="utf-8") as f:
            f.write(head + body + tail)

    def stub(self, ref, pin, d, name=None, n=None, glob=None, shape="passive"):
        """Відвід від виводу в напрямку d; на кінці локальна (name) або глобальна (glob) мітка."""
        x, y = self.P(ref, pin)
        if n is None:
            n = 6 if glob else max(4, len(name or "") + 1)
        e = {"L": (x - n, y), "R": (x + n, y), "U": (x, y - n), "D": (x, y + n)}[d]
        self.wire((x, y), e)
        if glob:
            self.glab(glob, e, {"L": 180, "R": 0, "U": 90, "D": 270}[d], shape)
        elif name:
            self.lab(name, e, {"R": 180, "L": 0, "U": 270, "D": 90}[d])
        return e

    def ncp(self, ref, *pins):
        for p in pins:
            self.nc(self.P(ref, p))

    def pull_up(self, ref, value, at, rail="3V3"):
        """Резистор від точки at угору до шини живлення."""
        t = self.two(R, ref, value, R0603, at, "2", "U")
        self.pwr(rail, t)


g.Sheet = Sheet

# ----------------------------------------------------------- посадкові місця
R0402 = "Resistor_SMD:R_0402_1005Metric"
C0402 = "Capacitor_SMD:C_0402_1005Metric"
R0603, R0805, R1206 = g.R0603, g.R0805, g.R1206
C0603, C0805, C1206, C1210 = g.C0603, g.C0805, g.C1206, g.C1210
SMA, SMB, SOT23, SOIC8 = g.SMA, g.SMB, g.SOT23, g.SOIC8
SMC = "Diode_SMD:D_SMC"
SOD123F = "Diode_SMD:D_SOD-123F"
FB0603, FB0805 = g.FB0603, g.FB0805
SOT23_6 = "Package_TO_SOT_SMD:SOT-23-6"
TSOT23_6 = "Package_TO_SOT_SMD:TSOT-23-6"
SOT223 = "Package_TO_SOT_SMD:SOT-223-3_TabPin2"
TSSOP14 = "Package_SO:TSSOP-14_4.4x5mm_P0.65mm"
TSSOP16 = "Package_SO:TSSOP-16_4.4x5mm_P0.65mm"
HSOP8 = "Package_SO:TI_SO-PowerPAD-8_ThermalVias"
LED0603 = "LED_SMD:LED_0603_1608Metric"
SW_FP = "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A"
JP_BRIDGED = "Jumper:SolderJumper-2_P1.3mm_Bridged_RoundedPad1.0x1.5mm"
UFL = "Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical"
ELEC10 = "Capacitor_SMD:CP_Elec_10x10"
TANT_D = "Capacitor_Tantalum_SMD:CP_EIA-7343-31_Kemet-D"
PHX = g.PHX
R, C, L, FB = g.R, g.C, g.L, g.FB
CP, SCH, TVS, LED = "Device:C_Polarized", "Device:D_Schottky", "Device:D_Zener", "Device:LED"
NPN, NMOS_S, NMOS_P = "Transistor_BJT:MMBT3904", "Transistor_FET:2N7002", "Transistor_FET:AO3400A"

# Посадкові місця, яких немає в бібліотеці KiCad. Їх пише gen_comm_node_v2_footprints.py
# у kicad/comm_node_v2/TechBIT_v2.pretty.
FP_TODO = {
    f"{LIB}:SIMCom_A7670_LCC-124": "модем A7670E (124 контакти, креслення в A7672X/A7670X Hardware Design)",
    f"{LIB}:Ai-Thinker_Ra-01SH": "модуль Ra-01SH (посадкове місце з розділу 6.2 специфікації Ai-Thinker)",
    f"{LIB}:Infineon_PG-TDSO-14_EP": "ключ BTT6050-1ERA: корпус 8,65 x 3,9 мм, крок 1,27 мм, термопад 6,4 x 2,65 мм = VS",
}
FP_MODEM, FP_LORA, FP_PROFET = FP_TODO.keys()
# Слот microSD з відкидною кришкою Molex 47219-2001: посадкове місце є в бібліотеці KiCad.
FP_SD = "Connector_Card:microSD_HC_Molex_47219-2001"

# Деталі для монтажу в JLCPCB: номінал у схемі -> (номер LCSC, тип виробника).
# Наявність на складі JLCPCB перевірено 2026-12-10.
g.PARTS.update({
    "SS310": ("C15874", "SS310"),
    "SMCJ36A": ("C151282", "SMCJ36A"),
    "220u/50V": ("C165588", "MVK50V220M10*10"),
    "162k 1%": ("C22815", "0603WAF1623T5E"),
    "15u/3A": ("C177243", "FXL0630-150-M"),
    "10u/5A": ("C475915", "FXL1040-100-M"),
    "TPS54360B": ("C524806", "TPS54360BDDAR"),
    "6.8k": ("C23212", "0603WAF6801T5E"),
    "10n": ("C57112", "0603B103K500NT"),
    "1n": ("C1588", "CL10B102KB8NNNC"),
    "100p": ("C14858", "CL10C101JB8NNNC"),
    "51k 1%": ("C23196", "0603WAF5102T5E"),
    "56k 1%": ("C23206", "0603WAF5602T5E"),
    "15k 1%": ("C22809", "0603WAF1502T5E"),
    "47k": ("C25819", "0603WAF4702T5E"),
    "5.1k": ("C23186", "0603WAF5101T5E"),
    "2.2k": ("C4190", "0603WAF2201T5E"),
    "22R": ("C23345", "0603WAF220JT5E"),
    "AO3400A": ("C20917", "AO3400A"),
    "2N7002": ("C8545", "2N7002"),
    "MMBT3904": ("C20526", "MMBT3904"),
    "TLV1117LV33": ("C15578", "TLV1117LV33DCYR"),
    "TLV6700": ("C2868382", "TLV6700DDCR"),
    "1A/60V": ("C3020148", "BSMD2920-100-60V"),
    "BTT6050-1ERA": ("C534868", "BTT6050-1ERA"),
    "ESP32-S3-WROOM-1U-N16R8": ("C3013946", "ESP32-S3-WROOM-1U-N16R8"),
    "USB-C": ("C165948", "TYPE-C-31-M-12"),
    "USBLC6-2SC6": ("C7519", "USBLC6-2SC6"),
    "TCA9534": ("C783615", "TCA9534PWR"),
    "BOOT": ("C318884", "TS-1187A-B-A-B"),
    "RESET": ("C318884", "TS-1187A-B-A-B"),
    "LED red": ("C2286", "KT-0603R"),
    "LED green": ("C2986059", "19-217/GHC-YR1S2/6T"),
    "LED yellow-green": ("C2289", "KT-0603YG"),
    "Ra-01SH": ("C2764087", "Ra-01SH"),
    "47219-2001": ("C164170", "47219-2001"),
    "A7670E-FASE": ("C7435296", "A7670E-FASE"),
    "TXU0204": ("C4363888", "TXU0204PWR"),
    "NSIM-2-C": ("C29799059", "NSIM-2-C"),
    "U.FL": ("C88374", "U.FL-R-SMT-1(80)"),
    "220R/3A": ("C76818", "MPZ2012S221AT000"),
    "220u/10V": ("C8024", "TAJD227K010RNJ"),
    "SMF5.0A": ("C151296", "SMF5.0A"),
    "ESDA6V1-5SC6": ("C6650", "ESDA6V1-5SC6"),
    "33p/0402": ("C1562", "0402CG330J500NT"),
    "10p/0402": ("C32949", "CL05C100JB5NNNC"),
    "100p/0402": ("C1546", "0402CG101J500NT"),
    "0R/0402": ("C17168", "0402WGF0000TCE"),
})


# ------------------------------------------------------------ власні символи
def box_ic(name, left, right, descr, fp, top=(), bottom=(), stacked=(), nc=(), half_w=10.16,
           datasheet="~"):
    """Прямокутний символ. left/right: [(номер, ім'я, тип) або None] згори вниз, крок 2,54 мм.
    top/bottom: [(номер, ім'я, тип, x_мм)]. stacked: [(номер, на_який_вивід)] - приховані
    виводи того самого кола. nc: [(номер, ім'я)] - приховані виводи «не підключати»."""
    P = 2.54
    n = max(len(left), len(right), 1)
    y0 = P * ((n - 1) // 2)
    top_y = y0 + P * (3 if top else 1)
    bot_y = y0 - P * (n + (2 if bottom else 0))
    pins, pos = [], {}
    for side, x, ang in ((left, -(half_w + P), 0), (right, half_w + P, 180)):
        for i, p in enumerate(side):
            if p:
                pins.append((p[0], p[1], p[2], x, y0 - P * i, ang, False))
                pos[p[0]] = (x, y0 - P * i, ang)
    for num, nm, et, x in top:
        pins.append((num, nm, et, x, top_y + P, 270, False))
        pos[num] = (x, top_y + P, 270)
    for num, nm, et, x in bottom:
        pins.append((num, nm, et, x, bot_y - P, 90, False))
        pos[num] = (x, bot_y - P, 90)
    names = {p[0]: p[1] for p in pins}
    for num, onto in stacked:
        x, y, ang = pos[onto]
        pins.append((num, names[onto], "passive", x, y, ang, True))
    cols = max(1, int((2 * half_w) // P) - 1)
    for k, (num, nm) in enumerate(nc):
        pins.append((num, nm, "no_connect", -half_w + P + P * (k % cols), bot_y + P + P * (k // cols),
                     90, True))
    ref_x = max(t[3] for t in top) + P if top else -half_w
    val_x = max(b[3] for b in bottom) + P if bottom else -half_w
    return g.mk_ic(name, "U", half_w, top_y, bot_y, pins, descr, fp=fp, datasheet=datasheet,
                   ref_x=ref_x, val_x=val_x)


# A7670E-FASE: усі 124 контакти за «A7672X/A7670X Series Hardware Design» V1.03, табл. 7.
A7670_GND = [2, 17, 18, 29, 39, 45, 46, 54, 58, 59, 61, 62, 63, 64, 65, *range(69, 89), 89, 91, 92, 94]
A7670_UNUSED = {
    11: "SPI_CLK", 12: "SPI_CS", 13: "SPI_MOSI", 14: "SPI_MISO", 19: "GPIO1", 20: "MK_IN_3",
    21: "MK_OUT_3", 25: "ADC", 26: "GPIO2", 35: "I2C3_SDA", 36: "I2C3_SCL", 37: "I2C_SDA",
    38: "I2C_SCL", 40: "EAR_P", 41: "EAR_N", 42: "MIC_P", 43: "MIC_N", 44: "MK_OUT_2",
    47: "MK_IN_2", 48: "GPIO3", 49: "UART3_RXD", 50: "UART3_TXD", 51: "VBAT_ADC", 53: "GPIO4",
    67: "MK_OUT_5", 68: "MK_IN_5", 95: "GNSS_TXD", 96: "GNSS_RXD", 97: "VDD_GNSS",
    98: "GNSS_PWRCTL", 99: "VDD_AUX", 100: "1PPS", 101: "LCD_BL_PWM", 102: "LCD_SPI_CLK",
    103: "LCD_SPI_TXD", 104: "LCD_SPI_RXD", 105: "LCD_SPI_CS", 106: "LCD_RST", 107: "LCD_DCX",
    108: "USIM2_DATA", 109: "USIM2_CLK", 110: "USIM2_VDD", 111: "USIM2_RST", 112: "USIM2_DET",
    113: "NC", 114: "NC", 115: "NC", 116: "GNSS_VBKP", 117: "CAM_I2C_SDA", 118: "CAM_I2C_SCL",
    119: "CAM_PWDN", 120: "CAM_RST", 121: "CAM_MCLK", 122: "CAM_SPI_D0", 123: "CAM_SPI_D1",
    124: "CAM_SPI_CLK",
}


def build_custom():
    g.build_custom()
    g.CUSTOM.pop("ESP32-C3_SuperMini", None)
    g.CUSTOM.pop("3V3_P", None)
    for rail in sorted(RAILS):
        if rail in g.CUSTOM:
            continue
        t = copy.deepcopy(g._load_std("power", "+5V"))
        t[1] = Q(rail)
        for e in t:
            if isinstance(e, list) and e[0] == "symbol":
                e[1] = Q(rail + str(e[1])[len("+5V"):])
            if isinstance(e, list) and e[0] == "property":
                if str(e[1]) == "Value":
                    e[2] = Q(rail)
                elif str(e[1]) == "Description":
                    e[2] = q(f'Power symbol creates a global label with name "{rail}"')
        g.CUSTOM[rail] = t

    g.CUSTOM["A7670E"] = box_ic(
        "A7670E",
        left=[("55", "VBAT", "power_in"), None, ("1", "PWRKEY", "input"), ("16", "RESET", "input"),
              None, ("15", "VDD_EXT", "power_out"), ("66", "STATUS", "output"),
              ("52", "NETLIGHT", "output"), None, ("6", "USB_BOOT", "input"), ("24", "VBUS", "passive"),
              ("27", "USB_DP", "bidirectional"), ("28", "USB_DM", "bidirectional"), None,
              ("23", "DEBUG_TXD", "output"), ("22", "DEBUG_RXD", "input")],
        right=[("60", "RF_ANT", "passive"), None, None, None, ("9", "TXD", "output"), ("10", "RXD", "input"),
               ("8", "RTS", "input"), ("7", "CTS", "output"), ("3", "DTR", "input"),
               ("4", "RI", "output"), ("5", "DCD", "output"), None,
               ("30", "USIM1_VDD", "power_out"), ("31", "USIM1_DATA", "bidirectional"),
               ("32", "USIM1_CLK", "output"), ("33", "USIM1_RST", "output"),
               ("34", "USIM1_DET", "input"), None, ("90", "GNSS_ANT", "passive"),
               ("93", "BT_ANT", "passive")],
        bottom=[("2", "GND", "power_in", -7.62)],
        stacked=[("56", "55"), ("57", "55")] + [(str(n), "2") for n in A7670_GND if n != 2],
        nc=[(str(n), nm) for n, nm in A7670_UNUSED.items()],
        half_w=15.24, fp=FP_MODEM,
        descr="SIMCom A7670E-FASE LTE Cat-1 module, LCC+LGA 124 pads. Digital IO 1.8 V; "
              "PWRKEY and RESET are in the VBAT domain. Unused pads are hidden no-connect pins",
        datasheet="https://www.simcom.com/product/A7670X.html")

    g.CUSTOM["BTT6050-1ERA"] = box_ic(
        "BTT6050-1ERA",
        left=[("4", "IN", "input"), None, None, None, None, ("5", "DEN", "input"), None, None, None,
              None, ("6", "IS", "passive")],
        right=[("10", "OUT", "passive")],
        top=[("15", "VS", "power_in", 0)], bottom=[("3", "GND", "passive", 0)],
        stacked=[("11", "10"), ("12", "10")],
        nc=[(n, "NC") for n in ("1", "2", "7", "8", "9", "13", "14")],
        half_w=7.62, fp=FP_PROFET,
        descr="Smart high-side switch 24 V, 50 mOhm, current sense kILIS 1500. "
              "Exposed pad (15) = VS, not GND",
        datasheet="https://www.infineon.com/cms/en/product/power/smart-power-switches/"
                  "high-side-switches/profet-plus-24v/btt6050-1era/")

    g.CUSTOM["TLV6700"] = box_ic(
        "TLV6700",
        left=[("3", "INA+", "input"), None, ("4", "INB-", "input")],
        right=[("1", "OUTA", "open_collector"), None, ("6", "OUTB", "open_collector")],
        top=[("5", "VDD", "power_in", 0)], bottom=[("2", "GND", "power_in", 0)],
        half_w=7.62, fp=TSOT23_6,
        descr="Window comparator with 400 mV reference, open-drain outputs, SOT-23-6 thin (DDC)",
        datasheet="https://www.ti.com/lit/ds/symlink/tlv6700.pdf")

    g.CUSTOM["TXU0204"] = box_ic(
        "TXU0204",
        left=[("2", "A1", "input"), None, ("3", "A2", "input"), None, ("4", "A3Y", "output"), None,
              ("5", "A4Y", "output"), None, ("8", "OE", "input")],
        right=[("13", "B1Y", "output"), None, ("12", "B2Y", "output"), None, ("11", "B3", "input"),
               None, ("10", "B4", "input")],
        top=[("1", "VCCA", "power_in", -5.08), ("14", "VCCB", "power_in", 5.08)],
        bottom=[("7", "GND", "power_in", 0)],
        nc=[("6", "NC"), ("9", "NC")],
        half_w=7.62, fp=TSSOP14,
        descr="4-bit fixed-direction level translator: A1, A2 -> B; B3, B4 -> A. TSSOP-14",
        datasheet="https://www.ti.com/lit/ds/symlink/txu0204.pdf")

    g.CUSTOM["Ra-01SH"] = box_ic(
        "Ra-01SH",
        left=[("15", "NSS", "input"), ("12", "SCK", "input"), ("14", "MOSI", "input"),
              ("13", "MISO", "output"), None, ("4", "RESET", "input"), ("10", "BUSY", "output"),
              ("6", "DIO1", "bidirectional")],
        right=[("1", "ANT", "passive"), None, ("5", "TXEN", "passive"), ("11", "RXEN", "passive"),
               ("7", "DIO2", "bidirectional"), ("8", "DIO3", "bidirectional")],
        top=[("3", "3V3", "power_in", 0)], bottom=[("2", "GND", "power_in", 0)],
        stacked=[("9", "2"), ("16", "2")],
        half_w=10.16, fp=FP_LORA,
        descr="Ai-Thinker Ra-01SH LoRa module, SX1262, 803-930 MHz, +22 dBm, IPEX socket on module",
        datasheet="https://docs.ai-thinker.com/en/Ra-01SH/")


# =================================================================== POWER
def buck(s, X, Y, U_, vin_from, r):
    """TPS54360B у точці (X, Y). vin_from - звідки приходить вхід (на висоті Y-4).
    Повертає точку виходу дроселя."""
    s.sym("Regulator_Switching:TPS54360DDA", U_, "TPS54360B", (X, Y), fp=HSOP8)
    s.wire(vin_from, (X - 8, Y - 4))
    # RT/CLK
    s.wire((X - 8, Y), (X - 20, Y))
    s.hang(R, r["RT"], "162k 1%", R0603, (X - 20, Y))
    # GND і термопад
    s.wire((X - 2, Y + 10), (X, Y + 10))
    s.pwr("GND", (X - 2, Y + 10))
    # BOOT - CB - SW
    s.wire((X + 8, Y - 4), (X + 12, Y - 4), (X + 12, Y - 12))
    p = s.ser(C, r["CB"], "100n", C0603, (X + 12, Y - 12))
    s.wire(p, (X + 20, Y - 12), (X + 20, Y))
    s.wire((X + 8, Y), (X + 28, Y))
    s.lab(r["SW"], (X + 13, Y))
    s.hang(SCH, r["D"], "SS310", SMA, (X + 24, Y))                       # катод угорі
    p = s.ser(L, r["L"], r["Lval"], r["Lfp"], (X + 28, Y), ref_at=(-3.2, -2.6), val_at=(4.2, -2.6))
    # COMP: RC + CC послідовно на землю, CP паралельно
    s.wire((X + 8, Y + 2), (X + 14, Y + 2), (X + 14, Y + 14))
    b = s.two(R, r["RC"], "6.8k", R0603, (X + 14, Y + 14), "1", "D")
    s.hang(C, r["CC"], "10n", C0603, b)
    s.wire((X + 14, Y + 14), (X + 6, Y + 14))
    s.hang(C, r["CP"], "100p", C0603, (X + 6, Y + 14))
    s.lab(r["COMP"], (X + 8.5, Y + 2))
    # FB
    s.wire((X + 8, Y + 6), (X + 16, Y + 6))
    s.lab(r["FB"], (X + 16, Y + 6), 180)
    return p


def fb_divider(s, x, y, fb, rt, rtval, rb, rbval):
    b = s.two(R, rt, rtval, R0603, (x, y), "1", "D")
    s.wire(b, (x, b[1] + 4))
    s.hang(R, rb, rbval, R0603, (x, b[1] + 4))
    s.wire((x, b[1] + 2), (x - 8, b[1] + 2))
    s.lab(fb, (x - 8, b[1] + 2), 0)


def sheet_power():
    s = Sheet("power", "Живлення: 5V_MOD, MODEM_3V8, 3V3, AVDD, VREF", 2)
    # ------------------------------------------------ вхід
    s.text("ВХІД 9-36 В: ЗАХИСТ І ФІЛЬТР", (20, 30), 2.2, True)
    s.text("Запобіжник 3 А стоїть у джгуті, біля роз'єму фури.\n"
           "D1 - захист від переполюсовки. D2 обмежує кидки до ~58 В\n"
           "(TPS54360B і ключ шини витримують 65 В).", (20, 42))
    s.sym("Connector_Generic:Conn_01x03", "J10", "PWR_IN", (24, 60), mirror="y", fp=PHX(3))
    s.wire((28, 60), (32, 60), (32, 64))
    s.pwr("GND", (32, 64))
    s.wire((28, 58), (40, 58))
    s.lab("+24V_IN", (29, 58))
    p = s.ser(SCH, "D1", "SS310", SMA, (40, 58), pin="2")                 # анод зліва
    s.wire(p, (108, 58))
    s.hang(TVS, "D2", "SMCJ36A", SMC, (52, 58))
    s.hang(CP, "C40", "220u/50V", ELEC10, (62, 58))
    s.hang(CP, "C42", "220u/50V", ELEC10, (74, 58))
    s.hang(C, "C41", "100n/100V", C0805, (86, 58))
    s.pwr("VIN_PROT", (96, 58))
    s.pwr("PWR_FLAG", (104, 58))
    # вхід запалення
    s.wire((28, 62), (36, 62), (36, 84), (40, 84))
    s.lab("KL15", (36.5, 84))
    p = s.ser(R, "R59", "100k", R0603, (40, 84))
    s.sym(NPN, "Q4", "MMBT3904", (96, 84), fp=SOT23)
    s.wire(p, s.P("Q4", 1))
    s.lab("KL15_B", (66, 84))
    s.hang(R, "R67", "10k", R0603, (50, 84))
    s.hang(C, "C86", "100n", C0603, (58, 84))
    s.pwr("GND", s.P("Q4", 2))
    s.wire(s.P("Q4", 3), (98, 76))
    s.pull_up("R84", "10k", (98, 76))
    s.wire((98, 78), (104, 78))
    s.glab("KL15_N", (104, 78), 0, "output")
    s.text("KL15 - запалення (необов'язковий вхід). Поріг ~6,5 В.\n"
           "KL15_N = 0, коли запалення ввімкнене.", (20, 98))

    # ------------------------------------------------ понижувач 1
    s.text("ПОНИЖУВАЧ 1: 5V_MOD (датчики, контролер, карта, LoRa, CAN)", (120, 30), 2.2, True)
    s.text("TPS54360B, 600 кГц (RT = 162 кОм). Vout = 0,8 В * (1 + 51/10) = 4,88 В.\n"
           "Компенсацію (6,8 кОм, 10 нФ, 100 пФ) пораховано за формулами даташита під ~30 мкФ на виході,\n"
           "частота зрізу ~25 кГц. Перевірити осцилографом на першій платі.", (120, 42))
    p = s.ser(FB, "FB1", "600R/1A", FB0805, (108, 58))
    s.wire(p, (156, 58))
    s.lab("VIN_F", (115, 58))
    s.hang(C, "C1", "4.7u/100V", C1210, (120, 58))
    s.hang(C, "C2", "4.7u/100V", C1210, (132, 58))
    s.pwr("PWR_FLAG", (142, 58))
    s.tp("TP14", "VIN_F", (150, 58))
    out = buck(s, 164, 62, "U1", (156, 58),
               dict(RT="R40", CB="C46", D="D3", L="L1", Lval="15u/3A",
                    Lfp="Inductor_SMD:L_Changjiang_FXL0630", RC="R43", CC="C47", CP="C48",
                    SW="SW_5V", COMP="COMP_5V", FB="FB_5V"))
    s.ncp("U1", 3)                                                         # EN: внутрішня підтяжка
    s.wire(out, (274, 62))
    fb_divider(s, 210, 62, "FB_5V", "R41", "51k 1%", "R42", "10k 1%")
    s.hang(C, "C4", "22u/10V", C1206, (222, 62))
    s.hang(C, "C5", "22u/10V", C1206, (232, 62))
    s.hang(C, "C49", "22u/10V", C1206, (242, 62))
    s.pwr("5V_MOD", (254, 62))
    s.pwr("PWR_FLAG", (264, 62))
    s.tp("TP1", "5V_MOD", (274, 62))

    # ------------------------------------------------ понижувач 2 (модем)
    s.text("ПОНИЖУВАЧ 2: MODEM_3V8, лише модем", (20, 106), 2.2, True)
    s.text("Vout = 0,8 В * (1 + 56/15) = 3,79 В. EN притягнутий до землі: без команди контролера модем\n"
           "знеструмлений. Коли EN = 0, Q9 відкриває Q5 і той розряджає вихід через 30 Ом (~50 мс).", (20, 114))
    s.pwr("VIN_PROT", (24, 130))
    s.wire((24, 130), (30, 130))
    p = s.ser(FB, "FB7", "600R/1A", FB0805, (30, 130))
    s.wire(p, (84, 130))
    s.lab("VIN_M", (37, 130))
    s.hang(C, "C43", "4.7u/100V", C1210, (42, 130))
    s.hang(C, "C44", "4.7u/100V", C1210, (54, 130))
    s.pwr("PWR_FLAG", (64, 130))
    out = buck(s, 92, 134, "U9", (84, 130),
               dict(RT="R46", CB="C50", D="D10", L="L3", Lval="10u/5A",
                    Lfp="Inductor_SMD:L_Changjiang_FXL1040", RC="R49", CC="C51", CP="C52",
                    SW="SW_3V8", COMP="COMP_3V8", FB="FB_3V8"))
    # EN понижувача 2
    s.wire(s.P("U9", 3), (82, 140), (82, 148), (60, 148), (60, 160))
    s.lab("EN_3V8", (61, 148))
    s.wire((28, 160), (36, 160))
    s.glab("MODEM_PWR_EN", (28, 160), 180, "input")
    p = s.ser(R, "R45", "1k", R0603, (36, 160))
    s.wire(p, (60, 160))
    s.hang(R, "R44", "100k", R0603, (50, 160))
    s.wire(out, (206, 134))
    fb_divider(s, 138, 134, "FB_3V8", "R47", "56k 1%", "R48", "15k 1%")
    s.hang(C, "C53", "22u/10V", C1206, (150, 134))
    s.hang(C, "C54", "22u/10V", C1206, (160, 134))
    s.pwr("MODEM_3V8", (167, 134))
    s.pwr("PWR_FLAG", (179, 134))
    s.tp("TP16", "MODEM_3V8", (188, 134))
    # розряд виходу
    b = s.two(R, "R50", "60.4R 1%", R1206, (196, 134), "1", "D")
    b2 = s.two(R, "R52", "60.4R 1%", R1206, (206, 134), "1", "D")
    s.wire(b, b2)
    s.sym(NMOS_P, "Q5", "AO3400A", (194, 148), fp=SOT23)
    s.wire(b, s.P("Q5", 3))
    s.pwr("GND", s.P("Q5", 2))
    s.sym(NMOS_S, "Q9", "2N7002", (166, 152), fp=SOT23)
    s.wire(s.P("Q5", 1), s.P("Q9", 3))
    s.lab("DISCHG_G", (169, 148))
    s.pull_up("R51", "100k", (184, 148))
    s.pwr("GND", s.P("Q9", 2))
    s.stub("Q9", 1, "L", "EN_3V8", n=8)

    # ------------------------------------------------ V_SYS і 3V3
    s.text("V_SYS І 3V3", (222, 100), 2.2, True)
    s.text("V_SYS = 5V_MOD або USB VBUS (через діоди). Від самого USB\n"
           "працюють контролер, карта, LoRa, MCP9600.\n"
           "U2 - TLV1117LV33 у корпусі SOT-223 (TLV75733P у SOT-23-5 перегрівався б).\n"
           "C58, R53, D12 - місце під іоністор, не запаюємо.", (222, 114))
    s.pwr("5V_MOD", (222, 130))
    s.wire((222, 130), (228, 130))
    p = s.ser(SCH, "D4", "SS14", SMA, (228, 130), pin="2")
    s.wire(p, (272, 130))
    s.wire((224, 142), (228, 142))
    s.glab("VBUS", (224, 142), 180, "input")
    p = s.ser(SCH, "D11", "SS14", SMA, (228, 142), pin="2")
    s.wire(p, (238, 142), (238, 130))
    s.lab("V_SYS", (239, 130))
    s.hang(C, "C55", "22u/10V", C1206, (246, 130))
    s.hang(C, "C56", "100n", C0603, (256, 130))
    s.pwr("PWR_FLAG", (264, 130))
    s.sym("Regulator_Linear:TLV1117-33", "U2", "TLV1117LV33", (278, 130), fp=SOT223)
    assert s.P("U2", 3) == (272, 130)
    s.pwr("GND", s.P("U2", 1))
    s.wire(s.P("U2", 2), (314, 130))
    s.hang(C, "C9", "10u/10V", C0805, (290, 130))
    s.hang(C, "C57", "10u/10V", C0805, (299, 130))
    s.pwr("3V3", (308, 130))
    s.tp("TP4", "3V3", (314, 130))
    # місце під іоністор
    s.wire((300, 148), (312, 148))
    s.pwr("3V3", (306, 148))
    b = s.two(R, "R53", "47R (DNP)", R0603, (300, 148), "1", "D", dnp=True,
              ref_at=(-4.2, -1.27), val_at=(-7.4, 1.27))
    b2 = s.two(SCH, "D12", "SS14", SMA, (312, 148), "1", "D", dnp=True)
    s.wire(b, b2)
    s.hang(CP, "C58", "1F/5.5V (DNP)", "Capacitor_THT:CP_Radial_D13.0mm_P5.00mm", (306, 154), dnp=True,
           ref_at=(-4.2, 2.0), val_at=(-9.5, 4.4))

    # ------------------------------------------------ контроль живлення
    s.text("КОНТРОЛЬ ЖИВЛЕННЯ", (214, 154), 2.2, True)
    s.pwr("VIN_PROT", (218, 166))
    b = s.two(R, "R54", "1M", R0603, (218, 166), "1", "D")
    s.wire(b, (218, 178))
    s.hang(R, "R55", "51k 1%", R0603, (218, 178))
    s.sym(f"{LIB}:TLV6700", "U10", "TLV6700", (246, 178))
    assert s.P("U10", 3) == (238, 176)
    s.wire((218, 176), (238, 176))
    s.lab("PF_DIV", (219, 176))
    s.hang(C, "C59", "1n", C0603, (229, 176))
    x, y = s.P("U10", 4)
    s.wire((x, y), (x - 2, y), (x - 2, y + 8))
    s.pwr("GND", (x - 2, y + 8))
    x, y = s.P("U10", 5)
    s.wire((x, y), (x, y - 6), (x + 9, y - 6))
    s.pwr("3V3", (x, y - 6))
    s.hang(C, "C60", "100n", C0603, (x + 9, y - 6))
    s.pwr("GND", s.P("U10", 2))
    x, y = s.P("U10", 1)
    s.wire((x, y), (x + 22, y))
    s.pull_up("R56", "10k", (x + 14, y))
    s.glab("PFAIL_N", (x + 22, y), 0, "output")
    s.ncp("U10", 6)
    s.pwr("VIN_PROT", (292, 166))
    b = s.two(R, "R57", "100k", R0603, (292, 166), "1", "D")
    s.wire(b, (292, 178))
    s.hang(R, "R58", "6.8k", R0603, (292, 178))
    s.wire((292, 176), (308, 176))
    s.hang(C, "C61", "100n", C0603, (301, 176))
    s.glab("VIN_SENSE", (308, 176), 0, "output")
    s.text("PFAIL_N = 0, коли вхід нижче ~8,1 В (поріг TLV6700 0,4 В).\n"
           "VIN_SENSE = Vin * 0,064 (36 В -> 2,3 В).", (252, 196))

    # ------------------------------------------------ AVDD і VREF (як на осьовому вузлі)
    y = 196
    s.text("АНАЛОГОВЕ ЖИВЛЕННЯ AVDD І ОПОРНА НАПРУГА VREF (як на осьовому вузлі)", (20, 180), 2.2, True)
    s.pwr("5V_MOD", (24, y))
    s.wire((24, y), (30, y))
    p = s.ser(FB, "FB2", "600R", FB0603, (30, y))
    s.wire(p, (88, y))
    s.hang(C, "C13", "10u/10V", C0805, (44, y))
    s.hang(C, "C14", "100n", C0603, (55, y))
    s.pwr("AVDD", (63, y))
    s.pwr("PWR_FLAG", (71, y))
    s.tp("TP2", "AVDD", (79, y))
    b = s.two(R, "R9", "10k 1%", R0603, (88, y), "1", "D")
    s.hang(R, "R10", "10k 1%", R0603, b)
    s.wire(b, (122, b[1]))
    s.hang(C, "C15", "10u/10V", C0805, (98, b[1]))
    s.hang(C, "C16", "100n", C0603, (109, b[1]))
    s.tp("TP3", "VREF", (116, b[1]))
    s.glab("VREF", (122, b[1]), 0, "output")
    s.wire((146, 204), (152, 204), (152, 198))
    s.pwr("GND", (152, 204))
    s.pwr("PWR_FLAG", (152, 198))
    s.tp("TP5", "GND", (146, 204))
    return s


# ================================================================= BUS/CAN
def sheet_bus():
    s = Sheet("bus_can", "Шина: BUS_OUT, CAN, ключ живлення шини", 3)
    s.text("РОЗ'ЄМ ШИНИ BUS_OUT", (20, 30), 2.2, True)
    names = ["+24V_BUS", "GND", "CANH", "CANL", "SHIELD"]
    s.sym("Connector_Generic:Conn_01x05", "J6", "BUS_OUT", (26, 60), mirror="y", fp=PHX(5))
    for i, nm in enumerate(names):
        py = 56 + 2 * i
        s.wire((30, py), (36, py))
        if nm == "+24V_BUS":
            s.wire((36, py), (36, py - 6))
            s.pwr("+24V_BUS", (36, py - 6))
        elif nm == "GND":
            s.wire((36, py), (54, py))
            s.pwr("GND", (54, py))
        elif nm == "SHIELD":
            s.lab("SHIELD", (31, py))
            p = s.ser(R, "R60", "0R", R0603, (36, py), ref_at=(0, 2.4), val_at=(0, 4.2))
            s.wire(p, (46, py))
            s.pwr("GND", (46, py))
        else:
            s.glab(nm, (36, py), 0, "bidirectional")
    s.text("1 = +24 В (після ключа)   2 = GND   3 = CAN_H   4 = CAN_L   5 = екран\n"
           "Зв'язковий вузол - початок шини: екран кабелю садимо на масу тут (R60),\n"
           "на осьовому вузлі екран іде транзитом.", (20, 80))

    s.text("CAN-ТРАНСИВЕР TCAN1042HV (лінія витримує +/-58 В)", (100, 30), 2.2, True)
    s.sym(f"{LIB}:TCAN1042HV", "U3", "TCAN1042HV", (150, 74), fp=SOIC8)
    Y = 74
    s.wire((140, Y - 4), (132, Y - 4))
    s.glab("CAN_TX", (132, Y - 4), 180, "input")
    s.wire((140, Y - 2), (132, Y - 2))
    s.glab("CAN_RX", (132, Y - 2), 180, "output")
    s.wire((140, Y + 2), (110, Y + 2))
    s.pwr("3V3", (110, Y + 2))
    s.hang(C, "C11", "100n", C0603, (116, Y + 2))
    s.wire((140, Y + 4), (134, Y + 4))
    s.hang(R, "R4", "10k", R0603, (134, Y + 4))
    s.lab("STB", (135, Y + 4))
    s.wire((150, Y - 8), (150, Y - 22))
    s.pwr("5V_MOD", (150, Y - 22))
    s.wire((150, Y - 20), (164, Y - 20))
    s.hang(C, "C10", "100n", C0603, (164, Y - 20))
    s.pwr("GND", (150, Y + 8))
    s.wire((160, Y - 2), (170, Y - 2))
    s.lab("CANH_T", (161, Y - 2))
    p = s.ser(R, "R7", "0R", R0603, (170, Y - 2))
    s.wire(p, (240, Y - 2))
    s.wire((160, Y + 2), (170, Y + 2))
    s.lab("CANL_T", (161, Y + 2), 0)
    p = s.ser(R, "R8", "0R", R0603, (170, Y + 2), ref_at=(0, 2.4), val_at=(0, 4.2))
    s.wire(p, (226, Y + 2))
    s.sym("Device:Filter_EMI_CommonMode", "L2", "51uH (DNP)", (173, Y + 20), dnp=True,
          fp="Inductor_SMD:L_CommonModeChoke_Coilank_ACM4532")
    s.wire((169, Y + 18), (164, Y + 18))
    s.lab("CANH_T", (164, Y + 18), 180)
    s.wire((177, Y + 18), (182, Y + 18))
    s.glab("CANH", (182, Y + 18), 0, "bidirectional")
    s.wire((169, Y + 22), (164, Y + 22))
    s.lab("CANL_T", (164, Y + 22), 180)
    s.wire((177, Y + 22), (182, Y + 22))
    s.glab("CANL", (182, Y + 22), 0, "bidirectional")
    s.text("L2 не ставимо. Якщо завад багато: зняти R7, R8 і запаяти L2.", (150, Y + 30))
    s.sym("Power_Protection:NUP2105L", "D5", "NUP2105L", (196, Y + 12), fp=SOT23)
    s.wire((194, Y + 8), (194, Y - 2))
    s.wire((198, Y + 8), (198, Y + 2))
    s.pwr("GND", (196, Y + 16))
    s.wire((206, Y - 2), (206, Y - 10))
    s.glab("CANH", (206, Y - 10), 90, "bidirectional")
    s.wire((212, Y + 2), (212, Y + 12))
    s.glab("CANL", (212, Y + 12), 270, "bidirectional")
    s.tp("TP11", "CANH", (218, Y - 2))
    s.tp("TP12", "CANL", (222, Y + 2), down=True)
    JP = "Jumper:SolderJumper_2_Bridged"
    b = s.two(JP, "JP1", "TERM", JP_BRIDGED, (240, Y - 2), "1", "D")
    b = s.two(R, "R5", "60.4R 1%", R1206, b, "1", "D")
    mid = b
    b = s.two(R, "R6", "60.4R 1%", R1206, b, "1", "D")
    b = s.two(JP, "JP2", "TERM", JP_BRIDGED, b, "1", "D")
    s.wire(b, (226, b[1]), (226, Y + 2))
    s.wire(mid, (256, mid[1]))
    s.hang(C, "C12", "4.7n/100V", C0603, (256, mid[1]))
    s.text("Термінатор 2 x 60,4 Ом + 4,7 нФ.\nJP1 і JP2 замкнені на заводі:\nзв'язковий вузол - кінець шини.",
           (266, Y + 4))

    # ------------------------------------------------ ключ живлення шини
    s.text("КЛЮЧ ЖИВЛЕННЯ ШИНИ: BTT6050-1ERA + запобіжник, що сам відновлюється", (20, 124), 2.2, True)
    s.sym(f"{LIB}:BTT6050-1ERA", "U11", "BTT6050-1ERA", (120, 160))
    x, y = s.P("U11", 15)
    s.wire((x, y), (x, y - 14))
    s.pwr("VIN_PROT", (x, y - 14))
    s.wire((x, y - 10), (x - 16, y - 10))
    s.hang(C, "C87", "100n/100V", C0805, (x - 16, y - 10))
    for pin, y, rs, rpd, net, lbl in ((4, 150, "R74", "R76", "BUS_EN", "SW_IN"),
                                      (5, 160, "R75", "R83", "BUS_DEN", "SW_DEN")):
        assert s.P("U11", pin) == (112, y)
        p = s.ser(R, rs, "10k", R0603, (98, y))
        s.wire(p, (112, y))
        s.lab(lbl, (105, y))
        s.wire((98, y), (80, y))
        s.glab(net, (80, y), 180, "input")
        s.hang(R, rpd, "100k", R0603, (88, y))
    assert s.P("U11", 6) == (112, 170)
    p = s.ser(R, "R78", "47k", R0603, (92, 170))
    s.wire(p, (112, 170))
    s.lab("SW_IS", (99, 170))
    s.hang(R, "R77", "10k", R0603, (106, 170))
    s.wire((92, 170), (42, 170))
    s.hang(C, "C83", "100n", C0603, (84, 170))
    s.sym(f"{LIB}:BAV199", "D17", "BAV199", (58, 166), fp=SOT23)
    assert s.P("D17", 3) == (58, 170)
    x, y = s.P("D17", 1)
    s.wire((x, y), (x - 2, y))
    s.pwr("GND", (x - 2, y))
    x, y = s.P("D17", 2)
    s.wire((x, y), (x + 2, y), (x + 2, y - 4))
    s.pwr("3V3", (x + 2, y - 4))
    s.glab("BUS_IS", (42, 170), 180, "output")
    x, y = s.P("U11", 3)
    b = s.two(R, "R79", "100R", R0603, (x, y), "1", "D")
    s.pwr("GND", b)
    x, y = s.P("U11", 10)
    s.wire((x, y), (150, y))
    s.lab("BUS_SW", (x + 0.5, y))
    s.hang(C, "C84", "4.7n/100V", C0603, (138, y))
    p = s.ser("Device:Polyfuse", "F2", "1A/60V", "Fuse:Fuse_2920_7451Metric", (150, y))
    s.wire(p, (204, y))
    s.hang(TVS, "D18", "SMBJ36A", SMB, (164, y))
    s.hang(C, "C85", "100n/100V", C0805, (176, y))
    s.pwr("+24V_BUS", (188, y))
    s.pwr("PWR_FLAG", (196, y))
    s.tp("TP25", "+24V_BUS", (204, y))
    s.text("Ключ вмикає контролер через розширювач (BUS_EN). Без команди шина вимкнена (R76).\n"
           "Вивід IS віддає струм навантаження / 1500. На R77 = 10 кОм це ~6,5 В/А: 0,5 А = межа АЦП.\n"
           "BUS_DEN вмикає вимірювання. У разі аварії на IS буває до 24 В: R78 і D17 захищають вхід АЦП.\n"
           "Термопад мікросхеми - це VS (не земля!). R79 обмежує струм виводу GND під час кидків напруги.\n"
           "F2 тримає 1 А і розмикається приблизно від 2 А.", (150, 184))
    return s


# ===================================================================== MCU
S3 = "RF_Module:ESP32-S3-WROOM-1"
# ім'я виводу модуля -> (коло, форма глобальної мітки); None = не підключено
S3_NETS = {
    "IO1": ("VIN_SENSE", "input"), "IO2": ("BUS_IS", "input"), "IO3": None,
    "IO4": ("CAN_TX", "output"), "IO5": ("CAN_RX", "input"), "IO6": ("DIAG_1K", "output"),
    "IO7": ("PFAIL_N", "input"), "IO8": ("I2C_SDA", "bidirectional"), "IO9": ("I2C_SCL", "output"),
    "IO10": ("LORA_NSS", "output"), "IO11": ("LORA_MOSI", "output"), "IO12": ("LORA_SCK", "output"),
    "IO13": ("LORA_MISO", "input"), "IO14": ("LORA_BUSY", "input"),
    "IO15": ("I2S_MCLK", "output"), "IO16": ("I2S_BCK", "output"), "IO17": ("I2S_LRCK", "output"),
    "IO18": ("I2S_DIN", "input"), "IO21": ("LORA_DIO1", "input"),
    "IO35": None, "IO36": None, "IO37": None,
    "IO38": ("SD_CLK", "output"), "IO39": ("SD_CMD", "bidirectional"), "IO40": ("SD_D0", "bidirectional"),
    "IO41": ("MDM_TXD_3V3", "input"), "IO42": ("MDM_RXD_3V3", "output"),
    "IO45": None, "IO46": None,
    "IO47": ("MODEM_PWR_EN", "output"), "IO48": ("LED_STAT", "output"),
    "RXD0": ("KL15_N", "input"),
}


def pin_by_name(lib_id):
    out = {}
    for e in g.get_symbol(lib_id):
        if isinstance(e, list) and e[0] == "symbol":
            for p in e:
                if isinstance(p, list) and p[0] == "pin":
                    out.setdefault(str(child(p, "name")[1]), str(child(p, "number")[1]))
    return out


def sheet_mcu():
    s = Sheet("mcu", "Контролер ESP32-S3, USB, розширювач виводів", 6)
    s.text("КОНТРОЛЕР ESP32-S3-WROOM-1U-N16R8", (112, 30), 2.2, True)
    s.text("Антена 2,4 ГГц (BLE) - через роз'єм u.FL на самому модулі.", (112, 36))
    s.sym(S3, "U7", "ESP32-S3-WROOM-1U-N16R8", (160, 100), fp="RF_Module:ESP32-S3-WROOM-1U")
    num = pin_by_name(S3)

    def side(name):
        return "L" if s.P("U7", num[name])[0] < 160 else "R"

    for name, v in S3_NETS.items():
        if v is None:
            s.ncp("U7", num[name])
        else:
            s.stub("U7", num[name], side(name), n=6, glob=v[0], shape=v[1])
    s.stub("U7", num["EN"], side("EN"), "EN", n=6)
    s.stub("U7", num["IO0"], side("IO0"), "BOOT", n=6)
    s.stub("U7", num["USB_D-"], side("USB_D-"), "USB_DN", n=8)
    s.stub("U7", num["USB_D+"], side("USB_D+"), "USB_DP", n=8)
    d = side("TXD0")
    e = s.stub("U7", num["TXD0"], d, "CONSOLE_TX", n=16)
    s.tp("TP15", "CONSOLE_TX", e)
    # живлення модуля
    x, y = s.P("U7", num["3V3"])
    s.wire((x, y), (x, y - 20))
    s.pwr("3V3", (x, y - 20))
    s.wire((x, y - 16), (x + 22, y - 16))
    s.hang(C, "C63", "100n", C0603, (x + 12, y - 16))
    s.hang(C, "C62", "10u/10V", C0805, (x + 22, y - 16))
    s.pwr("GND", s.P("U7", 1))
    s.text("GPIO35-37 зайняті пам'яттю PSRAM модуля, GPIO3/45/46 - виводи конфігурації під час старту: не підключаємо.\n"
           "GPIO47 (MODEM_PWR_EN) напряму вмикає понижувач модема, без I2C.\n"
           "GPIO44 (RXD0) - вхід запалення KL15_N. GPIO43 (TXD0) - консоль на тест-паді TP15.\n"
           "VIN_SENSE і BUS_IS сидять на АЦП1 (АЦП2 не працює, поки ввімкнене радіо).", (112, 152))

    # ---------------- EN і BOOT
    s.text("СКИДАННЯ І РЕЖИМ ПРОШИВКИ", (20, 30), 2.2, True)
    for ref_r, ref_sw, ref_c, name, y in (("R61", "SW1", "C64", "EN", 56), ("R62", "SW2", None, "BOOT", 86)):
        s.pull_up(ref_r, "10k", (36, y))
        s.wire((36, y), (56, y))
        s.lab(name, (42, y))
        s.sym("Switch:SW_Push", ref_sw, "RESET" if name == "EN" else "BOOT", (60, y), fp=SW_FP)
        s.wire((64, y), (70, y), (70, y + 4))
        s.pwr("GND", (70, y + 4))
        if ref_c:
            s.hang(C, ref_c, "1u", C0603, (48, y))
        else:
            s.tp("TP13", "BOOT", (48, y), down=True)

    # ---------------- USB-C
    s.text("USB-C: ПРОШИВКА І КОНСОЛЬ", (20, 110), 2.2, True)
    s.sym("Connector:USB_C_Receptacle_USB2.0_16P", "J11", "USB-C", (40, 146),
          fp="Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12")
    Y = 146
    s.wire((52, Y - 12), (62, Y - 12))
    s.glab("VBUS", (62, Y - 12), 0, "output")
    s.pwr("PWR_FLAG", (57, Y - 12))
    s.wire((52, Y - 8), (58, Y - 8))
    s.lab("CC1", (58, Y - 8), 180)
    s.wire((52, Y - 6), (58, Y - 6))
    s.lab("CC2", (58, Y - 6), 180)
    s.wire((52, Y - 2), (56, Y - 2), (56, Y), (52, Y))
    s.wire((56, Y - 2), (70, Y - 2))
    s.lab("USB_CON_DN", (70, Y - 2), 180)
    s.wire((52, Y + 2), (56, Y + 2), (56, Y + 4), (52, Y + 4))
    s.wire((56, Y + 4), (70, Y + 4))
    s.lab("USB_CON_DP", (70, Y + 4), 180)
    s.nc((52, Y + 10))
    s.nc((52, Y + 12))
    s.wire((34, Y + 18), (40, Y + 18))
    s.pwr("GND", (40, Y + 18))
    for x, ref, net in ((64, "R63", "CC1"), (76, "R64", "CC2")):
        s.wire((x, Y + 14), (x + 6, Y + 14))
        s.lab(net, (x, Y + 14))
        s.hang(R, ref, "5.1k", R0603, (x + 6, Y + 14))
    s.sym("Power_Protection:USBLC6-2SC6", "U12", "USBLC6-2SC6", (92, 178), fp=SOT23_6)
    s.stub("U12", 1, "L", "USB_CON_DN", n=12)
    s.stub("U12", 3, "L", "USB_CON_DP", n=12)
    s.stub("U12", 6, "R", "USB_DN", n=8)
    s.stub("U12", 4, "R", "USB_DP", n=8)
    s.stub("U12", 5, "U", n=4, glob="VBUS", shape="input")
    s.pwr("GND", s.P("U12", 2))

    # ---------------- розширювач виводів
    s.text("РОЗШИРЮВАЧ ВИВОДІВ TCA9534 (0x20)", (228, 30), 2.2, True)
    s.sym("Interface_Expansion:TCA9534", "U13", "TCA9534", (262, 66), fp=TSSOP16)
    s.stub("U13", 14, "L", n=6, glob="I2C_SCL", shape="input")
    s.stub("U13", 15, "L", n=6, glob="I2C_SDA", shape="bidirectional")
    s.ncp("U13", 13, 11, 12)
    for pin in (1, 2, 3):
        x, y = s.P("U13", pin)
        s.wire((x, y), (x - 4, y))
    x, y = s.P("U13", 1)
    s.wire((x - 4, y), (x - 4, y + 8))
    s.pwr("GND", (x - 4, y + 8))
    s.pwr("GND", s.P("U13", 8))
    x, y = s.P("U13", 16)
    s.wire((x, y), (x, y - 12))
    s.pwr("3V3", (x, y - 12))
    s.wire((x, y - 8), (x + 14, y - 8))
    s.hang(C, "C65", "100n", C0603, (x + 14, y - 8))
    for pin, net, shape in ((4, "MODEM_PWRKEY", "output"), (5, "MODEM_RESET", "output"),
                            (6, "BUS_EN", "output"), (7, "BUS_DEN", "output"),
                            (9, "LORA_NRST", "output"), (10, "MODEM_STATUS", "input")):
        s.stub("U13", pin, "R", n=6, glob=net, shape=shape)
    s.text("Після ввімкнення всі виводи TCA9534 - входи. Стан за замовчуванням задають\n"
           "резистори біля споживачів: модем і ключ шини вимкнені, LoRa не в скиданні.\n"
           "P5 - вхід: модем увімкнувся (STATUS). P6, P7 - запас.", (224, 88))

    # ---------------- світлодіоди
    s.text("СВІТЛОДІОДИ", (224, 104), 2.2, True)
    s.wire((228, 118), (234, 118))
    s.glab("LED_STAT", (228, 118), 180, "input")
    p = s.ser(R, "R65", "1k", R0603, (234, 118))
    s.wire(p, (246, 118))
    p = s.ser(LED, "D13", "LED green", LED0603, (246, 118), pin="2")
    s.wire(p, (258, 118), (258, 120))
    s.pwr("GND", (258, 120))
    s.pwr("3V3", (228, 132))
    s.wire((228, 132), (234, 132))
    p = s.ser(R, "R66", "2.2k", R0603, (234, 132))
    s.wire(p, (246, 132))
    p = s.ser(LED, "D14", "LED red", LED0603, (246, 132), pin="2")
    s.wire(p, (258, 132), (258, 134))
    s.pwr("GND", (258, 134))
    s.text("D13 - стан (керує контролер), D14 - живлення 3V3.\nСвітлодіод мережі модема - на аркуші modem.",
           (224, 146))

    # ---------------- тест-пади й кріплення
    s.text("ТЕСТ-ПАДИ: I2S, UART модема, PFAIL", (224, 160), 2.2, True)
    for i, (ref, net) in enumerate((("TP8", "I2S_BCK"), ("TP9", "I2S_LRCK"), ("TP10", "I2S_DIN"),
                                    ("TP26", "MDM_TXD_3V3"), ("TP27", "MDM_RXD_3V3"), ("TP24", "PFAIL_N"))):
        x, y = 230 + 28 * (i % 3), 174 + 14 * (i // 3)
        s.tp(ref, net, (x, y))
        s.wire((x, y), (x + 4, y))
        s.glab(net, (x + 4, y), 0, "passive")
    s.text("КРІПЛЕННЯ ПЛАТИ: 4 отвори M3", (120, 176), 2.2, True)
    for i in range(4):
        s.sym("Mechanical:MountingHole", f"H{i + 1}", "M3", (126 + 12 * i, 190),
              fp="MountingHole:MountingHole_3.2mm_M3")
    return s


# ================================================================ LORA + SD
def sheet_lora_sd():
    s = Sheet("lora_sd", "Радіо LoRa 868 МГц (Ra-01SH) і карта microSD", 8)
    s.text("РАДІО LoRa: Ra-01SH (SX1262, 868 МГц, до +22 дБм)", (20, 30), 2.2, True)
    s.sym(f"{LIB}:Ra-01SH", "U16", "Ra-01SH", (90, 90))
    for pin, net, shape in ((15, "LORA_NSS", "input"), (12, "LORA_SCK", "input"),
                            (14, "LORA_MOSI", "input"), (13, "LORA_MISO", "output"),
                            (10, "LORA_BUSY", "output"), (6, "LORA_DIO1", "output")):
        s.stub("U16", pin, "L", n=6, glob=net, shape=shape)
    x, y = s.P("U16", 4)
    s.wire((x, y), (x - 34, y))
    s.glab("LORA_NRST", (x - 34, y), 180, "input")
    s.pull_up("R85", "10k", (x - 28, y))
    s.ncp("U16", 1, 5, 11, 7, 8)
    x, y = s.P("U16", 3)
    s.wire((x, y), (x, y - 12))
    s.pwr("3V3", (x, y - 12))
    s.wire((x, y - 8), (x + 30, y - 8))
    s.hang(C, "C66", "10u/10V", C0805, (x + 20, y - 8))
    s.hang(C, "C67", "100n", C0603, (x + 30, y - 8))
    s.pwr("GND", s.P("U16", 2))
    s.text("Антена - через роз'єм IPEX (u.FL) на самому модулі, вивід ANT (1) лишаємо вільним.\n"
           "Перемикач прийом/передача всередині модуля керується виводом DIO2 мікросхеми SX1262:\n"
           "у прошивці ввімкнути SetDIO2AsRfSwitchCtrl. TXEN, RXEN, DIO2, DIO3 не підключаємо.\n"
           "У модулі звичайний кварц, не TCXO: SetDIO3AsTcxoCtrl не викликати.\n"
           "Скидання (LORA_NRST) - з розширювача TCA9534, R85 тримає модуль поза скиданням.\n"
           "SPI: NSS = GPIO10, MOSI = 11, SCK = 12, MISO = 13. BUSY = GPIO14, DIO1 = GPIO21.\n"
           "Частота 869,525 МГц (піддіапазон 869,4-869,65 МГц: до 10 % часу в ефірі).", (20, 124))

    s.text("КАРТА microSD: SDMMC, 1 біт", (170, 30), 2.2, True)
    s.sym("Connector:Micro_SD_Card", "J12", "47219-2001", (250, 80), fp=FP_SD)
    for pin, net in ((1, "SD_D2"), (2, "SD_D3"), (5, "SD_CLK_R"), (8, "SD_D1")):
        s.stub("J12", pin, "L", net, n=10)
    s.stub("J12", 3, "L", n=10, glob="SD_CMD", shape="bidirectional")
    s.stub("J12", 7, "L", n=10, glob="SD_D0", shape="bidirectional")
    x, y = s.P("J12", 4)
    s.wire((x, y), (x - 30, y), (x - 30, 62))
    s.pwr("3V3", (x - 30, 62))
    s.wire((x - 30, 66), (x - 46, 66))
    s.hang(C, "C68", "10u/10V", C0805, (x - 38, 66))
    s.hang(C, "C69", "100n", C0603, (x - 46, 66))
    x, y = s.P("J12", 6)
    s.wire((x, y), (x - 26, y), (x - 26, 100))
    s.pwr("GND", (x - 26, 100))
    x, y = s.P("J12", "SH")
    s.wire((x, y), (x + 4, y), (x + 4, y + 4))
    s.pwr("GND", (x + 4, y + 4))
    # підтяжки
    s.pwr("3V3", (180, 128))
    s.wire((180, 128), (228, 128))
    pulls = [("R69", "SD_CMD", True), ("R70", "SD_D0", True), ("R71", "SD_D1", False),
             ("R72", "SD_D2", False), ("R73", "SD_D3", False)]
    for i, (ref, net, glob) in enumerate(pulls):
        x = 188 + 10 * i
        b = s.two(R, ref, "10k", R0603, (x, 128), "1", "D")
        s.wire(b, (x, 142))
        if glob:
            s.glab(net, (x, 142), 270, "bidirectional")
        else:
            s.lab(net, (x, 142), 90)
    # демпфувальний резистор на тактовому сигналі
    s.wire((252, 132), (258, 132))
    s.glab("SD_CLK", (252, 132), 180, "input")
    p = s.ser(R, "R68", "33R", R0603, (258, 132))
    s.wire(p, (276, 132))
    s.lab("SD_CLK_R", (276, 132), 180)
    s.text("Слот Molex 47219-2001 з відкидною кришкою: карта не вискочить від вібрації.\n"
           "Підтяжки 10 кОм на CMD і на всіх лініях даних, також на невикористаних D1-D3.\n"
           "Режим SDMMC 1 біт: CLK = GPIO38, CMD = GPIO39, D0 = GPIO40. R68 ставимо біля контролера.",
           (170, 166))
    return s


# =================================================================== MODEM
def npn_sw(s, x, y, q_, rb, rbe, ctrl, glob=True):
    """Ключ на MMBT3904: база через 4,7 кОм, 47 кОм база-емітер. Повертає точку колектора."""
    s.sym(NPN, q_, "MMBT3904", (x, y), fp=SOT23)
    s.pwr("GND", s.P(q_, 2))
    p = s.ser(R, rb, "4.7k", R0603, (x - 18, y))
    s.wire(p, s.P(q_, 1))
    s.hang(R, rbe, "47k", R0603, (x - 8, y))
    s.wire((x - 18, y), (x - 26, y))
    if glob:
        s.glab(ctrl, (x - 26, y), 180, "input")
    else:
        s.lab(ctrl, (x - 26, y), 0)
    return s.P(q_, 3)


def sheet_modem():
    s = Sheet("modem", "Модем LTE A7670E-FASE, SIM, антена", 7)
    s.text("МОДЕМ LTE Cat-1 A7670E-FASE", (130, 68), 2.2, True)
    s.sym(f"{LIB}:A7670E", "U14", "A7670E-FASE", (160, 104))
    for pin, net in ((55, "VBAT"), (1, "PWRKEY"), (16, "MDM_RST"), (15, "VDD_1V8"), (66, "MDM_STATUS"),
                     (52, "NETLIGHT"), (6, "USB_BOOT"), (24, "MDM_VBUS"), (27, "MDM_DP"),
                     (28, "MDM_DM"), (23, "MDM_DBG")):
        s.stub("U14", pin, "L", net, n=12)
    for pin, net in ((9, "MDM_TXD"), (10, "MDM_RXD"), (30, "SIM_VDD"), (31, "USIM_DATA"),
                     (32, "USIM_CLK"), (33, "USIM_RST")):
        s.stub("U14", pin, "R", net, n=12)
    s.ncp("U14", 22, 8, 7, 3, 4, 5, 34, 90, 93)
    s.pwr("GND", s.P("U14", 2))
    # антена LTE
    x, y = s.P("U14", 60)
    s.wire((x, y), (x + 8, y))
    s.lab("RF_ANT", (x + 0.5, y))
    p = s.ser(C, "C80", "100p/0402", C0402, (x + 8, y))
    s.wire(p, (x + 24, y))
    s.hang(C, "C81", "DNP", C0402, (x + 18, y), dnp=True)
    p = s.ser(R, "R80", "0R/0402", R0402, (x + 24, y))
    s.wire(p, (x + 40, y))
    s.hang(C, "C82", "DNP", C0402, (x + 34, y), dnp=True)
    s.sym("Connector:Conn_Coaxial", "J14", "U.FL", (x + 44, y), fp=UFL)
    s.pwr("GND", s.P("J14", 2))
    s.text("Антена LTE: доріжка 50 Ом, до 20 мм.\nC81, C82 - місце під узгодження.", (x + 8, y - 8))

    # ---------------- живлення VBAT
    s.text("ЖИВЛЕННЯ МОДЕМА VBAT (3,4-4,2 В, імпульси до 2 А)", (20, 30), 2.2, True)
    s.pwr("MODEM_3V8", (24, 50))
    s.wire((24, 50), (30, 50))
    p = s.ser(FB, "FB8", "220R/3A", FB0805, (30, 50))
    s.wire(p, (116, 50))
    s.lab("VBAT", (37, 50))
    s.hang(CP, "C70", "220u/10V", TANT_D, (46, 50))
    s.hang(CP, "C71", "220u/10V", TANT_D, (58, 50))
    s.hang(C, "C72", "1u", C0603, (70, 50))
    s.hang(C, "C73", "100n", C0603, (78, 50))
    s.hang(C, "C74", "33p/0402", C0402, (87, 50))
    s.hang(C, "C75", "10p/0402", C0402, (98, 50))
    s.hang(TVS, "D15", "SMF5.0A", SOD123F, (109, 50))
    s.pwr("PWR_FLAG", (116, 50))

    # ---------------- керування
    s.text("КЕРУВАННЯ: PWRKEY, RESET, СВІТЛОДІОД МЕРЕЖІ", (20, 70), 2.2, True)
    cpt = npn_sw(s, 62, 90, "Q6", "R86", "R87", "MODEM_PWRKEY")
    s.wire(cpt, (cpt[0], 82), (cpt[0] + 10, 82))
    s.lab("PWRKEY", (cpt[0] + 10, 82), 180)
    cpt = npn_sw(s, 62, 116, "Q7", "R88", "R89", "MODEM_RESET")
    s.wire(cpt, (cpt[0], 108), (cpt[0] + 10, 108))
    s.lab("MDM_RST", (cpt[0] + 10, 108), 180)
    cpt = npn_sw(s, 62, 146, "Q8", "R90", "R91", "NETLIGHT", glob=False)
    s.wire((30, 136), (36, 136))
    s.lab("VBAT", (30, 136), 0)
    p = s.ser(R, "R92", "2.2k", R0603, (36, 136))
    s.wire(p, (46, 136))
    p = s.ser(LED, "D16", "LED yellow-green", LED0603, (46, 136), pin="2")
    s.wire(p, (cpt[0], 136), cpt)
    s.text("PWRKEY і RESET активні низьким рівнем, усередині модуля підтягнуті до VBAT.\n"
           "Увімкнення: PWRKEY на 50 мс (MODEM_PWRKEY = 1). Вимкнення: PWRKEY на 2,5 с або AT+CPOF,\n"
           "лише потім знімати MODEM_PWR_EN. RESET - тільки аварійно (2,5 с).\n"
           "Без конденсаторів на PWRKEY і RESET: з ними модем вмикається сам.", (20, 164))

    # ---------------- узгодження рівнів
    s.text("УЗГОДЖЕННЯ РІВНІВ 1,8 В <-> 3,3 В", (226, 30), 2.2, True)
    s.sym(f"{LIB}:TXU0204", "U15", "TXU0204", (256, 66))
    s.stub("U15", 2, "L", "MDM_TXD", n=10)
    s.stub("U15", 3, "L", "MDM_STATUS", n=12)
    s.stub("U15", 4, "L", "MDM_RXD", n=10)
    s.ncp("U15", 5)
    s.stub("U15", 8, "L", "VDD_1V8", n=10)
    x, y = s.P("U15", 1)
    s.wire((x, y), (x, y - 10), (x - 12, y - 10))
    s.lab("VDD_1V8", (x - 11, y - 10), 0)
    s.hang(C, "C76", "100n", C0603, (x - 12, y - 10))
    x, y = s.P("U15", 14)
    s.wire((x, y), (x, y - 14))
    s.pwr("3V3", (x, y - 14))
    s.wire((x, y - 10), (x + 10, y - 10))
    s.hang(C, "C77", "100n", C0603, (x + 10, y - 10))
    s.pwr("GND", s.P("U15", 7))
    x, y = s.P("U15", 13)
    s.wire((x, y), (x + 38, y))
    s.glab("MDM_TXD_3V3", (x + 38, y), 0, "output")
    s.pull_up("R81", "10k", (x + 24, y))
    x, y = s.P("U15", 12)
    s.wire((x, y), (x + 38, y))
    s.glab("MODEM_STATUS", (x + 38, y), 0, "output")
    s.hang(R, "R82", "100k", R0603, (x + 32, y))
    s.stub("U15", 11, "R", n=6, glob="MDM_RXD_3V3", shape="input")
    x, y = s.P("U15", 10)
    s.wire((x, y), (x + 4, y), (x + 4, y + 8))
    s.pwr("GND", (x + 4, y + 8))
    s.text("TXU0204: A1, A2 -> B (від модема), B3, B4 -> A (до модема). Живлення сторони A дає сам модем\n"
           "(VDD_EXT 1,8 В). Коли модем вимкнений, виходи TXU0204 від'єднані: R81 і R82 тримають рівні,\n"
           "а контролер не підживлює модем через лінії UART.", (232, 96))

    # ---------------- SIM
    s.text("SIM: nano-SIM, лоток з фіксатором", (226, 110), 2.2, True)
    s.sym("Connector:SIM_Card_Shielded", "J13", "NSIM-2-C", (290, 132),
          fp="Connector_Card:nanoSIM_Hinged_CUI_NSIM-2-C")
    x, y = s.P("J13", 1)
    s.wire((x, y), (x - 34, y))
    s.lab("SIM_VDD", (x - 34, y), 0)
    s.hang(C, "C78", "100n", C0603, (x - 24, y))
    s.stub("J13", 2, "L", "SIM_RST", n=10)
    s.stub("J13", 3, "L", "SIM_CLK", n=10)
    gx, gy = s.P("J13", 5)
    s.wire((gx, gy), (x - 24, gy))
    s.ncp("J13", 6)
    s.stub("J13", 7, "L", "SIM_IO", n=10)
    x, y = s.P("J13", "SH")
    s.wire((x, y), (x - 4, y), (x - 4, y + 4))
    s.pwr("GND", (x - 4, y + 4))
    for i, (ref, a, b) in enumerate((("R93", "USIM_RST", "SIM_RST"), ("R94", "USIM_CLK", "SIM_CLK"),
                                     ("R95", "USIM_DATA", "SIM_IO"))):
        y = 156 + 7 * i
        s.wire((228, y), (240, y))
        s.lab(a, (228, y), 0)
        p = s.ser(R, ref, "22R", R0603, (240, y))
        s.wire(p, (256, y))
        s.lab(b, (256, y), 180)
    s.sym("Power_Protection:ESDA6V1-5SC6", "U17", "ESDA6V1-5SC6", (290, 174), fp=SOT23_6)
    for pin, net in ((1, "SIM_VDD"), (3, "SIM_RST"), (4, "SIM_CLK"), (5, "SIM_IO")):
        s.stub("U17", pin, "U", net, n=9)
    s.ncp("U17", 6)
    s.pwr("GND", s.P("U17", 2))
    s.text("R93-R95 і U17 ставимо біля лотка.\nUSIM1_DET не підключаємо: лоток з кришкою,\nкарту на ходу не міняють.",
           (226, 190))

    # ---------------- тест-пади
    s.text("ТЕСТ-ПАДИ: оновлення прошивки модема через USB, журнал", (104, 150), 2.2, True)
    tps = (("TP17", "MDM_VBUS"), ("TP18", "MDM_DP"), ("TP19", "MDM_DM"), ("TP20", "USB_BOOT"),
           ("TP21", "MDM_DBG"), ("TP22", "VDD_1V8"))
    for i, (ref, net) in enumerate(tps):
        x = 108 + 16 * i
        s.tp(ref, net, (x, 166))
        s.wire((x, 166), (x + 11, 166))
        s.lab(net, (x + 11, 166), 180)
    s.hang(C, "C79", "1u", C0603, (108 + 16 * 5 + 11, 166))
    s.tp("TP23", "GND", (108 + 16 * 6 + 6, 166))
    s.pwr("GND", (108 + 16 * 6 + 6, 166))
    s.text("USB_BOOT не можна тягнути до землі під час увімкнення (це вхід у режим заливки).\n"
           "Для оновлення: замкнути USB_BOOT на GND, подати живлення, підключити USB до TP17-TP19.\n"
           "Невикористані контакти модема (GNSS, Bluetooth, звук, камера, дисплей, друга SIM) лишаємо вільними.",
           (104, 186))
    return s


# ==================================================================== ROOT
def write_root(sheets):
    root = Sheet("root", "TechBIT - зв'язковий вузол v2", 1)
    g.ALL_SHEETS.remove(root)
    root.text("TechBIT - ЗВ'ЯЗКОВИЙ ВУЗОЛ v2 (плата з ESP32-S3)", (20, 28), 4, True)
    root.text("Стоїть на задній осі тягача і на першій осі причепа. Робить усе, що й осьовий вузол\n"
              "(вібрація і температура двох коліс), і додатково: LTE-модем із SIM, радіо LoRa 868 МГц\n"
              "між тягачем і причепом, запис на карту microSD, BLE до дисплея водія.\n"
              "По CAN-кабелю живить і слухає осьовий вузол на ESP32-C3.", (20, 48), 1.8)
    pos = [(20, 60), (120, 60), (220, 60), (20, 116), (120, 116), (220, 116), (20, 172)]
    descr = {
        "power": "Вхід 9-36 В, захист,\nTPS54360B -> 5V_MOD,\nTPS54360B -> MODEM_3V8,\n3V3, AVDD, VREF,\nPFAIL_N, VIN_SENSE, KL15",
        "bus_can": "BUS_OUT, TCAN1042HV,\nтермінатор JP1 + JP2,\nключ шини BTT6050-1ERA\nз вимірюванням струму",
        "afe": "KNOCK_L / KNOCK_R,\nMCP6022 (заряд),\nPCM1808 (I2S),\nдіагностика обриву",
        "temp": "TC_L / TC_R,\nMCP9600 x2 (I2C),\nфільтр і зміщення",
        "mcu": "ESP32-S3-WROOM-1U,\nUSB-C, TCA9534,\nкнопки, світлодіоди",
        "modem": "A7670E-FASE (LTE Cat-1),\nnano-SIM, антена u.FL,\nTXU0204 1,8 <-> 3,3 В",
        "lora_sd": "Ra-01SH (SX1262),\nкарта microSD (SDMMC)",
    }
    boxes = []
    for sh, (x, y) in zip(sheets, pos):
        w, h = 70, 40
        boxes.append(
            f'(sheet (at {mm(x)} {mm(y)}) (size {mm(w)} {mm(h)}) (exclude_from_sim no) (in_bom yes) '
            f'(on_board yes) (dnp no) (stroke (width 0.1524) (type solid)) '
            f'(fill (color 255 255 194 0.3)) (uuid "{sh.symuuid}")\n'
            f'(property "Sheetname" "{sh.key}" (at {mm(x)} {mm(y - 0.6)} 0) (show_name no) '
            f'(do_not_autoplace no) (effects (font (size 1.6 1.6) (bold yes)) (justify left bottom)))\n'
            f'(property "Sheetfile" "{sh.fname}" (at {mm(x)} {mm(y + h + 0.6)} 0) (show_name no) '
            f'(do_not_autoplace no) (effects (font (size 1.27 1.27)) (justify left top)))\n'
            f'(instances (project "{PROJECT}" (path "/{g.ROOT_UUID}" (page "{sh.page}")))))')
        root.text(descr[sh.key], (x + 3, y + 30), 1.6)
    root.text("Кола між аркушами (глобальні мітки):\n"
              "живлення: VIN_PROT, 5V_MOD, MODEM_3V8, 3V3, AVDD, VREF, +24V_BUS, VBUS, GND\n"
              "контроль: PFAIL_N, VIN_SENSE, KL15_N, MODEM_PWR_EN, BUS_IS\n"
              "шина: CANH, CANL, CAN_TX, CAN_RX; розширювач: BUS_EN, BUS_DEN, LORA_NRST,\n"
              "      MODEM_PWRKEY, MODEM_RESET, MODEM_STATUS\n"
              "АЦП: I2S_MCLK, I2S_BCK, I2S_LRCK, I2S_DIN, DIAG_1K; термопари і розширювач: I2C_SDA, I2C_SCL\n"
              "модем: MDM_TXD_3V3, MDM_RXD_3V3; LoRa: LORA_NSS/SCK/MOSI/MISO/BUSY/DIO1; карта: SD_CLK, SD_CMD, SD_D0",
              (104, 196), 1.6)
    root.text("Специфікація: v2/docs/comm-node-v2-spec.md. Генератор: v2/scripts/gen_comm_node_v2.py.\n"
              "Схему не правити руками: зміни вносити в генератор і запускати його знову.\n"
              "Плату ще не розведено.", (104, 216), 1.6)
    root.write(extra_items=boxes, root=True)


# ====================================================== очікуваний нетлист
# Таблицю складено від руки за задумом схеми, а не з виводу генератора: це незалежна перевірка.
A7670_GND_PINS = " ".join(f"U14.{n}" for n in A7670_GND)
EXPECTED = f"""
+24V_IN: J10.1 D1.2
VIN_PROT: D1.1 D2.1 C40.1 C42.1 C41.1 FB1.1 FB7.1 R54.1 R57.1 U11.15 C87.1
VIN_F: FB1.2 C1.1 C2.1 TP14.1 U1.2
RT_5V: U1.4 R40.1
BOOT_5V: U1.1 C46.1
SW_5V: U1.8 C46.2 D3.1 L1.1
COMP_5V: U1.6 R43.1 C48.1
COMP_5V_Z: R43.2 C47.1
FB_5V: U1.5 R41.2 R42.1
5V_MOD: L1.2 R41.1 C4.1 C5.1 C49.1 TP1.1 D4.2 FB2.1 U3.3 C10.1
VIN_M: FB7.2 C43.1 C44.1 U9.2
RT_3V8: U9.4 R46.1
BOOT_3V8: U9.1 C50.1
SW_3V8: U9.8 C50.2 D10.1 L3.1
COMP_3V8: U9.6 R49.1 C52.1
COMP_3V8_Z: R49.2 C51.1
FB_3V8: U9.5 R47.2 R48.1
EN_3V8: U9.3 R45.2 R44.1 Q9.1
MODEM_PWR_EN: R45.1 U7.24
MODEM_3V8: L3.2 R47.1 C53.1 C54.1 TP16.1 R50.1 R52.1 FB8.1
DISCHG_R: R50.2 R52.2 Q5.3
DISCHG_G: Q5.1 R51.2 Q9.3
V_SYS: D4.1 D11.1 C55.1 C56.1 U2.3
3V3: U2.2 C9.1 C57.1 TP4.1 R53.1 D12.1 R51.1 U10.5 C60.1 R56.1 R84.1 U3.5 C11.1 D17.2 U5.4 C30.1 C31.1 U6.8 C34.1 C36.1 U8.8 U8.16 C35.1 C37.1 R30.1 R31.1 R32.1 R35.1 U7.2 C62.1 C63.1 R61.1 R62.1 U13.16 C65.1 R66.1 U16.3 C66.1 C67.1 R85.1 J12.4 C68.1 C69.1 R69.1 R70.1 R71.1 R72.1 R73.1 U15.14 C77.1 R81.1
SCAP: R53.2 D12.2 C58.1
AVDD: FB2.2 C13.1 C14.1 R9.1 TP2.1 D8.2 D9.2 U4.8 C17.1 C18.1 U5.3 C28.1 C29.1
VREF: R9.2 R10.1 C15.1 C16.1 TP3.1 R13.2 R19.2
PF_DIV: R54.2 R55.1 C59.1 U10.3
PFAIL_N: U10.1 R56.2 U7.7 TP24.1
VIN_SENSE: R57.2 R58.1 C61.1 U7.39
KL15: J10.3 R59.1
KL15_B: R59.2 R67.1 C86.1 Q4.1
KL15_N: Q4.3 R84.2 U7.36
GND: J10.2 D2.2 C40.2 C42.2 C41.2 C1.2 C2.2 R40.2 U1.7 U1.9 D3.2 C47.2 C48.2 R42.2 C4.2 C5.2 C49.2 C43.2 C44.2 R46.2 U9.7 U9.9 D10.2 C51.2 C52.2 R48.2 C53.2 C54.2 R44.2 Q5.2 Q9.2 C55.2 C56.2 U2.1 C9.2 C57.2 C58.2 C13.2 C14.2 R10.2 C15.2 C16.2 TP5.1 R55.2 C59.2 U10.2 U10.4 C60.2 R58.2 C61.2 R67.2 C86.2 Q4.2 J6.2 R60.2 U3.2 C10.2 C11.2 R4.2 D5.3 C12.2 R79.2 C87.2 R76.2 R83.2 R77.2 C83.2 D17.1 C84.2 D18.2 C85.2 J1.2 J1.3 J3.2 J3.3 D6.2 D7.2 D8.1 D9.1 U4.4 C17.2 C18.2 C21.2 C26.2 U5.2 U5.5 U5.10 U5.11 U5.12 C28.2 C29.2 C30.2 C31.2 C32.2 C33.2 U6.1 U6.3 U6.5 U6.13 U6.17 U6.6 U6.7 U6.9 U6.10 U6.18 U6.21 U6.16 C34.2 C36.2 R33.2 R34.2 U8.1 U8.3 U8.5 U8.13 U8.17 U8.6 U8.7 U8.9 U8.10 U8.18 U8.21 C35.2 C37.2 R36.2 R37.2 U7.1 U7.40 U7.41 C62.2 C63.2 SW1.2 SW2.2 C64.2 J11.A1 J11.A12 J11.B1 J11.B12 J11.SH R63.2 R64.2 U12.2 U13.1 U13.2 U13.3 U13.8 C65.2 D13.1 D14.1 U16.2 U16.9 U16.16 C66.2 C67.2 J12.6 J12.SH C68.2 C69.2 {A7670_GND_PINS} C70.2 C71.2 C72.2 C73.2 C74.2 C75.2 D15.2 Q6.2 R87.2 Q7.2 R89.2 Q8.2 R91.2 U15.7 U15.10 C76.2 C77.2 R82.2 J13.5 J13.SH C78.2 U17.2 C81.2 C82.2 J14.2 TP23.1 C79.2
+24V_BUS: J6.1 F2.2 D18.1 C85.1 TP25.1
BUS_SW: U11.10 U11.11 U11.12 C84.1 F2.1
BUS_EN: U13.6 R74.1 R76.1
SW_IN: R74.2 U11.4
BUS_DEN: U13.7 R75.1 R83.1
SW_DEN: R75.2 U11.5
SW_IS: U11.6 R77.1 R78.2
BUS_IS: R78.1 C83.1 D17.3 U7.38
SW_GND: U11.3 R79.1
CANH: J6.3 R7.2 L2.2 D5.1 JP1.1 TP11.1
CANL: J6.4 R8.2 L2.4 D5.2 JP2.2 TP12.1
SHIELD: J6.5 R60.1
CAN_TX: U3.1 U7.4
CAN_RX: U3.4 U7.5
STB: U3.8 R4.1
CANH_T: U3.7 R7.1 L2.1
CANL_T: U3.6 R8.1 L2.3
TERM_H: JP1.2 R5.1
TERM_MID: R5.2 R6.1 C12.1
TERM_L: R6.2 JP2.1
KNOCK_L: J1.1 D6.1 R11.1
KL_A: R11.2 C19.1
INN_L: C19.2 D8.3 U4.2 R12.1 C20.1
INP_L: U4.3 R13.1 R14.1
AMP_L: U4.1 R12.2 C20.2 R15.1 TP6.1
FLT_L: R15.2 C21.1 C22.1
ADC_INL: C22.2 U5.13
KNOCK_R: J3.1 D7.1 R17.1
KR_A: R17.2 C24.1
INN_R: C24.2 D9.3 U4.6 R18.1 C25.1
INP_R: U4.5 R19.1 R20.1
AMP_R: U4.7 R18.2 C25.2 R21.1 TP7.1
FLT_R: R21.2 C26.1 C27.1
ADC_INR: C27.2 U5.14
DIAG_1K: R14.2 R20.2 U7.6
ADC_VREF: U5.1 C32.1 C33.1
SCKI_R: U5.6 R22.1
BCK_R: U5.8 R23.1
LRCK_R: U5.7 R24.1
DOUT_R: U5.9 R25.1
I2S_MCLK: R22.2 U7.8
I2S_BCK: R23.2 U7.9 TP8.1
I2S_LRCK: R24.2 U7.10 TP9.1
I2S_DIN: R25.2 U7.11 TP10.1
TCL_P: J2.1 FB3.1
TCL_N: J2.2 FB4.1
TCL_PA: FB3.2 R32.2 R33.1 R26.1
TCL_NA: FB4.2 R34.1 R27.1
TCL_PB: R26.2 C38.1 U6.2
TCL_NB: R27.2 C38.2 U6.4
TCR_P: J4.1 FB5.1
TCR_N: J4.2 FB6.1
TCR_PA: FB5.2 R35.2 R36.1 R28.1
TCR_NA: FB6.2 R37.1 R29.1
TCR_PB: R28.2 C39.1 U8.2
TCR_NB: R29.2 C39.2 U8.4
I2C_SDA: U6.20 U8.20 R30.2 U7.12 U13.15
I2C_SCL: U6.19 U8.19 R31.2 U7.17 U13.14
EN: U7.3 R61.2 C64.1 SW1.1
BOOT: U7.27 R62.2 SW2.1 TP13.1
CONSOLE_TX: U7.37 TP15.1
VBUS: J11.A4 J11.A9 J11.B4 J11.B9 U12.5 D11.2
CC1: J11.A5 R63.1
CC2: J11.B5 R64.1
USB_CON_DN: J11.A7 J11.B7 U12.1
USB_CON_DP: J11.A6 J11.B6 U12.3
USB_DN: U7.13 U12.6
USB_DP: U7.14 U12.4
LED_STAT: U7.25 R65.1
LED_STAT_A: R65.2 D13.2
LED_PWR_A: R66.2 D14.2
MODEM_PWRKEY: U13.4 R86.1
MODEM_RESET: U13.5 R88.1
LORA_NRST: U13.9 R85.2 U16.4
MODEM_STATUS: U13.10 U15.12 R82.1
LORA_NSS: U7.18 U16.15
LORA_MOSI: U7.19 U16.14
LORA_SCK: U7.20 U16.12
LORA_MISO: U7.21 U16.13
LORA_BUSY: U7.22 U16.10
LORA_DIO1: U7.23 U16.6
SD_CLK: U7.31 R68.1
SD_CLK_R: R68.2 J12.5
SD_CMD: U7.32 J12.3 R69.2
SD_D0: U7.33 J12.7 R70.2
SD_D1: J12.8 R71.2
SD_D2: J12.1 R72.2
SD_D3: J12.2 R73.2
MDM_TXD_3V3: U7.34 U15.13 R81.2 TP26.1
MDM_RXD_3V3: U7.35 U15.11 TP27.1
VBAT: FB8.2 C70.1 C71.1 C72.1 C73.1 C74.1 C75.1 D15.1 U14.55 U14.56 U14.57 R92.1
PWRKEY: U14.1 Q6.3
PWRKEY_B: R86.2 R87.1 Q6.1
MDM_RST: U14.16 Q7.3
MDM_RST_B: R88.2 R89.1 Q7.1
NETLIGHT: U14.52 R90.1
NETLIGHT_B: R90.2 R91.1 Q8.1
NET_LED_A: R92.2 D16.2
NET_LED_K: D16.1 Q8.3
VDD_1V8: U14.15 U15.1 U15.8 C76.1 TP22.1 C79.1
MDM_STATUS: U14.66 U15.3
MDM_TXD: U14.9 U15.2
MDM_RXD: U14.10 U15.4
USB_BOOT: U14.6 TP20.1
MDM_VBUS: U14.24 TP17.1
MDM_DP: U14.27 TP18.1
MDM_DM: U14.28 TP19.1
MDM_DBG: U14.23 TP21.1
SIM_VDD: U14.30 J13.1 C78.1 U17.1
USIM_RST: U14.33 R93.1
SIM_RST: R93.2 J13.2 U17.3
USIM_CLK: U14.32 R94.1
SIM_CLK: R94.2 J13.3 U17.4
USIM_DATA: U14.31 R95.1
SIM_IO: R95.2 J13.7 U17.5
RF_ANT: U14.60 C80.1
RF_A: C80.2 C81.1 R80.1
RF_B: R80.2 C82.1 J14.1
"""
EXPECTED_NC = ("U1.3 U6.11 U6.12 U6.14 U6.15 U8.11 U8.12 U8.14 U8.15 "
               "U7.15 U7.16 U7.26 U7.28 U7.29 U7.30 U13.13 U13.11 U13.12 U10.6 "
               "U11.1 U11.2 U11.7 U11.8 U11.9 U11.13 U11.14 U15.5 U15.6 U15.9 "
               "U16.1 U16.5 U16.11 U16.7 U16.8 U17.6 J11.A8 J11.B8 J13.6 "
               "U14.22 U14.8 U14.7 U14.3 U14.4 U14.5 U14.34 U14.90 U14.93 "
               + " ".join(f"U14.{n}" for n in (11, 12, 13, 14, 19, 20, 21, 25, 26, 35, 36, 37, 38, 40, 41,
                                               42, 43, 44, 47, 48, 49, 50, 51, 53, 67, 68, *range(95, 125)))
               ).split()


def verify():
    g.EXPECTED = EXPECTED
    g.EXPECTED_NC = EXPECTED_NC
    return g.verify()


def check_parts(sheets):
    """Кожна SMD-деталь, яку паяє завод, має мати номер LCSC."""
    missing = set()
    for sh in sheets:
        for it in sh.items:
            if not it.startswith("(symbol") or "(dnp yes)" in it or "(in_bom no)" in it:
                continue
            ref = it.split('(property "Reference" "')[1].split('"')[0]
            val = it.split('(property "Value" "')[1].split('"')[0]
            fp = it.split('(property "Footprint" "')[1].split('"')[0]
            if '"LCSC"' not in it and "Phoenix" not in fp:
                missing.add(f"{ref} ({val})")
    if missing:
        print("БЕЗ НОМЕРА LCSC:", ", ".join(sorted(missing)))
    return not missing


def retitle(sh):
    """Тексти аркушів, узятих з осьового вузла: назви контролера й номери GPIO цієї плати."""
    for old, new in (("GPIO3 (DIAG_1K)", "GPIO6 (DIAG_1K)"), ("від ESP32-C3", "від ESP32-S3"),
                     ("біля Super Mini", "біля модуля ESP32-S3")):
        sh.items = [it.replace(old, new) if it.startswith("(text") else it for it in sh.items]
    return sh


def main():
    os.makedirs(OUT, exist_ok=True)
    build_custom()
    sheets = [sheet_power(), sheet_bus(), retitle(g.sheet_afe()), retitle(g.sheet_temp()), sheet_mcu(),
              sheet_modem(), sheet_lora_sd()]
    for sh in sheets:
        sh.write()
    write_root(sheets)
    with open(os.path.join(OUT, f"{LIB}.kicad_sym"), "w", encoding="utf-8") as f:
        f.write('(kicad_symbol_lib\n\t(version 20251024)\n\t(generator "techbit_gen")\n'
                '\t(generator_version "10.0")\n')
        for name in g.CUSTOM:
            f.write(g.dump(g.CUSTOM[name], 1) + "\n")
        f.write(")\n")
    with open(os.path.join(OUT, "sym-lib-table"), "w", encoding="utf-8") as f:
        f.write(f'(sym_lib_table\n  (version 7)\n  (lib (name "{LIB}")(type "KiCad")'
                f'(uri "${{KIPRJMOD}}/{LIB}.kicad_sym")(options "")(descr "TechBIT v2"))\n)\n')
    pro = os.path.join(OUT, f"{PROJECT}.kicad_pro")
    if not os.path.exists(pro):
        with open(pro, "w", encoding="utf-8") as f:
            json.dump({"meta": {"filename": f"{PROJECT}.kicad_pro", "version": 3},
                       "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
                       "sheets": [], "text_variables": {}}, f, indent=2)
    print("generated", OUT)
    ok = check_parts(sheets)
    if "--no-verify" not in sys.argv:
        ok = verify() and ok
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
