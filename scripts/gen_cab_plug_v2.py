#!/usr/bin/env python3
"""Генератор схеми пристрою в прикурювачі TechBIT v2 (KiCad 10).

Один штекер на автопоїзд: ESP32-S3, модем A7670E-FASE (LTE + GNSS), круглий екран GC9A01,
базер, зарядка телефона USB-C 5 В / 3 А, іоністори на «прощання» після зникнення живлення.
Специфікація: .plans/cab-plug-device-spec.md.

Скрипт бере клас аркуша, символи й номери деталей із генераторів осьового та зв'язкового вузлів
(gen_axle_node_v2.py, gen_comm_node_v2.py), а всі аркуші малює сам:
  power / storage / usb_phone / mcu / modem.

Після генерації скрипт перевіряє себе: експортує нетлист через kicad-cli
і порівнює його з таблицею EXPECTED (кожен вивід -> очікуване коло).

Запуск:  python3 scripts/gen_cab_plug_v2.py
Поза macOS шляхи до KiCad задають змінні KICAD_CLI і KICAD_SYMBOL_DIR.
"""
import json
import os
import shutil
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_comm_node_v2 as c  # noqa: E402

g = c.g
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "kicad", "cab_plug_v2"))
PROJECT = "cab_plug_v2"
LIB = g.LIB
mm, q = g.mm, g.q

for m in (g, c):
    m.OUT = OUT
    m.PROJECT = PROJECT
g.DATE = "2026-12-16"
g.REV = "A"
g.NS = uuid.UUID("5e0c9d1a-7c34-4f0b-9a55-2b8f1d6c7e03")
g.ROOT_UUID = g.uid("root")
g._pwr_n[0] = 0
g._flg_n[0] = 0
g.ALL_SHEETS.clear()

RAILS = {"VIN_PROT", "5V_BUCK", "5V_USB", "V_SYS", "3V3", "MODEM_3V8"}
c.RAILS = RAILS
g.RAILS.clear()
g.RAILS.update(RAILS)
c.TITLE_NOTE = "Пристрій у прикурювачі v2: ESP32-S3, LTE, GNSS, екран, USB-C 3 А"

Sheet = c.Sheet
R, C, L, FB = c.R, c.C, c.L, c.FB
CP, SCH, TVS, LED = c.CP, c.SCH, c.TVS, c.LED
NMOS_S, NMOS_P = c.NMOS_S, c.NMOS_P
R0402, C0402 = c.R0402, c.C0402
R0603, R1206, C0603, C0805, C1206, C1210 = c.R0603, c.R1206, c.C0603, c.C0805, c.C1206, c.C1210
SMA, SMC, SOD123F, SOT23, SOT23_6 = c.SMA, c.SMC, c.SOD123F, c.SOT23, c.SOT23_6
FB0805, LED0603, ELEC10, TANT_D, UFL, HSOP8 = c.FB0805, c.LED0603, c.ELEC10, c.TANT_D, c.UFL, c.HSOP8
TVS_BI = "Device:D_TVS"
R2512 = "Resistor_SMD:R_2512_6332Metric"
L0402 = "Inductor_SMD:L_0402_1005Metric"
L_BUCK = "Inductor_SMD:L_Changjiang_FXL0630"
L_BB = "Inductor_SMD:L_Changjiang_FXL0420"
NANO2 = "Fuse:Fuse_Littelfuse-NANO2-451_453"
VSON14 = "Package_SON:VSON-14-1EP_3x4.45mm_P0.65mm_EP1.6x4.2mm_ThermalVias"
RVC20 = "Package_DFN_QFN:Texas_RVC0020A_WQFN-20-1EP_3x4mm_P0.5mm_EP1.6x2.6mm_ThermalVias"
WIRE2 = "Connector_Wire:SolderWire-0.75sqmm_1x02_P4.8mm_D1.25mm_OD2.3mm"
HDR8 = "Connector_PinHeader_2.00mm:PinHeader_1x08_P2.00mm_Vertical"
HDR10 = "Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical"
BUZZ_FP = "Buzzer_Beeper:Buzzer_12x9.5RM7.6"
FP_SCAP = f"{LIB}:Supercap_D10.0mm_L30.0mm_P5.00mm_Lying"
FP_S3 = f"{LIB}:ESP32-S3-WROOM-1U"

g.PARTS.update({
    "SMCJ36CA": ("C438213", "SMCJ36CA"),
    "100u/63V": ("C28241", "RVT1J101M1010"),
    "4A/125V": ("C27515", "0451004.MRL"),
    "10u/4.5A": ("C167223", "FXL0630-100-M"),
    "1.5u/5A": ("C167205", "FXL0420-1R5-M"),
    "TPS63020": ("C15483", "TPS63020DSJR"),
    "TPS25810": ("C473913", "TPS25810RVCR"),
    "SS54": ("C22452", "SS54"),
    "22R/2W": ("C175252", "CRH2512F22R0E04Z"),
    "180k 1%": ("C22827", "0603WAF1803T5E"),
    "150k 1%": ("C22807", "0603WAF1503T5E"),
    "100k 1%": ("C25803", "0603WAF1003T5E"),
    "10R": ("C22859", "0603WAF100JT5E"),
    "2.2u": ("C914769", "CC0603KRX7R7BB225"),
    "47n/0402": ("C27151", "SDCL1005C47NJTDF"),
    "TMB12A05": ("C96093", "TMB12A05"),
    "OK": ("C318884", "TS-1187A-B-A-B"),
})
# деталі без номера LCSC: купуємо окремо або не купуємо зовсім (площадки, отвори)
NO_LCSC = {"J1", "J3", "J4", "C58", "C59", "TH1"}


# ------------------------------------------------------------ власні символи
def build_custom():
    c.build_custom()
    for name in ("+24V_BUS", "5V_MOD", "AVDD", "BTT6050-1ERA", "TCAN1042HV", "MCP9600", "PCM1808",
                 "BAV199", "TLV6700", "A7670E"):
        g.CUSTOM.pop(name, None)

    # GNSS у модемі - окремий вузол зі своїми виводами. З'єднання за рис. 28 документа
    # «A7670X R2 Hardware Design» V1.09 (варіант 1: живлення, керування й UART дає сам модем).
    gnss = (20, 49, 50, 95, 96, 97, 98, 99, 100, 116)
    unused = {n: nm for n, nm in c.A7670_UNUSED.items() if n not in gnss}
    g.CUSTOM["A7670E_GNSS"] = c.box_ic(
        "A7670E_GNSS",
        left=[("55", "VBAT", "power_in"), None, ("1", "PWRKEY", "input"), ("16", "RESET", "input"),
              None, ("15", "VDD_EXT", "power_out"), ("66", "STATUS", "output"),
              ("52", "NETLIGHT", "output"), None, ("6", "USB_BOOT", "input"), ("24", "VBUS", "passive"),
              ("27", "USB_DP", "bidirectional"), ("28", "USB_DM", "bidirectional"), None,
              ("23", "DEBUG_TXD", "output"), ("22", "DEBUG_RXD", "input"), None,
              ("97", "VDD_GNSS", "passive"), ("116", "GNSS_VBKP", "passive"),
              ("98", "GNSS_PWRCTL", "input"), ("20", "MK_IN_3", "bidirectional")],
        right=[("60", "RF_ANT", "passive"), None, None, None, ("9", "TXD", "output"), ("10", "RXD", "input"),
               ("8", "RTS", "input"), ("7", "CTS", "output"), ("3", "DTR", "input"),
               ("4", "RI", "output"), ("5", "DCD", "output"), None,
               ("30", "USIM1_VDD", "power_out"), ("31", "USIM1_DATA", "bidirectional"),
               ("32", "USIM1_CLK", "output"), ("33", "USIM1_RST", "output"),
               ("34", "USIM1_DET", "input"), None, ("93", "BT_ANT", "passive"), None,
               ("90", "GNSS_ANT", "passive"), ("99", "VDD_AUX", "power_out"), ("100", "1PPS", "output"), None,
               ("50", "UART3_TXD", "output"), ("96", "GNSS_RXD", "input"),
               ("49", "UART3_RXD", "input"), ("95", "GNSS_TXD", "output")],
        bottom=[("2", "GND", "power_in", -7.62)],
        stacked=[("56", "55"), ("57", "55")] + [(str(n), "2") for n in c.A7670_GND if n != 2],
        nc=[(str(n), nm) for n, nm in unused.items()],
        half_w=15.24, fp=c.FP_MODEM,
        descr="SIMCom A7670E-FASE LTE Cat-1 + GNSS module, LCC+LGA 124 pads. Digital IO 1.8 V; "
              "PWRKEY and RESET are in the VBAT domain. Unused pads are hidden no-connect pins",
        datasheet="https://www.simcom.com/product/A7670X.html")

    g.CUSTOM["TPS63020"] = c.box_ic(
        "TPS63020",
        left=[("10", "VIN", "power_in"), None, ("12", "EN", "input"), None, ("13", "PS/SYNC", "input"), None,
              ("1", "VINA", "passive")],
        right=[("8", "L1", "passive"), None, ("6", "L2", "passive"), None, ("4", "VOUT", "power_out"), None,
               ("3", "FB", "input"), None, ("14", "PG", "open_collector")],
        bottom=[("2", "GND", "power_in", -2.54), ("15", "PGND", "power_in", 2.54)],
        stacked=[("11", "10"), ("9", "8"), ("7", "6"), ("5", "4")],
        half_w=10.16, fp=VSON14,
        descr="Buck-boost converter 1.8-5.5 V in, 1.2-5.5 V out, 4 A switches, VSON-14",
        datasheet="https://www.ti.com/lit/ds/symlink/tps63020.pdf")


# =================================================================== POWER
def sheet_power():
    s = Sheet("power", "Живлення: вхід 9-36 В, 5V_BUCK, 5V_USB", 2)
    s.text("ВХІД 9-36 В: ЗАХИСТ І ФІЛЬТР", (20, 30), 2.2, True)
    s.text("J1 - два дроти від контактів штекера: 1 = центр (+), 2 = боки (маса).\n"
           "F1 - 4 А: телефон 15 Вт і пристрій 5 Вт від 9 В беруть до 2,6 А.\n"
           "D2 двонапрямлений, стоїть до D1: обмежує кидки обох полярностей до ~58 В\n"
           "(TPS54360B витримує 65 В). D1 - від переполюсовки.", (20, 44))
    s.sym("Connector_Generic:Conn_01x02", "J1", "PLUG", (24, 58), mirror="y", fp=WIRE2)
    x, y = s.P("J1", 2)
    s.wire((x, y), (x + 3, y), (x + 3, y + 4))
    s.pwr("GND", (x + 3, y + 4))
    x, y = s.P("J1", 1)
    Y = y
    s.wire((x, y), (36, y))
    s.lab("VPLUG_RAW", (x + 0.5, y))
    p = s.ser("Device:Fuse", "F1", "4A/125V", NANO2, (36, y))
    s.wire(p, (60, y))
    s.lab("VPLUG", (p[0] + 1, y))
    s.hang(TVS_BI, "D2", "SMCJ36CA", SMC, (52, y))
    p = s.ser(SCH, "D1", "SS310", SMA, (60, y), pin="2")                  # анод зліва
    s.wire(p, (112, y))
    s.hang(CP, "C40", "100u/63V", ELEC10, (72, y))
    s.hang(C, "C41", "100n/100V", C0805, (83, y))
    s.pwr("VIN_PROT", (93, y))
    s.pwr("PWR_FLAG", (101, y))
    s.text("C40 - електроліт із власним опором: гасить дзвін, коли штекер вставляють у гніздо під напругою.",
           (20, Y + 18))

    # ------------------------------------------------ понижувач 1
    s.text("ПОНИЖУВАЧ 1: 5V_BUCK = 4,88 В (контролер, модем, іоністори)", (124, 30), 2.2, True)
    s.text("TPS54360B, 600 кГц. Vout = 0,8 В * (1 + 51/10) = 4,88 В. Обв'язка й компенсація - як на платах v2:\n"
           "fc = 350 мкСм * 12 А/В * 0,8/4,88 * 6,8 кОм / (2π * 30 мкФ) = 25 кГц.", (124, 40))
    p = s.ser(FB, "FB1", "220R/3A", FB0805, (112, Y))
    s.wire(p, (160, Y))
    s.lab("VIN_F", (119, Y))
    s.hang(C, "C1", "4.7u/100V", C1210, (126, Y))
    s.hang(C, "C2", "4.7u/100V", C1210, (138, Y))
    s.pwr("PWR_FLAG", (148, Y))
    out = c.buck(s, 168, Y + 4, "U1", (160, Y),
                 dict(RT="R40", CB="C46", D="D3", L="L1", Lval="10u/4.5A", Lfp=L_BUCK, RC="R43", CC="C47",
                      CP="C48", SW="SW_SYS", COMP="COMP_SYS", FB="FB_SYS"))
    s.ncp("U1", 3)
    y1 = Y + 4
    s.wire(out, (278, y1))
    c.fb_divider(s, 214, y1, "FB_SYS", "R41", "51k 1%", "R42", "10k 1%")
    s.hang(C, "C4", "22u/10V", C1206, (226, y1))
    s.hang(C, "C5", "22u/10V", C1206, (236, y1))
    s.hang(C, "C49", "22u/10V", C1206, (246, y1))
    s.pwr("5V_BUCK", (258, y1))
    s.pwr("PWR_FLAG", (268, y1))
    s.tp("TP1", "5V_BUCK", (278, y1))

    # ------------------------------------------------ понижувач 2 (телефон)
    Y2 = 132
    s.text("ПОНИЖУВАЧ 2: 5V_USB = 5,28 В (лише зарядка телефона)", (20, 108), 2.2, True)
    s.text("Vout = 0,8 В * (1 + 56/10) = 5,28 В: запас на падіння в ключі U4, роз'ємі й кабелі.\n"
           "Окремий понижувач, щоб телефон не просаджував модем.", (20, 116))
    s.pwr("VIN_PROT", (24, Y2))
    s.wire((24, Y2), (30, Y2))
    p = s.ser(FB, "FB7", "220R/3A", FB0805, (30, Y2))
    s.wire(p, (84, Y2))
    s.lab("VIN_U", (37, Y2))
    s.hang(C, "C43", "4.7u/100V", C1210, (44, Y2))
    s.hang(C, "C44", "4.7u/100V", C1210, (56, Y2))
    s.pwr("PWR_FLAG", (68, Y2))
    out = c.buck(s, 92, Y2 + 4, "U9", (84, Y2),
                 dict(RT="R46", CB="C50", D="D10", L="L3", Lval="10u/4.5A", Lfp=L_BUCK, RC="R49", CC="C51",
                      CP="C52", SW="SW_USB", COMP="COMP_USB", FB="FB_USB"))
    s.ncp("U9", 3)
    y2 = Y2 + 4
    s.wire(out, (214, y2))
    c.fb_divider(s, 138, y2, "FB_USB", "R47", "56k 1%", "R48", "10k 1%")
    s.hang(C, "C53", "22u/10V", C1206, (150, y2))
    s.hang(C, "C54", "22u/10V", C1206, (160, y2))
    s.hang(C, "C45", "22u/10V", C1206, (170, y2))
    s.pwr("5V_USB", (182, y2))
    s.pwr("PWR_FLAG", (194, y2))
    s.tp("TP2", "5V_USB", (214, y2))

    # ------------------------------------------------ контроль входу
    s.text("КОНТРОЛЬ ВХОДУ", (232, 108), 2.2, True)
    s.pwr("VIN_PROT", (236, 120))
    b = s.two(R, "R57", "100k", R0603, (236, 120), "1", "D")
    s.wire(b, (236, 132))
    s.hang(R, "R58", "6.8k", R0603, (236, 132))
    s.wire((236, 130), (256, 130))
    s.hang(C, "C61", "100n", C0603, (247, 130))
    s.glab("VIN_SENSE", (256, 130), 0, "output")
    s.text("VIN_SENSE = Vin * 0,064 (36 В -> 2,3 В), стала часу 0,6 мс. Окремого компаратора немає:\n"
           "після зникнення входу іоністори дають секунди, а не мілісекунди.\n"
           "Прошивка: вхід нижче ~8,5 В - вимкнути зарядку телефона, екран і підсвітку,\n"
           "дописати чергу, надіслати «відключено», вимкнути модем командою AT+CPOF.", (232, 154))
    s.wire((236, 172), (242, 172), (242, 168))
    s.pwr("GND", (236, 172))
    s.pwr("PWR_FLAG", (242, 168))
    return s


# ================================================================= STORAGE
def buckboost(s, X, Y, r):
    """TPS63020: вхід V_SYS, вихід r['rail']. Дросель і дільник - через локальні мітки."""
    s.sym(f"{LIB}:TPS63020", r["U"], "TPS63020", (X, Y))
    u, k = r["U"], r["k"]
    x, y = s.P(u, 10)
    s.wire((x, y), (x - 36, y))
    s.pwr("V_SYS", (x - 36, y))
    s.hang(C, r["CI1"], "10u/10V", C0805, (x - 28, y))
    s.hang(C, r["CI2"], "10u/10V", C0805, (x - 17, y))
    if r.get("EN"):
        s.stub(u, 12, "L", r["EN"], n=8)
    else:                                                       # EN увімкнено завжди
        ex, ey = s.P(u, 12)
        s.wire((ex, ey), (ex - 4, ey), (ex - 4, y))
    px, py = s.P(u, 13)
    s.wire((px, py), (px - 4, py), (px - 4, py + 14))
    s.pwr("GND", (px - 4, py + 14))
    ax, ay = s.P(u, 1)
    s.wire((ax, ay), (ax - 12, ay))
    s.lab(f"VINA_{k}", (ax - 11.5, ay))
    s.hang(C, r["CA"], "100n", C0603, (ax - 12, ay))
    for pin in (2, 15):
        s.pwr("GND", s.P(u, pin))
    x8, y8 = s.P(u, 8)
    x6, y6 = s.P(u, 6)
    s.wire((x8, y8), (x8 + 4, y8), (x8 + 4, y8 - 6))
    p = s.ser(L, r["L"], "1.5u/5A", L_BB, (x8 + 4, y8 - 6))
    s.wire(p, (x6 + 14, y8 - 6), (x6 + 14, y6), (x6, y6))
    s.lab(f"L1_{k}", (x8 + 0.5, y8))
    s.lab(f"L2_{k}", (x6 + 5, y6))
    vx, vy = s.P(u, 4)
    s.wire((vx, vy), (vx + 72, vy))
    c.fb_divider(s, vx + 22, vy, f"FB_{k}", r["RT"], "1M", r["RB"], r["RBval"])
    s.stub(u, 3, "R", f"FB_{k}", n=8)
    s.ncp(u, 14)
    for i, ref in enumerate(r["CO"]):
        s.hang(C, ref, "22u/10V", C1206, (vx + 34 + 10 * i, vy))
    s.pwr(r["rail"], (vx + 64, vy))
    s.tp(r["TP"], r["rail"], (vx + 72, vy))
    return vx + 72, vy


def sheet_storage():
    s = Sheet("storage", "Іоністори, V_SYS, 3V3, MODEM_3V8", 3)
    # ---------------- V_SYS
    s.text("V_SYS: ТРИ ДЖЕРЕЛА ЧЕРЕЗ ДІОДИ", (20, 26), 2.2, True)
    s.text("D4 - від понижувача, D12 - від іоністорів, D11 - від сервісного роз'єму J3 (живлення на столі).\n"
           "D4 ще й не пускає струм іоністорів назад у понижувач і в бортову мережу.", (20, 34))
    for ref, val, net, y, loc in (("D4", "SS54", "5V_BUCK", 44, None), ("D12", "SS54", "VCAP", 54, "l"),
                                  ("D11", "SS14", "VBUS_SVC", 64, "g")):
        if loc is None:
            s.pwr(net, (24, y))
            s.wire((24, y), (32, y))
        elif loc == "l":
            s.wire((24, y), (32, y))
            s.lab(net, (24, y))
        else:
            s.wire((24, y), (32, y))
            s.glab(net, (24, y), 180, "input")
        p = s.ser(SCH, ref, val, SMA, (32, y), pin="2")
        s.wire(p, (48, y))
    s.wire((48, 44), (48, 64))
    s.wire((48, 44), (84, 44))
    s.hang(C, "C55", "22u/10V", C1206, (56, 44))
    s.pwr("V_SYS", (66, 44))
    s.pwr("PWR_FLAG", (75, 44))
    s.tp("TP3", "V_SYS", (84, 44))

    # ---------------- іоністори
    s.text("ІОНІСТОРИ: 2 x 10 Ф ПОСЛІДОВНО = 5 Ф", (112, 26), 2.2, True)
    s.text("Заряд через D13 і R53 (22 Ом, до 0,22 А): повний приблизно за 5 хв. На кожному ~2,35 В із дозволених 2,7.\n"
           "R54, R55 вирівнюють напругу між ними. Ціль - 10-25 с роботи після зникнення входу.", (112, 34))
    s.pwr("5V_BUCK", (116, 48))
    s.wire((116, 48), (122, 48))
    p = s.ser(SCH, "D13", "SS14", SMA, (122, 48), pin="2")
    s.wire(p, (136, 48))
    s.lab("CAP_CHG", (p[0] + 0.5, 48))
    p = s.ser(R, "R53", "22R/2W", R2512, (136, 48))
    s.wire(p, (192, 48))
    s.lab("VCAP", (p[0] + 1, 48))
    b1 = s.two(CP, "C58", "10F/2.7V", FP_SCAP, (158, 48), "1", "D")
    b2 = s.two(R, "R54", "1k", R0603, (172, 48), "1", "D")
    ym = max(b1[1], b2[1]) + 2
    s.wire(b1, (158, ym))
    s.wire(b2, (172, ym))
    s.wire((158, ym), (172, ym))
    s.lab("VCAP_MID", (159, ym))
    s.hang(CP, "C59", "10F/2.7V", FP_SCAP, (158, ym))
    s.hang(R, "R55", "1k", R0603, (172, ym))
    s.tp("TP4", "VCAP", (182, 48))
    b = s.two(R, "R59", "100k", R0603, (192, 48), "1", "D")
    s.wire(b, (192, b[1] + 4))
    s.hang(R, "R60", "100k", R0603, (192, b[1] + 4))
    s.wire((192, b[1] + 2), (214, b[1] + 2))
    s.hang(C, "C60", "100n", C0603, (204, b[1] + 2))
    s.glab("VCAP_SENSE", (214, b[1] + 2), 0, "output")

    # ---------------- 3V3
    s.text("3V3 (ESP32-S3, ЕКРАН): ПРАЦЮЄ ДО V_SYS = 2 В", (20, 88), 2.2, True)
    s.text("TPS63020: Vout = 0,5 В * (1 + 1000/180) = 3,28 В. PS/SYNC = 0: економний режим на малому струмі.",
           (20, 94))
    buckboost(s, 78, 112, dict(U="U2", k="3V3", CI1="C20", CI2="C21", CA="C22", L="L2", RT="R20", RB="R21",
                               RBval="180k 1%", CO=("C23", "C24", "C25"), rail="3V3", TP="TP5"))
    # ---------------- 3V8
    s.text("MODEM_3V8 (ЛИШЕ МОДЕМ): ДО 2 А В ІМПУЛЬСІ", (20, 152), 2.2, True)
    s.text("Vout = 0,5 В * (1 + 1000/150) = 3,83 В. EN притягнутий до землі: без команди контролера модем знеструмлений.",
           (20, 158))
    buckboost(s, 78, 176, dict(U="U3", k="3V8", CI1="C30", CI2="C31", CA="C32", L="L4", RT="R30", RB="R31",
                               RBval="150k 1%", CO=("C33", "C34", "C35"), rail="MODEM_3V8", TP="TP6",
                               EN="EN_3V8"))
    # EN і розряд виходу
    s.text("ВИМКНЕННЯ МОДЕМА", (196, 88), 2.2, True)
    s.text("Коли EN_3V8 = 0, Q9 закритий, Q5 відкритий і розряджає вихід через R50 (~30 мс):\n"
           "модем має стартувати з нуля, а не з недорозрядженого живлення.", (196, 96))
    s.wire((204, 106), (212, 106))
    s.glab("MODEM_PWR_EN", (204, 106), 180, "input")
    p = s.ser(R, "R45", "1k", R0603, (212, 106))
    s.wire(p, (236, 106))
    s.hang(R, "R44", "100k", R0603, (226, 106))
    s.lab("EN_3V8", (236, 106), 180)
    s.pwr("MODEM_3V8", (270, 104))
    b = s.two(R, "R50", "60.4R 1%", R1206, (270, 104), "1", "D")
    s.sym(NMOS_P, "Q5", "AO3400A", (268, 116), fp=SOT23)
    s.wire(b, s.P("Q5", 3))
    s.pwr("GND", s.P("Q5", 2))
    s.sym(NMOS_S, "Q9", "2N7002", (240, 120), fp=SOT23)
    s.wire(s.P("Q5", 1), s.P("Q9", 3))
    s.lab("DISCHG_G", (243, 116))
    s.pull_up("R51", "100k", (256, 116))
    s.pwr("GND", s.P("Q9", 2))
    s.stub("Q9", 1, "L", "EN_3V8", n=8)
    s.wire((290, 200), (298, 200), (298, 196))
    s.pwr("GND", (290, 200))
    s.tp("TP7", "GND", (298, 196))
    return s


# =============================================================== USB PHONE
def sheet_usb():
    s = Sheet("usb_phone", "USB-C для телефона водія: 5 В / 3 А", 4, paper="A4")
    s.text("ЗАРЯДКА ТЕЛЕФОНА: TPS25810", (20, 24), 2.2, True)
    s.text("U4 сам визначає під'єднаний телефон і лише тоді вмикає VBUS. CHG = 1: оголошує 1,5 А (CHG_HI = 0)\n"
           "або 3 А (CHG_HI = 1). USB_EN підтягнуто до 3V3: зарядка працює, навіть якщо прошивка мовчить.\n"
           "USB_3A підтягнуто до землі: 3 А вмикає контролер, коли плата не гаряча.", (20, 36))
    s.sym("Interface_USB:TPS25810RVC", "U4", "TPS25810", (104, 80), fp=RVC20)
    x, y = s.P("U4", 2)
    x4, y4 = s.P("U4", 4)
    s.wire((x, y), (x - 60, y))
    s.wire((x, y4), (x - 4, y4), (x - 4, y))
    s.pwr("5V_USB", (x - 60, y))
    s.hang(CP, "C26", "220u/10V", TANT_D, (x - 52, y))
    s.hang(C, "C27", "10u/10V", C0805, (x - 38, y))
    s.hang(C, "C29", "100n", C0603, (x - 25, y))
    ax, ay = s.P("U4", 5)
    s.wire((ax, ay), (ax, ay - 4))
    s.pwr("5V_USB", (ax, ay - 4))
    s.pwr("GND", s.P("U4", 12))
    cx, cy = s.P("U4", 7)
    s.wire((cx, cy), (cx - 32, cy))
    s.pwr("5V_USB", (cx - 32, cy))
    s.stub("U4", 6, "L", n=6, glob="USB_EN", shape="input")
    s.stub("U4", 8, "L", n=6, glob="USB_3A", shape="input")
    rx, ry = s.P("U4", 10)
    rx9, ry9 = s.P("U4", 9)
    s.wire((rx, ry), (rx - 14, ry))
    b = s.two(R, "R32", "100k 1%", R0603, (rx - 14, ry), "1", "D")
    s.wire(b, (rx - 6, b[1]), (rx - 6, ry9), (rx9, ry9))
    s.lab("REF", (rx - 13.5, ry))
    s.lab("REF_RTN", (rx - 13, b[1]))
    s.ncp("U4", 16, 17, 18, 20)
    s.stub("U4", 1, "R", n=14, glob="USB_FAULT_N", shape="output")
    s.stub("U4", 19, "R", n=14, glob="USB_ATT_N", shape="output")
    s.stub("U4", 11, "R", "CC1", n=12)
    s.stub("U4", 13, "R", "CC2", n=12)
    ox, oy = s.P("U4", 14)
    s.wire((ox, oy), (ox + 32, oy))
    s.lab("VBUS_PH", (ox + 1, oy))
    s.hang(C, "C28", "10u/10V", C0805, (ox + 20, oy))
    s.hang(TVS, "D5", "SMF5.0A", SOD123F, (ox + 32, oy))
    # підтяжки
    s.text("ПІДТЯЖКИ", (20, 118), 2.2, True)
    for i, (ref, val, net) in enumerate((("R33", "100k", "USB_EN"), ("R35", "10k", "USB_FAULT_N"),
                                         ("R36", "10k", "USB_ATT_N"))):
        x = 30 + 28 * i
        s.pull_up(ref, val, (x, 136))
        s.wire((x, 136), (x + 6, 136))
        s.glab(net, (x + 6, 136), 0, "passive")
    s.wire((114, 130), (120, 130))
    s.glab("USB_3A", (120, 130), 0, "passive")
    s.hang(R, "R34", "100k", R0603, (114, 130))
    # роз'єм
    s.text("РОЗ'ЄМ", (166, 70), 2.2, True)
    s.sym("Connector:USB_C_Receptacle_USB2.0_16P", "J11", "USB-C", (182, 100),
          fp="Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12")
    s.stub("J11", "A4", "R", "VBUS_PH", n=11)
    s.stub("J11", "A5", "R", "CC1", n=8)
    s.stub("J11", "B5", "R", "CC2", n=8)
    xs = s.P("J11", "A7")[0]
    ys = [s.P("J11", p)[1] for p in ("A7", "B7", "A6", "B6")]
    for yy in ys:
        s.wire((xs, yy), (xs + 4, yy))
    s.wire((xs + 4, min(ys)), (xs + 4, max(ys)))
    s.lab("DCP", (xs + 4, max(ys)), 90)
    s.ncp("J11", "A8", "B8")
    gx, gy = s.P("J11", "A1")
    sx, sy = s.P("J11", "SH")
    s.wire((sx, sy), (gx, gy))
    s.pwr("GND", (gx, gy))
    s.text("D+ і D- з'єднано між собою: так старі пристрої\nвпізнають зарядку (BC1.2 DCP). Даних тут немає.", (160, 62))
    return s


# ===================================================================== MCU
S3 = c.S3
# номери виводів екрана й модема - ті самі, що в main:firmware/include/board_pins.h
S3_NETS = {
    "IO1": ("VIN_SENSE", "input"), "IO2": ("VCAP_SENSE", "input"), "IO3": None,
    "IO8": ("BUZZ", "output"), "IO9": None, "IO10": ("USB_EN", "output"), "IO11": ("USB_3A", "output"),
    "IO12": ("USB_FAULT_N", "input"), "IO13": ("USB_ATT_N", "input"), "IO14": None,
    "IO21": ("MODEM_RESET", "output"), "IO35": None, "IO36": None, "IO37": None, "IO38": None,
    "IO39": ("MODEM_PWRKEY", "output"), "IO40": ("MDM_TXD_3V3", "input"), "IO41": ("MDM_RXD_3V3", "output"),
    "IO42": ("MODEM_STATUS", "input"), "IO45": None, "IO46": None, "IO47": ("MODEM_PWR_EN", "output"),
}
S3_LOCAL = {
    "EN": "EN", "IO0": "BOOT", "IO4": "TEMP", "IO5": "BTN", "IO6": "LCD_CS", "IO7": "LCD_RES",
    "IO15": "LCD_DC", "IO16": "LCD_MOSI", "IO17": "LCD_SCK", "IO18": "LCD_BL", "IO48": "LED_STAT",
    "USB_D-": "USB_DN", "USB_D+": "USB_DP", "TXD0": "TXD0", "RXD0": "RXD0",
}


def sheet_mcu():
    s = Sheet("mcu", "Контролер, екран, кнопка, базер, сервісний роз'єм", 5)
    s.text("КОНТРОЛЕР ESP32-S3-WROOM-1U-N16R8", (112, 26), 2.2, True)
    s.text("Антена 2,4 ГГц - гнучка, через роз'єм U.FL на самому модулі.", (112, 32))
    s.sym(S3, "U7", "ESP32-S3-WROOM-1U-N16R8", (160, 96), fp=FP_S3)
    num = c.pin_by_name(S3)

    def side(name):
        return "L" if s.P("U7", num[name])[0] < 160 else "R"

    for name, v in S3_NETS.items():
        if v is None:
            s.ncp("U7", num[name])
        else:
            s.stub("U7", num[name], side(name), n=6, glob=v[0], shape=v[1])
    for name, net in S3_LOCAL.items():
        s.stub("U7", num[name], side(name), net, n=11)
    x, y = s.P("U7", num["3V3"])
    s.wire((x, y), (x, y - 20))
    s.pwr("3V3", (x, y - 20))
    s.wire((x, y - 16), (x + 22, y - 16))
    s.hang(C, "C63", "100n", C0603, (x + 12, y - 16))
    s.hang(C, "C62", "10u/10V", C0805, (x + 22, y - 16))
    s.pwr("GND", s.P("U7", 1))
    s.text("GPIO35-37 зайняті пам'яттю PSRAM модуля, GPIO3/45/46 - виводи конфігурації: не підключаємо.\n"
           "Виводи екрана, базера й модема - як у board_pins.h гілки main.\n"
           "VIN_SENSE, VCAP_SENSE і TEMP сидять на АЦП1 (АЦП2 не працює, поки ввімкнене радіо).", (112, 150))

    # ---------------- EN і BOOT
    s.text("СКИДАННЯ І РЕЖИМ ПРОШИВКИ", (20, 26), 2.2, True)
    for ref_r, name, y in (("R61", "EN", 50), ("R62", "BOOT", 72)):
        s.pull_up(ref_r, "10k", (36, y))
        s.wire((36, y), (56 if name == "EN" else 42, y))
        s.lab(name, (42, y))
        if name == "EN":
            s.hang(C, "C64", "1u", C0603, (56, y))
    # ---------------- сервісний роз'єм
    s.text("СЕРВІСНИЙ РОЗ'ЄМ J3: ОТВОРИ 2 x 5, КРОК 1,27 мм", (20, 90), 2.2, True)
    s.text("Штирі не запаюємо: перша прошивка - затискачем із голками.\n"
           "Далі прошивка приходить по LTE. USB-C телефона сюди не заведено.", (20, 98))
    s.sym("Connector_Generic:Conn_02x05_Odd_Even", "J3", "SERVICE", (52, 114), fp=HDR10)
    s.pwr("GND", (36, s.P("J3", 1)[1]))
    s.wire((36, s.P("J3", 1)[1]), s.P("J3", 1))
    s.stub("J3", 2, "R", n=6, glob="VBUS_SVC", shape="output")
    for pin, net in ((3, "USB_DN"), (5, "EN"), (7, "TXD0")):
        s.stub("J3", pin, "L", net, n=8)
    for pin, net in ((4, "USB_DP"), (6, "BOOT"), (8, "RXD0")):
        s.stub("J3", pin, "R", net, n=8)
    x, y = s.P("J3", 9)
    s.wire((x, y), (x - 14, y))
    s.pwr("3V3", (x - 14, y))
    x, y = s.P("J3", 10)
    s.wire((x, y), (x + 8, y))
    s.pwr("GND", (x + 8, y))
    s.wire((84, 112), (90, 112))
    s.glab("VBUS_SVC", (84, 112), 180, "passive")
    s.pwr("PWR_FLAG", (90, 112))

    # ---------------- кнопка
    s.text("КНОПКА «ПОЧУВ»", (20, 134), 2.2, True)
    s.pull_up("R63", "10k", (36, 150))
    s.wire((36, 150), (60, 150))
    s.lab("BTN", (42, 150))
    s.hang(C, "C65", "100n", C0603, (50, 150))
    s.sym("Switch:SW_Push", "SW1", "OK", (64, 150), fp=c.SW_FP)
    s.wire((68, 150), (74, 150), (74, 154))
    s.pwr("GND", (74, 154))
    # ---------------- термодатчик
    s.text("ТЕМПЕРАТУРА ПЛАТИ", (20, 168), 2.2, True)
    s.pull_up("R64", "10k 1%", (36, 184))
    s.wire((36, 184), (66, 184))
    s.lab("TEMP", (42, 184))
    s.hang("Device:Thermistor_NTC", "TH1", "10k B3950", R0603, (50, 184))
    s.hang(C, "C66", "100n", C0603, (66, 184))
    s.text("TH1 стоїть між понижувачами. Від 70 °C зарядка - 1,5 А, від 80 °C вимикається.", (20, 202))

    # ---------------- екран
    s.text("ЕКРАН GC9A01 1,28\" (готовий модуль на дротах)", (226, 26), 2.2, True)
    s.sym("Connector_Generic:Conn_01x08", "J4", "LCD", (290, 50), fp=HDR8)
    x, y = s.P("J4", 1)
    s.wire((x, y), (x - 44, y))
    s.pwr("3V3", (x - 44, y))
    s.hang(C, "C67", "10u/10V", C0805, (x - 36, y))
    s.hang(C, "C68", "100n", C0603, (x - 24, y))
    x2, y2 = s.P("J4", 2)
    s.wire((x2, y2), (x2 - 4, y2), (x2 - 4, y2 + 22))
    s.pwr("GND", (x2 - 4, y2 + 22))
    for pin, net in ((3, "SCK_R"), (4, "MOSI_R"), (5, "LCD_RES"), (6, "LCD_DC"), (7, "LCD_CS"), (8, "LCD_BL")):
        s.stub("J4", pin, "L", net, n=12)
    for i, (ref, a, b) in enumerate((("R37", "LCD_SCK", "SCK_R"), ("R38", "LCD_MOSI", "MOSI_R"))):
        yy = 78 + 8 * i
        s.wire((232, yy), (246, yy))
        s.lab(a, (232, yy))
        p = s.ser(R, ref, "33R", R0603, (246, yy))
        s.wire(p, (264, yy))
        s.lab(b, (264, yy), 180)
    s.text("J4: 1 3V3, 2 GND, 3 SCL, 4 SDA, 5 RES, 6 DC, 7 CS, 8 BLK. Отвори з кроком 2 мм під дроти.\n"
           "Порядок виводів на модулях різний: звіряти підписи.", (226, 102))
    # ---------------- базер
    s.text("БАЗЕР (активний, 85 дБ / 10 см)", (226, 112), 2.2, True)
    s.pwr("V_SYS", (262, 122))
    s.wire((262, 122), (272, 122))
    s.sym("Device:Buzzer", "BZ1", "TMB12A05", (276, 128), fp=BUZZ_FP)
    bx, by = s.P("BZ1", 1)
    s.wire((272, 122), (272, by), (bx, by))
    bx2, by2 = s.P("BZ1", 2)
    s.wire((bx2, by2), (262, by2))
    s.two(SCH, "D6", "SS14", SMA, (262, by2), "2", "U", ref_at=(-4.4, -1.27), val_at=(-4.4, 1.27))
    dk = s.P("D6", 1)
    s.wire(dk, (262, 122))
    s.sym(NMOS_P, "Q4", "AO3400A", (260, 142), fp=SOT23)
    s.wire((262, by2), s.P("Q4", 3))
    s.lab("BUZ_D", (262, by2 + 4), 90)
    s.pwr("GND", s.P("Q4", 2))
    gx, gy = s.P("Q4", 1)
    s.wire((gx, gy), (gx - 22, gy))
    s.glab("BUZZ", (gx - 22, gy), 180, "input")
    s.hang(R, "R39", "100k", R0603, (gx - 10, gy))
    # ---------------- світлодіод
    s.text("СВІТЛОДІОД СТАНУ", (226, 160), 2.2, True)
    s.wire((230, 170), (240, 170))
    s.lab("LED_STAT", (230, 170))
    p = s.ser(R, "R65", "1k", R0603, (240, 170))
    s.wire(p, (252, 170))
    p = s.ser(LED, "D14", "LED green", LED0603, (252, 170), pin="2")
    s.wire(p, (264, 170), (264, 172))
    s.pwr("GND", (264, 172))
    s.text("КРІПЛЕННЯ ПЛАТИ: 4 отвори M2,5", (112, 170), 2.2, True)
    for i in range(4):
        s.sym("Mechanical:MountingHole", f"H{i + 1}", "M2.5", (120 + 12 * i, 182),
              fp="MountingHole:MountingHole_2.7mm_M2.5")
    return s


# =================================================================== MODEM
def sheet_modem():
    s = Sheet("modem", "Модем A7670E-FASE: LTE, GNSS, SIM", 6)
    u = "U14"
    s.text("МОДЕМ LTE Cat-1 + GNSS A7670E-FASE", (130, 60), 2.2, True)
    s.sym(f"{LIB}:A7670E_GNSS", u, "A7670E-FASE", (160, 108))
    for pin, net in ((55, "VBAT"), (1, "PWRKEY"), (16, "MDM_RST"), (15, "VDD_1V8"), (66, "MDM_STATUS"),
                     (6, "USB_BOOT"), (24, "MDM_VBUS"), (27, "MDM_DP"), (28, "MDM_DM"), (23, "MDM_DBG"),
                     (97, "GNSS_1V8"), (116, "GNSS_1V8"), (98, "GNSS_EN"), (20, "MK_IN_3")):
        s.stub(u, pin, "L", net, n=12)
    for pin, net in ((9, "MDM_TXD"), (10, "MDM_RXD"), (30, "SIM_VDD"), (31, "USIM_DATA"), (32, "USIM_CLK"),
                     (33, "USIM_RST"), (99, "VDD_AUX"), (50, "U3_TXD"), (96, "GNSS_RXD"), (49, "U3_RXD"),
                     (95, "GNSS_TXD")):
        s.stub(u, pin, "R", net, n=12)
    s.ncp(u, 22, 52, 8, 7, 3, 4, 5, 34, 93, 100)
    s.pwr("GND", s.P(u, 2))

    # ---------------- антена LTE
    x, y = s.P(u, 60)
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
    s.text("Антена LTE: 50 Ом, до 20 мм.", (x + 8, y - 8))

    # ---------------- антена GNSS (рис. 35 документа SIMCom)
    s.text("АНТЕНА GNSS: АКТИВНА, ЖИВЛЕННЯ ВІД МОДЕМА", (226, 112), 2.2, True)
    s.stub(u, 90, "R", "GNSS_ANT", n=12)
    y = 124
    s.wire((228, y), (240, y))
    s.lab("GNSS_ANT", (228, y))
    p = s.ser(C, "C83", "100p/0402", C0402, (240, y))
    s.wire(p, (284, y))
    s.lab("GNSS_RF", (p[0] + 1, y))
    s.hang(C, "C84", "DNP", C0402, (256, y), dnp=True)
    b = s.two(L, "L5", "47n/0402", L0402, (268, y), "1", "U")
    s.wire(b, (268, b[1] - 1), (278, b[1] - 1))
    s.lab("GNSS_BIAS", (268.5, b[1] - 1))
    s.hang(C, "C85", "100n", C0603, (278, b[1] - 1))
    p = s.ser(R, "R83", "10R", R0603, (286, b[1] - 1))
    s.wire((278, b[1] - 1), (286, b[1] - 1))
    s.wire(p, (302, b[1] - 1))
    s.lab("VDD_AUX", (302, b[1] - 1), 180)
    s.sym("Connector:Conn_Coaxial", "J15", "U.FL", (288, y), fp=UFL)
    s.pwr("GND", s.P("J15", 2))
    s.text("Для пасивної антени R83 не запаювати.", (226, 138))

    # ---------------- живлення VBAT
    s.text("ЖИВЛЕННЯ МОДЕМА VBAT (3,4-4,2 В, імпульси до 2 А)", (20, 26), 2.2, True)
    s.pwr("MODEM_3V8", (24, 40))
    s.wire((24, 40), (30, 40))
    p = s.ser(FB, "FB8", "220R/3A", FB0805, (30, 40))
    s.wire(p, (116, 40))
    s.lab("VBAT", (37, 40))
    s.hang(CP, "C70", "220u/10V", TANT_D, (46, 40))
    s.hang(CP, "C71", "220u/10V", TANT_D, (58, 40))
    s.hang(C, "C72", "1u", C0603, (70, 40))
    s.hang(C, "C73", "100n", C0603, (78, 40))
    s.hang(C, "C74", "33p/0402", C0402, (87, 40))
    s.hang(C, "C75", "10p/0402", C0402, (98, 40))
    s.hang(TVS, "D15", "SMF5.0A", SOD123F, (109, 40))
    s.pwr("PWR_FLAG", (116, 40))

    # ---------------- керування
    s.text("КЕРУВАННЯ: PWRKEY, RESET", (20, 60), 2.2, True)
    cpt = c.npn_sw(s, 62, 80, "Q6", "R86", "R87", "MODEM_PWRKEY")
    s.wire(cpt, (cpt[0], 72), (cpt[0] + 10, 72))
    s.lab("PWRKEY", (cpt[0] + 10, 72), 180)
    cpt = c.npn_sw(s, 62, 104, "Q7", "R88", "R89", "MODEM_RESET")
    s.wire(cpt, (cpt[0], 96), (cpt[0] + 10, 96))
    s.lab("MDM_RST", (cpt[0] + 10, 96), 180)
    s.text("Увімкнення: PWRKEY на 50 мс. Вимкнення: PWRKEY на 2,5 с або AT+CPOF, лише потім знімати\n"
           "MODEM_PWR_EN. RESET - тільки аварійно (2,5 с). Конденсаторів на цих лініях немає навмисно.", (20, 124))

    # ---------------- GNSS
    s.text("GNSS: З'ЄДНАННЯ ЗА SIMCom (рис. 28, варіант 1)", (20, 134), 2.2, True)
    s.wire((24, 146), (40, 146))
    s.lab("VDD_1V8", (24, 146))
    s.hang(C, "C86", "2.2u", C0603, (34, 146))
    p = s.ser(R, "R84", "0R", R0603, (40, 146))
    s.wire(p, (58, 146))
    s.lab("GNSS_1V8", (58, 146), 180)
    for i, (ref, val, a, b) in enumerate((("R85", "10k", "MK_IN_3", "GNSS_EN"), ("R90", "1k", "U3_TXD", "GNSS_RXD"),
                                          ("R91", "1k", "GNSS_TXD", "U3_RXD"))):
        y = 162 + 8 * i
        s.wire((24, y), (38, y))
        s.lab(a, (24, y))
        p = s.ser(R, ref, val, R0603, (38, y))
        s.wire(p, (58, y))
        s.lab(b, (58, y), 180)
    s.text("GNSS живиться від самого модема (VDD_EXT 1,8 В), вмикає його модем, дані йдуть у UART3 модема.\n"
           "Контролер читає координати AT-командами через той самий UART, що й LTE.", (20, 190))

    # ---------------- узгодження рівнів
    s.text("УЗГОДЖЕННЯ РІВНІВ 1,8 В <-> 3,3 В", (226, 22), 2.2, True)
    v = "U15"
    s.sym(f"{LIB}:TXU0204", v, "TXU0204", (256, 44))
    s.stub(v, 2, "L", "MDM_TXD", n=10)
    s.stub(v, 3, "L", "MDM_STATUS", n=12)
    s.stub(v, 4, "L", "MDM_RXD", n=10)
    s.ncp(v, 5)
    s.stub(v, 8, "L", "VDD_1V8", n=10)
    x, y = s.P(v, 1)
    s.wire((x, y), (x - 12, y))
    s.lab("VDD_1V8", (x - 11, y))
    s.hang(C, "C76", "100n", C0603, (x - 12, y))
    x, y = s.P(v, 14)
    s.wire((x, y), (x + 12, y))
    s.pwr("3V3", (x, y))
    s.hang(C, "C77", "100n", C0603, (x + 12, y))
    s.pwr("GND", s.P(v, 7))
    x, y = s.P(v, 13)
    s.wire((x, y), (x + 38, y))
    s.glab("MDM_TXD_3V3", (x + 38, y), 0, "output")
    s.pull_up("R81", "10k", (x + 24, y))
    x, y = s.P(v, 12)
    s.wire((x, y), (x + 38, y))
    s.glab("MODEM_STATUS", (x + 38, y), 0, "output")
    s.hang(R, "R82", "100k", R0603, (x + 32, y))
    s.stub(v, 11, "R", n=6, glob="MDM_RXD_3V3", shape="input")
    x, y = s.P(v, 10)
    s.wire((x, y), (x + 4, y), (x + 4, y + 8))
    s.pwr("GND", (x + 4, y + 8))

    # ---------------- SIM
    s.text("SIM: nano-SIM, лоток із кришкою", (226, 148), 2.2, True)
    s.sym("Connector:SIM_Card_Shielded", "J13", "NSIM-2-C", (290, 160),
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
        y = 176 + 7 * i
        s.wire((228, y), (240, y))
        s.lab(a, (228, y), 0)
        p = s.ser(R, ref, "22R", R0603, (240, y))
        s.wire(p, (256, y))
        s.lab(b, (256, y), 180)
    s.sym("Power_Protection:ESDA6V1-5SC6", "U17", "ESDA6V1-5SC6", (276, 191), fp=SOT23_6)
    for pin, net in ((1, "SIM_VDD"), (3, "SIM_RST"), (4, "SIM_CLK"), (5, "SIM_IO")):
        s.stub("U17", pin, "U", net, n=9)
    s.ncp("U17", 6)
    s.pwr("GND", s.P("U17", 2))

    # ---------------- тест-пади
    s.text("ТЕСТ-ПАДИ: оновлення прошивки модема через USB, журнал", (84, 196), 2.2, True)
    for i, (ref, net) in enumerate((("TP17", "MDM_VBUS"), ("TP18", "MDM_DP"), ("TP19", "MDM_DM"),
                                    ("TP20", "USB_BOOT"), ("TP21", "MDM_DBG"), ("TP22", "VDD_1V8"))):
        x = 88 + 20 * i
        s.tp(ref, net, (x, 208))
        s.wire((x, 208), (x + 11, 208))
        s.lab(net, (x + 11, 208), 180)
    s.text("USB_BOOT не тягнути до землі під час звичайного ввімкнення.", (84, 216))
    return s


# ==================================================================== ROOT
def write_root(sheets):
    root = Sheet("root", "TechBIT - пристрій у прикурювачі v2", 1)
    g.ALL_SHEETS.remove(root)
    root.text("TechBIT - ПРИСТРІЙ У ПРИКУРЮВАЧІ v2", (20, 28), 4, True)
    root.text("Один суцільний штекер на автопоїзд. Слухає основні модулі тягача й причепа по Bluetooth Long Range,\n"
              "показує стан 8 коліс, пищить у разі тривоги, передає дані через LTE, роздає модулям час і швидкість із GNSS,\n"
              "заряджає телефон водія. Обробки вібрації тут немає: вона в основних модулях.", (20, 46), 1.8)
    pos = [(20, 60), (120, 60), (220, 60), (20, 116), (120, 116)]
    descr = {
        "power": "Вхід 9-36 В, захист,\nTPS54360B -> 5V_BUCK,\nTPS54360B -> 5V_USB,\nVIN_SENSE",
        "storage": "іоністори 2 x 10 Ф,\nV_SYS через діоди,\nTPS63020 -> 3V3,\nTPS63020 -> MODEM_3V8",
        "usb_phone": "TPS25810,\nUSB-C 5 В / 3 А\nдля телефона",
        "mcu": "ESP32-S3-WROOM-1U,\nекран GC9A01, базер,\nкнопка, термодатчик,\nсервісний роз'єм",
        "modem": "A7670E-FASE: LTE і GNSS,\nnano-SIM, 2 x U.FL,\nTXU0204 1,8 <-> 3,3 В",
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
    root.text("Кола між аркушами: VIN_PROT, 5V_BUCK, 5V_USB, V_SYS, 3V3, MODEM_3V8, VBUS_SVC, GND;\n"
              "VIN_SENSE, VCAP_SENSE, USB_EN, USB_3A, USB_FAULT_N, USB_ATT_N, BUZZ;\n"
              "MODEM_PWR_EN, MODEM_PWRKEY, MODEM_RESET, MODEM_STATUS, MDM_TXD_3V3, MDM_RXD_3V3",
              (20, 176), 1.6)
    root.text("Специфікація: .plans/cab-plug-device-spec.md. Генератор: scripts/gen_cab_plug_v2.py.\n"
              "Схему не правити руками: зміни вносити в генератор і запускати його знову.", (20, 190), 1.6)
    root.write(extra_items=boxes, root=True)


# ====================================================== очікуваний нетлист
# Таблицю складено від руки за задумом схеми, а не з виводу генератора: це незалежна перевірка.
MDM_GND = " ".join(f"U14.{n}" for n in c.A7670_GND)
EXPECTED = f"""
VPLUG_RAW: J1.1 F1.1
VPLUG: F1.2 D2.1 D1.2
VIN_PROT: D1.1 C40.1 C41.1 FB1.1 FB7.1 R57.1
VIN_F: FB1.2 C1.1 C2.1 U1.2
RT_SYS: U1.4 R40.1
BOOT_SYS: U1.1 C46.1
SW_SYS: U1.8 C46.2 D3.1 L1.1
COMP_SYS: U1.6 R43.1 C48.1
COMP_SYS_Z: R43.2 C47.1
FB_SYS: U1.5 R41.2 R42.1
5V_BUCK: L1.2 R41.1 C4.1 C5.1 C49.1 TP1.1 D4.2 D13.2
VIN_U: FB7.2 C43.1 C44.1 U9.2
RT_USB: U9.4 R46.1
BOOT_USB: U9.1 C50.1
SW_USB: U9.8 C50.2 D10.1 L3.1
COMP_USB: U9.6 R49.1 C52.1
COMP_USB_Z: R49.2 C51.1
FB_USB: U9.5 R47.2 R48.1
5V_USB: L3.2 R47.1 C53.1 C54.1 C45.1 TP2.1 U4.2 U4.3 U4.4 U4.5 U4.7 C26.1 C27.1 C29.1
VIN_SENSE: R57.2 R58.1 C61.1 U7.39
V_SYS: D4.1 D12.1 D11.1 C55.1 TP3.1 U2.10 U2.11 U2.12 C20.1 C21.1 U3.10 U3.11 C30.1 C31.1 BZ1.1 D6.1
CAP_CHG: D13.1 R53.1
VCAP: R53.2 C58.1 R54.1 TP4.1 R59.1 D12.2
VCAP_MID: C58.2 C59.1 R54.2 R55.1
VCAP_SENSE: R59.2 R60.1 C60.1 U7.38
VINA_3V3: U2.1 C22.1
L1_3V3: U2.8 U2.9 L2.1
L2_3V3: U2.6 U2.7 L2.2
FB_3V3: U2.3 R20.2 R21.1
3V3: U2.4 U2.5 R20.1 C23.1 C24.1 C25.1 TP5.1 R51.1 R33.1 R35.1 R36.1 U7.2 C62.1 C63.1 R61.1 R62.1 R63.1 R64.1 J3.9 J4.1 C67.1 C68.1 U15.14 C77.1 R81.1
VINA_3V8: U3.1 C32.1
L1_3V8: U3.8 U3.9 L4.1
L2_3V8: U3.6 U3.7 L4.2
FB_3V8: U3.3 R30.2 R31.1
MODEM_3V8: U3.4 U3.5 R30.1 C33.1 C34.1 C35.1 TP6.1 R50.1 FB8.1
EN_3V8: U3.12 R45.2 R44.1 Q9.1
MODEM_PWR_EN: R45.1 U7.24
DISCHG_R: R50.2 Q5.3
DISCHG_G: Q5.1 R51.2 Q9.3
VBUS_SVC: D11.2 J3.2
GND: J1.2 D2.2 C40.2 C41.2 C1.2 C2.2 R40.2 U1.7 U1.9 D3.2 C47.2 C48.2 R42.2 C4.2 C5.2 C49.2 C43.2 C44.2 R46.2 U9.7 U9.9 D10.2 C51.2 C52.2 R48.2 C53.2 C54.2 C45.2 R58.2 C61.2 C55.2 C59.2 R55.2 R60.2 C60.2 U2.2 U2.15 U2.13 C20.2 C21.2 C22.2 R21.2 C23.2 C24.2 C25.2 U3.2 U3.15 U3.13 C30.2 C31.2 C32.2 R31.2 C33.2 C34.2 C35.2 R44.2 Q5.2 Q9.2 TP7.1 U4.12 U4.21 C26.2 C27.2 C29.2 C28.2 D5.2 R34.2 J11.A1 J11.A12 J11.B1 J11.B12 J11.SH U7.1 U7.40 U7.41 C62.2 C63.2 C64.2 J3.1 J3.10 C65.2 SW1.2 TH1.2 C66.2 J4.2 C67.2 C68.2 Q4.2 R39.2 D14.1 {MDM_GND} C81.2 C82.2 J14.2 C84.2 C85.2 J15.2 C70.2 C71.2 C72.2 C73.2 C74.2 C75.2 D15.2 Q6.2 R87.2 Q7.2 R89.2 C86.2 U15.7 U15.10 C76.2 C77.2 R82.2 J13.5 J13.SH C78.2 U17.2
USB_EN: U4.6 R33.2 U7.18
USB_3A: U4.8 R34.1 U7.19
USB_FAULT_N: U4.1 R35.2 U7.20
USB_ATT_N: U4.19 R36.2 U7.21
REF: U4.10 R32.1
REF_RTN: U4.9 R32.2
CC1: U4.11 J11.A5
CC2: U4.13 J11.B5
VBUS_PH: U4.14 U4.15 C28.1 D5.1 J11.A4 J11.A9 J11.B4 J11.B9
DCP: J11.A6 J11.A7 J11.B6 J11.B7
EN: U7.3 R61.2 C64.1 J3.5
BOOT: U7.27 R62.2 J3.6
USB_DN: U7.13 J3.3
USB_DP: U7.14 J3.4
TXD0: U7.37 J3.7
RXD0: U7.36 J3.8
BTN: U7.5 R63.2 C65.1 SW1.1
TEMP: U7.4 R64.2 TH1.1 C66.1
LCD_SCK: U7.10 R37.1
LCD_MOSI: U7.9 R38.1
SCK_R: R37.2 J4.3
MOSI_R: R38.2 J4.4
LCD_RES: U7.7 J4.5
LCD_DC: U7.8 J4.6
LCD_CS: U7.6 J4.7
LCD_BL: U7.11 J4.8
BUZZ: U7.12 Q4.1 R39.1
BUZ_D: Q4.3 D6.2 BZ1.2
LED_STAT: U7.25 R65.1
LED_A: R65.2 D14.2
MODEM_PWRKEY: U7.32 R86.1
MODEM_RESET: U7.23 R88.1
MODEM_STATUS: U7.35 U15.12 R82.1
MDM_TXD_3V3: U7.33 U15.13 R81.2
MDM_RXD_3V3: U7.34 U15.11
VBAT: FB8.2 C70.1 C71.1 C72.1 C73.1 C74.1 C75.1 D15.1 U14.55 U14.56 U14.57
PWRKEY: U14.1 Q6.3
PWRKEY_B: R86.2 R87.1 Q6.1
MDM_RST: U14.16 Q7.3
MDM_RST_B: R88.2 R89.1 Q7.1
VDD_1V8: U14.15 U15.1 U15.8 C76.1 C86.1 R84.1 TP22.1
GNSS_1V8: R84.2 U14.97 U14.116
MK_IN_3: U14.20 R85.1
GNSS_EN: R85.2 U14.98
U3_TXD: U14.50 R90.1
GNSS_RXD: R90.2 U14.96
GNSS_TXD: U14.95 R91.1
U3_RXD: R91.2 U14.49
VDD_AUX: U14.99 R83.2
GNSS_BIAS: R83.1 C85.1 L5.2
GNSS_ANT: U14.90 C83.1
GNSS_RF: C83.2 C84.1 L5.1 J15.1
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
EXPECTED_NC = ("U1.3 U9.3 U2.14 U3.14 U4.16 U4.17 U4.18 U4.20 J11.A8 J11.B8 "
               "U7.15 U7.16 U7.17 U7.22 U7.26 U7.28 U7.29 U7.30 U7.31 "
               "U15.5 U15.6 U15.9 U17.6 J13.6 "
               "U14.22 U14.52 U14.8 U14.7 U14.3 U14.4 U14.5 U14.34 U14.93 U14.100 "
               + " ".join(f"U14.{n}" for n in c.A7670_UNUSED
                          if n not in (20, 49, 50, 95, 96, 97, 98, 99, 100, 116))).split()


def check_parts(sheets):
    missing = set()
    for sh in sheets:
        for it in sh.items:
            if not it.startswith("(symbol") or "(dnp yes)" in it or "(in_bom no)" in it:
                continue
            ref = it.split('(property "Reference" "')[1].split('"')[0]
            val = it.split('(property "Value" "')[1].split('"')[0]
            if '"LCSC"' not in it and ref not in NO_LCSC:
                missing.add(f"{ref} ({val})")
    if missing:
        print("БЕЗ НОМЕРА LCSC:", ", ".join(sorted(missing)))
    return not missing


# -------------------------------------------------------- посадкові місця
def write_footprints():
    d = os.path.join(OUT, f"{LIB}.pretty")
    os.makedirs(d, exist_ok=True)
    kic = os.path.join(HERE, "..", "kicad")
    shutil.copy(os.path.join(kic, "comm_node_v2", "TechBIT_v2.pretty", "SIMCom_A7670_LCC-124.kicad_mod"), d)
    shutil.copy(os.path.join(kic, "main_module_v2", "TechBIT_main.pretty", "ESP32-S3-WROOM-1U.kicad_mod"), d)
    fnt = "(effects (font (size 1 1) (thickness 0.15)))"
    # іоністор Ø10 x 30 мм лежить на платі: виводи загнуті на 90 градусів, корпус іде в бік +X
    body = f'''(footprint "Supercap_D10.0mm_L30.0mm_P5.00mm_Lying"
\t(version 20241229)
\t(generator "techbit_gen")
\t(layer "F.Cu")
\t(descr "Supercapacitor D10 x L30 mm, 5 mm pitch, lying flat, leads bent 90 deg. Pad 1 = plus")
\t(property "Reference" "REF**" (at 18 -6.2 0) (layer "F.SilkS") {fnt})
\t(property "Value" "Supercap" (at 18 6.2 0) (layer "F.Fab") {fnt})
\t(attr through_hole)
\t(fp_rect (start 2.5 -5) (end 32.5 5) (stroke (width 0.1) (type solid)) (fill no) (layer "F.Fab"))
\t(fp_line (start 0 -2.5) (end 2.5 -2.5) (stroke (width 0.1) (type solid)) (layer "F.Fab"))
\t(fp_line (start 0 2.5) (end 2.5 2.5) (stroke (width 0.1) (type solid)) (layer "F.Fab"))
\t(fp_rect (start 2.4 -5.1) (end 32.6 5.1) (stroke (width 0.12) (type solid)) (fill no) (layer "F.SilkS"))
\t(fp_rect (start -1.2 -5.25) (end 32.75 5.25) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))
\t(fp_text user "+" (at 0 -4.3 0) (layer "F.SilkS") {fnt})
\t(pad "1" thru_hole roundrect (at 0 -2.5) (size 1.9 1.9) (drill 0.9) (layers "*.Cu" "*.Mask") (roundrect_rratio 0.2))
\t(pad "2" thru_hole circle (at 0 2.5) (size 1.9 1.9) (drill 0.9) (layers "*.Cu" "*.Mask"))
)
'''
    with open(os.path.join(d, "Supercap_D10.0mm_L30.0mm_P5.00mm_Lying.kicad_mod"), "w", encoding="utf-8") as f:
        f.write(body)
    with open(os.path.join(OUT, "fp-lib-table"), "w", encoding="utf-8") as f:
        f.write(f'(fp_lib_table\n  (version 7)\n  (lib (name "{LIB}")(type "KiCad")'
                f'(uri "${{KIPRJMOD}}/{LIB}.pretty")(options "")(descr "TechBIT v2"))\n)\n')


def verify():
    g.EXPECTED = EXPECTED
    g.EXPECTED_NC = EXPECTED_NC
    return g.verify()


def main():
    os.makedirs(OUT, exist_ok=True)
    build_custom()
    sheets = [sheet_power(), sheet_storage(), sheet_usb(), sheet_mcu(), sheet_modem()]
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
    write_footprints()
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
