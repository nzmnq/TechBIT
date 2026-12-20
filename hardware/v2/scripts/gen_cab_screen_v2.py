#!/usr/bin/env python3
"""Генератор схеми кабінного приладу TechBIT v2 (KiCad 10): одна плата `cab_screen_v2`.

Прилад за формою як Spotify Car Thing: екран 3,5", праворуч ручка, під нею кнопка.
  живлення  USB-C 5 В від зарядки водія; 3V3 - понижувач TPS563201, MODEM_3V8 - понижувач-підвищувач TPS63020
  мозок     ESP32-S3-WROOM-1-N8R2
  екран     готовий модуль MSP3525 (3,5" IPS, ST7796U, без сенсора) на роз'ємі J4
  зв'язок   модем A7670E-FASE: LTE і GNSS
Специфікація: .plans/cab-plug-device-spec.md, п. 16.

Символ модема й набір деталей скрипт бере з gen_cab_round_v2.py, решту малює сам. Після генерації
експортує нетлист через kicad-cli і порівнює його з таблицею EXPECTED (кожен вивід -> очікуване коло).

Запуск:  python3 scripts/gen_cab_screen_v2.py
Поза macOS шляхи до KiCad задають змінні KICAD_CLI, KICAD_SYMBOL_DIR і KICAD_FOOTPRINT_DIR.
"""
import json
import os
import re
import shutil
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_cab_round_v2 as r  # noqa: E402

c, g = r.c, r.g
HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = "cab_screen_v2"
OUT = os.path.normpath(os.path.join(HERE, "..", "kicad", PROJECT))
LIB, mm, q = g.LIB, g.mm, g.q

for m in (g, c, r):
    m.OUT = OUT
    m.PROJECT = PROJECT
g.DATE = "2026-12-17"
g.REV = "A"
g.NS = uuid.UUID("5e0b7c42-91ad-4f6e-b3d8-2c7a60f1e945")
g.ROOT_UUID = g.uid("root")
g._pwr_n[0] = 0
g._flg_n[0] = 0
g.ALL_SHEETS.clear()
RAILS = {"5V", "3V3", "MODEM_3V8"}
c.RAILS = RAILS
g.RAILS.clear()
g.RAILS.update(RAILS)
c.TITLE_NOTE = "Кабінний прилад v2: екран 3,5\", ручка, LTE, GNSS, живлення 5 В USB-C"

Sheet = c.Sheet
R, C, L, FB, CP, SCH, TVS = c.R, c.C, c.L, c.FB, c.CP, c.SCH, c.TVS
NPN, NMOS_P = c.NPN, c.NMOS_P
R0402, C0402, R0603, C0603, C0805, C1206 = c.R0402, c.C0402, c.R0603, c.C0603, c.C0805, c.C1206
SOT23, SOT23_6, SOD123F, SMA, TANT_D, UFL, FB0805 = c.SOT23, c.SOT23_6, c.SOD123F, c.SMA, c.TANT_D, c.UFL, c.FB0805
S3 = c.S3
VSON14 = r.VSON14
FP_S3 = f"{LIB}:ESP32-S3-WROOM-1_EdgeNotch"
FP_LCD = "Connector_PinSocket_2.54mm:PinSocket_1x14_P2.54mm_Vertical"
FP_ENC = "Rotary_Encoder:RotaryEncoder_Alps_EC11E-Switch_Vertical_H20mm"
FP_BTN = "Button_Switch_THT:SW_PUSH_6mm_H5mm"
M3, M25 = "MountingHole:MountingHole_3.2mm_M3", "MountingHole:MountingHole_2.7mm_M2.5"

g.PARTS.update({
    "TPS563201": ("C116592", "TPS563201DDCR"),
    "2.2u/4.5A": ("C167206", "FXL0420-2R2-M"),
    "33k 1%": ("C4216", "0603WAF3302T5E"),
    "100n/0402": ("C1525", "CL05B104KO5NNNC"),
    "1u/0402": ("C52923", "CL05A105KA5NQNC"),
    "ESP32-S3-WROOM-1-N8R2": ("C2913204", "ESP32-S3-WROOM-1-N8R2"),
    "EC11E15244B2": ("C470754", "EC11E15244B2"),
    "10n": ("C100042", "CC0603KRX7R9BB103"),                  # C57112 закінчився на LCSC
    "27n/0402": ("C12669", "LQG15HS27NJ02D"),                # власний резонанс від 1,7 ГГц; у 47 нГн він від 1,0 ГГц
    "BTN": ("C393938", "TS665CJ"),
    "LCD MSP3525": ("C2905423", "KH-2.54FH-1X20P-H8.5"),      # гніздо 1 x 20, відрізати 14
})
NO_LCSC = set()


def side(s, net, at, k, n=4):
    r.side_pwr(s, net, at, k, n)


# =================================================================== POWER
def buck(s, X, Y, u, k, rail, en, CI, CB, L_, RT, RTval, RB, CO, tp):
    """TPS563201: вхід 5V, вихід rail. Vout = 0,768 В * (1 + RT/RB)."""
    s.sym("Regulator_Switching:TPS563201", u, "TPS563201", (X, Y), fp=SOT23_6)
    x, y = s.P(u, 3)
    s.wire((x, y), (x - 30, y))
    s.pwr("5V", (x - 30, y))
    s.hang(C, CI, "22u/10V", C1206, (x - 24, y))
    if en:
        s.stub(u, 5, "L", n=8, glob=en, shape="input")
    else:                                                       # увімкнено завжди
        ex, ey = s.P(u, 5)
        s.wire((ex, ey), (ex - 3, ey), (ex - 3, y))
    s.pwr("GND", s.P(u, 1))
    sx, sy = s.P(u, 2)
    bx, by = s.P(u, 6)
    s.wire((bx, by), (bx + 18, by))                             # C між VBST і SW стоїть вертикально
    s.lab(f"BST_{k}", (bx + 9, by))
    ty = sy - 8
    p = s.two(C, CB, "100n", C0603, (bx + 18, by), "1", "U")
    s.wire(p, (p[0], ty))
    s.wire((sx, sy), (sx + 3, sy), (sx + 3, ty), (p[0] + 6, ty))
    s.lab(f"SW_{k}", (sx + 4, ty))
    sy = ty
    o = s.ser(L, L_, "2.2u/4.5A", r.L_BB, (p[0] + 6, sy))
    s.wire(o, (o[0] + 66, sy))
    c.fb_divider(s, o[0] + 14, sy, f"FB_{k}", RT, RTval, RB, "10k 1%")
    s.stub(u, 4, "R", f"FB_{k}", n=8)
    for i, ref in enumerate(CO):
        s.hang(C, ref, "22u/10V", C1206, (o[0] + 26 + 11 * i, sy))
    s.pwr(rail, (o[0] + 50, sy))
    s.pwr("PWR_FLAG", (o[0] + 58, sy))
    s.tp(tp, rail, (o[0] + 66, sy))
    return o[0] + 66, sy


def buckboost(s, X, Y, u, k, rail, en, CI, CA, L_, RT, RB, RBval, CO, tp):
    """TPS63020: вхід 5V, вихід rail. Vout = 0,5 В * (1 + RT/RB). Тримає вихід і тоді, коли вхід нижчий за нього."""
    s.sym(f"{LIB}:TPS63020", u, "TPS63020", (X, Y))
    x, y = s.P(u, 10)
    s.wire((x, y), (x - 58, y))
    s.pwr("5V", (x - 58, y))
    s.hang(C, CI[0], "10u/10V", C0805, (x - 51, y))             # ліворуч від мітки EN, щоб написи не накладалися
    s.hang(C, CI[1], "10u/10V", C0805, (x - 40, y))
    s.stub(u, 12, "L", n=8, glob=en, shape="input")
    side(s, "5V", s.P(u, 13), -1)                               # PS/SYNC = 1: завжди ШІМ 2,4 МГц, без пачок
    ax, ay = s.P(u, 1)
    s.wire((ax, ay), (ax - 12, ay))
    s.lab(f"VINA_{k}", (ax - 11.5, ay))
    s.hang(C, CA, "100n", C0603, (ax - 12, ay))
    for pin in (2, 15):
        s.pwr("GND", s.P(u, pin))
    x8, y8 = s.P(u, 8)
    x6, y6 = s.P(u, 6)
    s.wire((x8, y8), (x8 + 4, y8), (x8 + 4, y8 - 6))
    p = s.ser(L, L_, "1.5u/5A", r.L_BB, (x8 + 4, y8 - 6))
    s.wire(p, (x6 + 14, y8 - 6), (x6 + 14, y6), (x6, y6))
    s.lab(f"L1_{k}", (x8 + 0.5, y8))
    s.lab(f"L2_{k}", (x6 + 5, y6))
    vx, vy = s.P(u, 4)
    s.wire((vx, vy), (vx + 72, vy))
    c.fb_divider(s, vx + 22, vy, f"FB_{k}", RT, "1M", RB, RBval)
    s.stub(u, 3, "R", f"FB_{k}", n=8)
    s.ncp(u, 14)
    for i, ref in enumerate(CO):
        s.hang(C, ref, "22u/10V", C1206, (vx + 34 + 10 * i, vy))
    s.pwr(rail, (vx + 64, vy))
    s.tp(tp, rail, (vx + 72, vy))
    return vx + 72, vy


def sheet_power():
    s = Sheet("power", "Живлення: USB-C 5 В, 3V3, MODEM_3V8", 2)
    s.text("ВХІД: USB-C 5 В ВІД ЗАРЯДКИ ВОДІЯ", (20, 26), 2.2, True)
    s.text("R1, R2 (5,1 кОм) кажуть зарядці, що під'єднано споживача: працює й кабель C-C.\n"
           "Потрібна зарядка 5 В / 3 А: модем бере імпульси. Нижче 4,5 В на вході U1 (3V3) уже поза паспортом.\n"
           "D+ і D- йдуть у ESP32-S3: через цей самий роз'єм прошиваємо прилад із комп'ютера.", (20, 42))
    s.sym("Connector:USB_C_Receptacle_USB2.0_16P", "J11", "USB-C", (40, 76),
          fp="Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12")
    x, y = s.P("J11", "A4")
    s.wire((x, y), (x + 106, y))
    s.hang(TVS, "D5", "SMF5.0A", SOD123F, (x + 56, y))
    s.hang(C, "C1", "22u/10V", C1206, (x + 68, y))
    s.hang(C, "C2", "22u/10V", C1206, (x + 80, y))
    s.pwr("5V", (x + 90, y))
    s.pwr("PWR_FLAG", (x + 98, y))
    s.tp("TP1", "5V", (x + 106, y))
    for pin, net in (("A5", "CC1"), ("B5", "CC2")):
        s.stub("J11", pin, "R", net, n=8)
    xs = s.P("J11", "A7")[0]
    for p1, p2, net in (("A7", "B7", "USB_CON_DN"), ("A6", "B6", "USB_CON_DP")):
        y1, y2 = s.P("J11", p1)[1], s.P("J11", p2)[1]
        s.wire((xs, y1), (xs + 3, y1), (xs + 3, y2), (xs, y2))
        s.wire((xs + 3, y1), (xs + 16, y1))
        s.lab(net, (xs + 16, y1), 180)
    s.ncp("J11", "A8", "B8")
    gx, gy = s.P("J11", "A1")
    sx, sy = s.P("J11", "SH")
    s.wire((sx, sy), (gx, gy))
    s.pwr("GND", (gx, gy))
    s.wire((gx, gy), (gx + 8, gy))
    s.pwr("PWR_FLAG", (gx + 8, gy))
    for i, (ref, net) in enumerate((("R1", "CC1"), ("R2", "CC2"))):
        s.wire((76 + 14 * i, 74), (82 + 14 * i, 74))
        s.lab(net, (76 + 14 * i, 74))
        s.hang(R, ref, "5.1k", R0603, (82 + 14 * i, 74))
    s.sym("Power_Protection:USBLC6-2SC6", "U5", "USBLC6-2SC6", (128, 82), fp=SOT23_6)
    s.stub("U5", 1, "L", "USB_CON_DP", n=12)
    s.stub("U5", 3, "L", "USB_CON_DN", n=12)
    s.stub("U5", 6, "R", n=8, glob="USB_DP", shape="bidirectional")
    s.stub("U5", 4, "R", n=8, glob="USB_DN", shape="bidirectional")
    s.pwr("5V", s.P("U5", 5))
    s.pwr("GND", s.P("U5", 2))
    # ---------------- вимір входу
    s.text("ВИМІР 5 В", (190, 26), 2.2, True)
    s.text("VBUS_SENSE = половина входу. Якщо під навантаженням вхід просідає нижче 4,6 В,\n"
           "прошивка показує «слабка зарядка або кабель».", (190, 34))
    s.pwr("5V", (196, 46))
    b = s.two(R, "R3", "100k", R0603, (196, 46), "1", "D")
    s.wire(b, (196, b[1] + 4))
    s.hang(R, "R4", "100k", R0603, (196, b[1] + 4))
    s.wire((196, b[1] + 2), (220, b[1] + 2))
    s.hang(C, "C3", "100n", C0603, (209, b[1] + 2))
    s.glab("VBUS_SENSE", (220, b[1] + 2), 0, "output")
    # ---------------- понижувачі
    s.text("3V3 = 0,768 В * (1 + 33/10) = 3,30 В: ESP32, ПІДТЯЖКИ", (20, 112), 2.2, True)
    buck(s, 70, 132, "U1", "3V3", "3V3", None, "C10", "C11", "L1", "R10", "33k 1%", "R11", ("C12", "C13"), "TP2")
    s.text("MODEM_3V8 = 0,5 В * (1 + 1000/150) = 3,83 В: ЛИШЕ МОДЕМ", (20, 160), 2.2, True)
    s.text("TPS63020 - понижувач-підвищувач: тримає 3,83 В, навіть коли кабель і зарядка під імпульсом модема просідають\n"
           "до 4 В і нижче. Понижувач TPS563201 тут не годиться: із 5 В на 3,8 В йому бракує запасу за коефіцієнтом\n"
           "заповнення (мін. пауза до 310 нс за 580 кГц). EN притягнутий до землі: без команди контролера модем\n"
           "знеструмлений. R23 розряджає вихід: після вимкнення чекати щонайменше 3 с, щоб модем стартував із нуля.",
           (20, 168))
    x, y = buckboost(s, 100, 198, "U2", "3V8", "MODEM_3V8", "MODEM_PWR_EN", ("C20", "C21"), "C24", "L2", "R20", "R21",
                     "150k 1%", ("C22", "C23", "C25"), "TP3")
    s.wire((x, y), (x + 8, y))
    s.hang(R, "R23", "1k", R0603, (x + 8, y))
    s.wire((200, 110), (226, 110))
    s.glab("MODEM_PWR_EN", (200, 110), 180, "input")
    s.tp("TP7", "MODEM_PWR_EN", (226, 110))
    s.hang(R, "R22", "100k", R0603, (208, 110))
    s.tp("TP4", "GND", (230, 76), down=True)
    s.wire((230, 76), (222, 76))
    s.pwr("GND", (222, 76))
    return s


# ===================================================================== MCU
S3_NETS = {
    "IO4": ("VBUS_SENSE", "input"), "IO5": ("BUZZ", "output"), "IO6": ("MODEM_PWR_EN", "output"),
    "IO7": ("MODEM_STATUS_N", "input"), "IO15": ("MODEM_PWRKEY", "output"), "IO16": ("MODEM_RESET", "output"),
    "IO17": ("MDM_TXD_3V3", "input"), "IO18": ("MDM_RXD_3V3", "output"),
    "USB_D-": ("USB_DN", "bidirectional"), "USB_D+": ("USB_DP", "bidirectional"),
}
S3_LOCAL = {
    "EN": "EN", "IO0": "BOOT", "IO9": "LCD_RST", "IO10": "LCD_CS", "IO11": "LCD_MOSI", "IO12": "LCD_SCK",
    "IO13": "LCD_MISO", "IO14": "LCD_DC", "IO21": "LCD_LED", "IO47": "SD_CS", "IO38": "ENC_A", "IO39": "ENC_B",
    "IO40": "ENC_SW", "IO41": "BTN", "TXD0": "TXD0", "RXD0": "RXD0",
}
S3_NC = ("IO1", "IO2", "IO3", "IO8", "IO35", "IO36", "IO37", "IO42", "IO45", "IO46", "IO48")


def sheet_mcu():
    s = Sheet("mcu", "Контролер, екран, ручка, кнопка, базер", 3)
    s.text("КОНТРОЛЕР ESP32-S3-WROOM-1-N8R2", (112, 26), 2.2, True)
    s.text("N8R2, а не R8: з пам'яттю R8 модуль працює лише до 65 °C, а на панелі під склом буває гарячіше.\n"
           "Bluetooth Long Range і антена 2,4 ГГц - у самому модулі, антена висить у вирізі плати.", (112, 36))
    s.sym(S3, "U7", "ESP32-S3-WROOM-1-N8R2", (160, 100), fp=FP_S3)
    num = c.pin_by_name(S3)

    def d(name):
        return "L" if s.P("U7", num[name])[0] < 160 else "R"

    for name, (net, shape) in S3_NETS.items():
        s.stub("U7", num[name], d(name), n=6, glob=net, shape=shape)
    for name, net in S3_LOCAL.items():
        s.stub("U7", num[name], d(name), net, n=11)
    s.ncp("U7", *(num[n] for n in S3_NC))
    x, y = s.P("U7", num["3V3"])
    s.wire((x, y), (x, y - 20))
    s.pwr("3V3", (x, y - 20))
    s.wire((x, y - 16), (x + 22, y - 16))
    s.hang(C, "C63", "100n", C0603, (x + 12, y - 16))
    s.hang(C, "C62", "22u/10V", C1206, (x + 22, y - 16))
    s.pwr("GND", s.P("U7", 1))
    s.text("Екран сидить на «швидких» виводах SPI2 (IO10-IO13). VBUS_SENSE - на АЦП1.\n"
           "IO35-37 не зайняті навмисно: тоді підійде й модуль із пам'яттю R8. IO3, IO45, IO46 - виводи конфігурації.",
           (112, 154))
    # ---------------- EN і BOOT
    s.text("СКИДАННЯ І РЕЖИМ ПРОШИВКИ", (20, 26), 2.2, True)
    s.text("SW2 на платі: тримати під час увімкнення,\nякщо звичайна прошивка по USB не запускається.", (20, 34))
    for ref_r, name, yy in (("R61", "EN", 54), ("R62", "BOOT", 78)):
        s.pull_up(ref_r, "10k", (36, yy))
        s.wire((36, yy), (56, yy))
        s.lab(name, (42, yy))
    s.hang(C, "C64", "1u", C0603, (56, 54))
    s.sym("Switch:SW_Push", "SW2", "BOOT", (60, 78), fp=c.SW_FP)
    s.wire((64, 78), (70, 78), (70, 82))
    s.pwr("GND", (70, 82))
    # ---------------- ручка
    s.text("РУЧКА З НАТИСКАННЯМ І КНОПКА ПІД НЕЮ", (20, 108), 2.2, True)
    s.text("Натиснути ручку - «почув». Крутити - інший екран або яскравість. Кнопка - назад, утримати - самоперевірка.",
           (20, 114))
    s.sym("Device:RotaryEncoder_Switch_MP", "SW3", "EC11E15244B2", (60, 136), fp=FP_ENC)
    for pin, net, dd in (("A", "ENC_A", "L"), ("B", "ENC_B", "L"), ("S1", "ENC_SW", "R")):
        s.stub("SW3", pin, dd, net, n=8)
    for pin, k in (("C", -1), ("S2", 1)):
        side(s, "GND", s.P("SW3", pin), k, 14 if k < 0 else 4)
    s.pwr("GND", s.P("SW3", "MP"))
    for i, (rr, cc, net) in enumerate((("R40", "C40", "ENC_A"), ("R41", "C41", "ENC_B"), ("R42", "C42", "ENC_SW"))):
        x = 24 + 28 * i
        s.pull_up(rr, "10k", (x, 168))
        s.wire((x, 168), (x + 12, 168))
        s.lab(net, (x + 1, 168))
        s.hang(C, cc, "10n", C0603, (x + 12, 168))
    s.pull_up("R63", "10k", (24, 200))
    s.wire((24, 200), (44, 200))
    s.lab("BTN", (28, 200))
    s.hang(C, "C65", "100n", C0603, (36, 200))
    s.sym("Switch:SW_Push", "SW1", "BTN", (48, 200), fp=FP_BTN)
    s.wire((52, 200), (58, 200), (58, 204))
    s.pwr("GND", (58, 204))
    # ---------------- екран
    s.text("ЕКРАН MSP3525: 3,5\" IPS 480 x 320, ST7796U, SPI", (232, 26), 2.2, True)
    s.text("Модуль вставляється своїми штирями в гніздо J4. Живлення - 5 В: у модуля свій стабілізатор 3,3 В.\n"
           "LED = 1 - підсвітка світить, ШІМ міняє яскравість. Виводи 10-13 - сенсор, у MSP3525 його немає.\n"
           "Вивід 14 - карта microSD на самому модулі.", (232, 38))
    s.sym("Connector_Generic:Conn_01x14", "J4", "LCD MSP3525", (300, 76), fp=FP_LCD)
    x, y = s.P("J4", 1)
    s.wire((x, y), (x - 54, y))
    s.pwr("5V", (x - 54, y))
    s.hang(C, "C67", "22u/10V", C1206, (x - 46, y))
    s.hang(C, "C68", "100n", C0603, (x - 32, y))
    side(s, "GND", s.P("J4", 2), -1, 18)
    for pin, net in ((3, "LCD_CS"), (4, "LCD_RST"), (5, "LCD_DC"), (6, "MOSI_R"), (7, "SCK_R"), (8, "LCD_LED"),
                     (9, "LCD_MISO"), (14, "SD_CS")):
        s.stub("J4", pin, "L", net, n=12)
    s.ncp("J4", 10, 11, 12, 13)
    for i, (ref, a, b) in enumerate((("R37", "LCD_SCK", "SCK_R"), ("R38", "LCD_MOSI", "MOSI_R"))):
        yy = 106 + 8 * i
        s.wire((236, yy), (250, yy))
        s.lab(a, (236, yy))
        p = s.ser(R, ref, "33R", R0603, (250, yy))
        s.wire(p, (268, yy))
        s.lab(b, (268, yy), 180)
    # ---------------- базер
    s.text("БАЗЕР (активний, 85 дБ / 10 см)", (232, 134), 2.2, True)
    s.pwr("5V", (268, 146))
    s.wire((268, 146), (278, 146))
    s.sym("Device:Buzzer", "BZ1", "TMB12A05", (282, 152), fp=r.BUZZ_FP)
    bx, by = s.P("BZ1", 1)
    s.wire((278, 146), (278, by), (bx, by))
    bx2, by2 = s.P("BZ1", 2)
    s.wire((bx2, by2), (268, by2))
    s.two(SCH, "D6", "SS14", SMA, (268, by2), "2", "U", ref_at=(-4.4, -1.27), val_at=(-4.4, 1.27))
    s.wire(s.P("D6", 1), (268, 146))
    s.sym(NMOS_P, "Q4", "AO3400A", (266, 166), fp=SOT23)
    s.wire((268, by2), s.P("Q4", 3))
    s.lab("BUZ_D", (268, by2 + 4), 90)
    s.pwr("GND", s.P("Q4", 2))
    gx, gy = s.P("Q4", 1)
    s.wire((gx, gy), (gx - 22, gy))
    s.glab("BUZZ", (gx - 22, gy), 180, "input")
    s.hang(R, "R39", "100k", R0603, (gx - 10, gy))
    # ---------------- тест-пади, кріплення
    s.text("ЖУРНАЛ ESP32 (запасний UART) І КРІПЛЕННЯ", (112, 176), 2.2, True)
    for i, (ref, net) in enumerate((("TP5", "TXD0"), ("TP6", "RXD0"))):
        x = 116 + 18 * i
        s.tp(ref, net, (x, 192))
        s.wire((x, 192), (x + 9, 192))
        s.lab(net, (x + 9, 192), 180)
    s.text("H1, H2 - стійки M3 x 11 мм під екран. H3-H5 - гвинти M2,5 до корпусу.", (112, 200))
    for i in range(5):
        s.sym("Mechanical:MountingHole", f"H{i + 1}", "M3" if i < 2 else "M2.5", (118 + 14 * i, 212),
              fp=M3 if i < 2 else M25)
    return s


# =================================================================== MODEM
def level_shifters(s):
    """Узгодження рівнів на MMBT3904 замість мікросхеми: схема із загальною базою, як у документах SIMCom."""
    s.text("УЗГОДЖЕННЯ РІВНІВ 1,8 В <-> 3,3 В НА ТРАНЗИСТОРАХ", (226, 22), 2.2, True)
    s.text("До 115 200 бод. Без живлення модема обидві лінії «мовчать», струм у модем не тече.", (226, 28))
    for q_, x, rb, rc, emit, coll, up in (("Q8", 254, "R96", "R97", ("MDM_TXD", None), ("MDM_TXD_3V3", "output"), "3V3"),
                                          ("Q9", 296, "R98", "R99", ("MDM_RXD_3V3", "input"), ("MDM_RXD", None), "VDD_1V8")):
        s.sym(NPN, q_, "MMBT3904", (x, 48), fp=SOT23)
        bx, by = s.P(q_, 1)
        p = s.two(R, rb, "4.7k", R0603, (bx, by), "2", "L")
        s.wire(p, (p[0] - 6, by))
        s.lab("VDD_1V8", (p[0] - 6, by))
        ex, ey = s.P(q_, 2)
        kx, ky = s.P(q_, 3)
        s.wire((ex, ey), (ex, ey + 2), (ex + 8, ey + 2))
        s.glab(emit[0], (ex + 8, ey + 2), 0, emit[1]) if emit[1] else s.lab(emit[0], (ex + 8, ey + 2), 180)
        s.wire((kx, ky), (kx + 8, ky))
        s.glab(coll[0], (kx + 8, ky), 0, coll[1]) if coll[1] else s.lab(coll[0], (kx + 8, ky), 180)
        t = s.two(R, rc, "4.7k", R0603, (kx, ky), "2", "U")
        if up == "3V3":
            s.pwr("3V3", t)
        else:
            s.wire(t, (t[0] + 10, t[1]))
            s.lab(up, (t[0] + 10, t[1]), 180)


def sheet_modem():
    """Аркуш модема з gen_cab_round_v2.py; мікросхему U15 замінено транзисторами Q8-Q10."""
    import inspect
    src = inspect.getsource(r.sheet_modem)
    a = src.index("    # ---------------- узгодження рівнів")
    b = src.index("    # ---------------- SIM")
    src = src[:a] + '''    level_shifters(s)
    cpt = c.npn_sw(s, 262, 76, "Q10", "R78", "R79", "MDM_STATUS", glob=False)
    s.pull_up("R77", "10k", cpt)
    s.wire(cpt, (cpt[0] + 10, cpt[1]))
    s.glab("MODEM_STATUS_N", (cpt[0] + 10, cpt[1]), 0, "output")
    s.text("MODEM_STATUS_N = 0: модем працює.", (284, 80))
    s.wire((70, 146), (112, 146))
    s.lab("GNSS_1V8", (70, 146))
    s.hang(C, "C87", "100n/0402", C0402, (82, 146))
    s.hang(C, "C88", "100n/0402", C0402, (97, 146))
    s.hang(C, "C89", "1u/0402", C0402, (112, 146))
    s.text("C87 і C89 - біля виводу 97 (живлення GNSS), C88 - біля виводу 116 (резервне живлення).", (70, 162))
    s.text("L5: 27 нГн із власним резонансом від 1,7 ГГц - на 1575 МГц ще дросель.", (226, 144))

''' + src[b:]
    if src.count('"47n/0402"') != 1:
        raise SystemExit("sheet_modem: дросель L5 не знайдено")
    src = src.replace('"47n/0402"', '"27n/0402"')
    ns = dict(vars(r), level_shifters=level_shifters)
    exec(compile(src, "sheet_modem", "exec"), ns)
    return ns["sheet_modem"]()


# ==================================================================== ROOT
def write_root(sheets):
    root = Sheet("root", "TechBIT - кабінний прилад v2", 1)
    g.ALL_SHEETS.remove(root)
    root.text("TechBIT - КАБІННИЙ ПРИЛАД v2 (cab_screen_v2)", (20, 28), 4, True)
    root.text("Прилад на панелі: екран 3,5\", ручка, кнопка. Слухає основні модулі тягача й причепа по Bluetooth Long Range,\n"
              "показує стан 8 коліс, подає звук, шле дані через LTE, роздає модулям час і швидкість із GNSS.\n"
              "Обробки вібрації тут немає: вона в основних модулях. Живлення - 5 В USB-C від зарядки водія.", (20, 46), 1.8)
    descr = {"power": "USB-C 5 В, захист,\nTPS563201 -> 3V3,\nTPS63020 -> MODEM_3V8",
             "mcu": "ESP32-S3-WROOM-1,\nекран MSP3525, ручка,\nкнопка, базер",
             "modem": "A7670E-FASE: LTE і GNSS,\nnano-SIM, 2 x U.FL,\nрівні 1,8 <-> 3,3 В"}
    boxes = []
    for sh, (x, y) in zip(sheets, [(20, 60), (120, 60), (220, 60)]):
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
    root.text("Кола між аркушами: 5V, 3V3, MODEM_3V8, GND; VBUS_SENSE, USB_DP, USB_DN, BUZZ; MODEM_PWR_EN, MODEM_PWRKEY,\n"
              "MODEM_RESET, MODEM_STATUS_N, MDM_TXD_3V3, MDM_RXD_3V3", (20, 130), 1.6)
    root.text("Специфікація: .plans/cab-plug-device-spec.md, п. 16. Генератор: scripts/gen_cab_screen_v2.py.\n"
              "Схему не правити руками: зміни вносити в генератор і запускати його знову.", (20, 146), 1.6)
    root.write(extra_items=boxes, root=True)


# ====================================================== очікуваний нетлист
# Таблицю складено від руки за задумом схеми, а не з виводу генератора: це незалежна перевірка.
EXPECTED = f"""
5V: J11.A4 J11.A9 J11.B4 J11.B9 D5.1 C1.1 C2.1 TP1.1 U5.5 R3.1 U1.3 U1.5 C10.1 U2.10 U2.11 U2.13 C20.1 C21.1 J4.1 C67.1 C68.1 BZ1.1 D6.1
CC1: J11.A5 R1.1
CC2: J11.B5 R2.1
USB_CON_DP: J11.A6 J11.B6 U5.1
USB_CON_DN: J11.A7 J11.B7 U5.3
USB_DP: U5.6 U7.14
USB_DN: U5.4 U7.13
VBUS_SENSE: R3.2 R4.1 C3.1 U7.4
BST_3V3: U1.6 C11.1
SW_3V3: U1.2 C11.2 L1.1
FB_3V3: U1.4 R10.2 R11.1
3V3: L1.2 R10.1 C12.1 C13.1 TP2.1 U7.2 C62.1 C63.1 R61.1 R62.1 R40.1 R41.1 R42.1 R63.1 R97.1 R77.1
VINA_3V8: U2.1 C24.1
L1_3V8: U2.8 U2.9 L2.1
L2_3V8: U2.6 U2.7 L2.2
FB_3V8: U2.3 R20.2 R21.1
MODEM_3V8: U2.4 U2.5 R20.1 C22.1 C23.1 C25.1 TP3.1 R23.1 FB8.1
MODEM_PWR_EN: U2.12 R22.1 U7.6 TP7.1
EN: U7.3 R61.2 C64.1
BOOT: U7.27 R62.2 SW2.1
LCD_RST: U7.17 J4.4
LCD_CS: U7.18 J4.3
LCD_MOSI: U7.19 R38.1
MOSI_R: R38.2 J4.6
LCD_SCK: U7.20 R37.1
SCK_R: R37.2 J4.7
LCD_MISO: U7.21 J4.9
LCD_DC: U7.22 J4.5
LCD_LED: U7.23 J4.8
SD_CS: U7.24 J4.14
ENC_A: U7.31 SW3.A R40.2 C40.1
ENC_B: U7.32 SW3.B R41.2 C41.1
ENC_SW: U7.33 SW3.S1 R42.2 C42.1
BTN: U7.34 R63.2 C65.1 SW1.1
TXD0: U7.37 TP5.1
RXD0: U7.36 TP6.1
BUZZ: U7.5 Q4.1 R39.1
BUZ_D: Q4.3 D6.2 BZ1.2
MODEM_PWRKEY: U7.8 R86.1
MODEM_RESET: U7.9 R88.1
MODEM_STATUS_N: U7.7 Q10.3 R77.2
MDM_TXD_3V3: U7.10 Q8.3 R97.2
MDM_RXD_3V3: U7.11 Q9.2
VBAT: FB8.2 C70.1 C71.1 C72.1 C73.1 C74.1 C75.1 D15.1 U14.55 U14.56 U14.57
PWRKEY: U14.1 Q6.3
PWRKEY_B: R86.2 R87.1 Q6.1
MDM_RST: U14.16 Q7.3
MDM_RST_B: R88.2 R89.1 Q7.1
VDD_1V8: U14.15 C86.1 R84.1 TP22.1 R96.1 R98.1 R99.1
TXD_B: R96.2 Q8.1
RXD_B: R98.2 Q9.1
MDM_TXD: U14.9 Q8.2
MDM_RXD: U14.10 Q9.3 R99.2
MDM_STATUS: U14.66 R78.1
STATUS_B: R78.2 R79.1 Q10.1
GNSS_1V8: R84.2 U14.97 U14.116 C87.1 C88.1 C89.1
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
GND: J11.A1 J11.A12 J11.B1 J11.B12 J11.SH R1.2 R2.2 D5.2 C1.2 C2.2 U5.2 R4.2 C3.2 U1.1 C10.2 R11.2 C12.2 C13.2 U2.2 U2.15 C20.2 C21.2 C24.2 R21.2 C22.2 C23.2 C25.2 R22.2 R23.2 TP4.1 U7.1 U7.40 U7.41 C62.2 C63.2 C64.2 SW2.2 SW3.C SW3.S2 SW3.MP C40.2 C41.2 C42.2 C65.2 SW1.2 J4.2 C67.2 C68.2 Q4.2 R39.2 Q10.2 R79.2 {r.MDM_GND} C81.2 C82.2 J14.2 C84.2 C85.2 J15.2 C70.2 C71.2 C72.2 C73.2 C74.2 C75.2 D15.2 Q6.2 R87.2 Q7.2 R89.2 C86.2 C87.2 C88.2 C89.2 J13.5 J13.SH C78.2 U17.2
"""
EXPECTED_NC = ("U2.14 J11.A8 J11.B8 U7.39 U7.38 U7.15 U7.12 U7.28 U7.29 U7.30 U7.35 U7.26 U7.16 U7.25 J4.10 J4.11 J4.12 J4.13 "
               "U17.6 J13.6 U14.22 U14.52 U14.8 U14.7 U14.3 U14.4 U14.5 U14.34 U14.93 U14.100 "
               + " ".join(f"U14.{n}" for n in c.A7670_UNUSED
                          if n not in (20, 49, 50, 95, 96, 97, 98, 99, 100, 116))).split()


# -------------------------------------------------------- посадкові місця
def fp_wroom():
    """ESP32-S3-WROOM-1 з бібліотеки KiCad: отвори термопада 0,2 -> 0,3 мм, а велику заборонену зону антени
    (48 x 21 мм) замінено вирізом у платі під самою антеною. Контур деталі - лише корпус модуля."""
    base = os.environ.get("KICAD_FOOTPRINT_DIR", "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")
    t = open(os.path.join(base, "RF_Module.pretty", "ESP32-S3-WROOM-1.kicad_mod"), encoding="utf-8").read()
    if t.count("(drill 0.2)") != 12:
        raise SystemExit("ESP32-S3-WROOM-1 у бібліотеці KiCad змінився: перевірити теплові отвори")
    t = t.replace('(footprint "ESP32-S3-WROOM-1"', '(footprint "ESP32-S3-WROOM-1_EdgeNotch"')
    t = t.replace("(drill 0.2)", "(drill 0.3)")
    t = re.sub(r'\n\t\(fp_line(?:(?!\n\t\)).)*?\(layer "F\.CrtYd"\)(?:(?!\n\t\)).)*?\n\t\)', "", t, flags=re.S)
    t = re.sub(r'\n\t\(fp_text user "KEEP-OUT ZONE".*?\n\t\)', "", t, flags=re.S)
    i = t.index("\n\t(zone\n")
    j = t.index("\n\t)", i) + 3
    crt = ('\n\t(fp_rect (start -9.75 -13) (end 9.75 13.45) (stroke (width 0.05) (type solid)) (fill no) '
           '(layer "F.CrtYd"))')
    t = t[:i] + crt + t[j:]
    if t.count("F.CrtYd") != 1:
        raise SystemExit("контур ESP32-S3-WROOM-1 не розпізнано")
    return t


def write_footprints():
    d = os.path.join(OUT, f"{LIB}.pretty")
    os.makedirs(d, exist_ok=True)
    # 20 внутрішніх земляних площадок 2,1 x 2,1 мм: вікно трафарета 1,7 x 1,7 мм (65 % площі), щоб модуль не «плавав»
    t = open(os.path.join(HERE, "..", "kicad", "archive", "comm_node_v2", "TechBIT_v2.pretty",
                          "SIMCom_A7670_LCC-124.kicad_mod"), encoding="utf-8").read()
    big = '(size 2.1 2.1) (layers "F.Cu" "F.Paste" "F.Mask")'
    if t.count(big) != 20:
        raise SystemExit("SIMCom_A7670_LCC-124: внутрішніх земляних площадок не 20")
    with open(os.path.join(d, "SIMCom_A7670_LCC-124.kicad_mod"), "w", encoding="utf-8") as f:
        f.write(t.replace(big, big + " (solder_paste_margin -0.2)"))
    with open(os.path.join(d, "ESP32-S3-WROOM-1_EdgeNotch.kicad_mod"), "w", encoding="utf-8") as f:
        f.write(fp_wroom())
    with open(os.path.join(d, r.DSJ14_NAME + ".kicad_mod"), "w", encoding="utf-8") as f:
        f.write(r.fp_dsj14())
    with open(os.path.join(OUT, "fp-lib-table"), "w", encoding="utf-8") as f:
        f.write(f'(fp_lib_table\n  (version 7)\n  (lib (name "{LIB}")(type "KiCad")'
                f'(uri "${{KIPRJMOD}}/{LIB}.pretty")(options "")(descr "TechBIT v2"))\n)\n')


def verify():
    g.EXPECTED, g.EXPECTED_NC = EXPECTED, EXPECTED_NC
    return g.verify()


def main():
    os.makedirs(os.path.join(OUT, "output"), exist_ok=True)
    r.build_custom()
    sheets = [sheet_power(), sheet_mcu(), sheet_modem()]
    for sh in sheets:
        sh.write()
    write_root(sheets)
    keep = RAILS | {"A7670E_GNSS", "TPS63020"}
    with open(os.path.join(OUT, f"{LIB}.kicad_sym"), "w", encoding="utf-8") as f:
        f.write('(kicad_symbol_lib\n\t(version 20251024)\n\t(generator "techbit_gen")\n'
                '\t(generator_version "10.0")\n')
        for name in g.CUSTOM:
            if name in keep:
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
    r.NO_LCSC = NO_LCSC
    ok = r.check_parts(sheets)
    if "--no-verify" not in sys.argv:
        ok = verify() and ok
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
