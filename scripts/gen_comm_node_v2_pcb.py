#!/usr/bin/env python3
"""Генератор плати зв'язкового вузла TechBIT v2 (KiCad 10).

Запускати інтерпретатором Python із KiCad (потрібен модуль pcbnew):

  PY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9
  $PY scripts/gen_comm_node_v2_pcb.py place    # розміщення, ручні траси, перевірка
  $PY scripts/gen_comm_node_v2_pcb.py route    # те саме + Freerouting + полігони + перевірки

Увага: етап route розводить усю плату заново. Плату ревізії B у репозиторії зроблено інакше:
з готової плати ревізії A скриптом comm_node_v2_revb_patch.py, який міняє лише кут зі слотом
microSD і лінії карти. Таблиця розміщення тут відповідає ревізії B (без LoRa, слот згори).

Плата 100 x 100 мм, 4 шари:
  F.Cu    деталі та сигнали
  In1.Cu  суцільна земля (трасувальник її не чіпає)
  In2.Cu  транзит живлення (VIN_PROT до ключа шини, MODEM_3V8 до модема) і сигнали
  B.Cu    сигнали; тут же лоток SIM і тест-пади модема (слот microSD з ревізії B стоїть згори)

Допоміжні функції (нетлист, траси, переходи, файл проєкту) беремо з генератора плати
осьового вузла. Координати в таблицях - міліметри від лівого верхнього кута плати.
"""
import json
import math
import os
import subprocess
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_axle_node_v2_pcb as a  # noqa: E402

a.PRJ = os.path.normpath(os.path.join(HERE, "..", "kicad", "comm_node_v2"))
a.NAME = "comm_node_v2"
a.W = a.H = 100.0
W = H = 100.0
PRJ, NAME = a.PRJ, a.NAME
OX, OY = a.OX, a.OY
EDGE = a.EDGE_TO_PINS
mm, to_mm, P = a.mm, a.to_mm, a.P
add_track, add_via, pad_xy = a.add_track, a.add_via, a.pad_xy
F, B = "F", "B"
PLACE = {}


def put(ref, x, y, rot=0, side=F):
    if ref in PLACE:
        raise SystemExit(f"{ref} placed twice")
    PLACE[ref] = (x, y, rot, side)


# клемники: (перший вивід x, y, кут); корпус дивиться назовні
CONNECTORS = {
    "J10": (33.55, EDGE, 180),      # PWR_IN, верхній край: +24V, GND, KL15
    "J6": (43.0, H - EDGE, 0),      # BUS_OUT, нижній край: +24V, GND, CANH, CANL, SHIELD
    "J1": (EDGE, 45.5, 270),        # KNOCK_L, лівий край
    "J2": (EDGE, 71.0, 270),        # TC_L
    "J3": (W - EDGE, 52.5, 90),     # KNOCK_R, правий край
    "J4": (W - EDGE, 74.5, 90),     # TC_R
}

MODEM = (80.0, 24.5)                # центр U14
AFE_DX, AFE_DY = 13.0, 23.0         # зсув аналогового блока відносно плати осьового вузла
CAN_DX, CAN_DY = 13.0, 26.0


def buck(u, x, y, boot, d, l, l_dx, l_y, rt, comp_r, comp_c, comp_c2, fb_lo, fb_hi, cin, fb_in):
    """Понижувач TPS54360B: розміщення однакове для обох, відрізняється лише дросель.
    Виводи U (rot 0): ліворуч 1 BOOT, 2 VIN, 3 EN, 4 RT; праворуч 5 FB, 6 COMP, 7 GND, 8 SW."""
    put(u, x, y)
    put(boot, x, y - 3.8)                       # між BOOT (1) і SW (8), над мікросхемою
    put(d, x + 7.5, y - 3.0)                    # діод: катод (1) до SW, анод (2) праворуч на землю
    put(l, x + l_dx, y + l_y)                   # дросель: вивід 1 над виводом SW
    put(rt, x - 1.5, y + 4.0)
    put(comp_r, x + 5.4, y + 0.7)
    put(comp_c, x + 8.5, y + 0.7)
    put(fb_lo, x + 5.4, y + 2.6)                # FB -> GND
    put(fb_hi, x + 5.4, y + 4.3, 180)           # вихід -> FB
    put(comp_c2, x + 8.5, y + 2.6)
    put(cin[0], x - 6.3, y - 1.9, 180)          # вхідні конденсатори: плюс до виводу VIN
    put(cin[1], x - 6.3, y + 2.0, 180)
    if fb_in:
        put(fb_in[0], x + fb_in[1], y + fb_in[2], fb_in[3])


def table():
    PLACE.clear()
    # ---- кріплення
    put("H1", 4.0, 4.0)
    put("H2", 96.0, 4.0)
    put("H3", 4.0, 96.0)
    put("H4", 96.0, 96.0)

    # ---- контролер ESP32-S3-WROOM-1U: антенний роз'єм модуля дивиться в лівий край
    # (rot 90: виводи 1-14 знизу, 15-26 праворуч, 27-40 згори)
    put("U7", 10.8, 24.5, 90)
    put("C63", 3.0, 36.3, 0)                    # 3V3 біля виводів 1-2
    put("C62", 7.0, 36.4, 0)
    put("R61", 10.8, 36.3, 0)                   # EN
    put("C64", 14.0, 36.3, 0)
    # USB-C на верхньому краї над контролером, захист і резистори CC під ним
    put("J11", 13.37, 3.2, 180)
    put("U12", 13.4, 10.9, 0)
    put("R63", 9.5, 9.9, 0)
    put("R64", 17.2, 9.9, 0)
    # над правими виводами контролера: послідовний резистор SD_CLK і вхід KL15
    put("R68", 20.55, 12.5, 90)
    put("R59", 30.45, 12.5, 90)

    # ---- вхід живлення (J10 на верхньому краї)
    put("D1", 35.2, 12.4, 180)                  # анод (2) до J10.1, катод (1) = VIN_PROT
    put("D2", 44.55, 5.6, 90)                   # TVS: VIN_PROT (1) знизу, GND згори
    put("C40", 30.4, 21.0, 270)                 # плюс (1) згори
    put("C42", 30.4, 33.8, 270)
    put("C41", 37.3, 20.9, 90)

    # ---- понижувач 2: MODEM_3V8, 3,8 В для модема (поруч із модемом)
    buck("U9", 47.5, 17.0, "C50", "D10", "L3", 7.6, -10.4, "R46", "R49", "C51", "C52",
         "R48", "R47", ("C43", "C44"), ("FB7", -10.6, 0.2, 270))
    put("C53", 61.1, 14.3, 270)                 # вихідні конденсатори: плюс (1) згори, під L3.2
    put("C54", 63.7, 14.3, 270)
    put("R44", 42.8, 21.6, 0)                   # EN
    put("R45", 42.8, 23.4, 0)
    put("Q9", 47.0, 24.2, 0)                    # розряд виходу
    put("R51", 51.2, 23.4, 0)
    put("Q5", 55.4, 24.3, 0)
    put("R50", 60.9, 18.5, 0)
    put("R52", 60.9, 21.0, 0)
    put("TP16", 61.5, 24.5)

    # ---- понижувач 1: 5V_MOD
    buck("U1", 45.5, 38.5, "C46", "D3", "L1", 5.72, -8.5, "R40", "R43", "C47", "C48",
         "R42", "R41", ("C1", "C2"), ("FB1", -6.3, -4.6, 0))
    put("C4", 58.1, 30.5, 270)
    put("C5", 60.6, 30.5, 270)
    put("C49", 63.1, 30.5, 270)
    put("TP1", 59.0, 35.5)
    put("TP14", 34.8, 42.6)

    # ---- монітор живлення PFAIL і дільник VIN_SENSE (між понижувачами)
    put("U10", 39.0, 24.4, 0)
    for ref, col, row in (("R54", 0, 0), ("R55", 1, 0), ("C59", 2, 0),
                          ("C60", 0, 1), ("R56", 1, 1), ("R57", 0, 2),
                          ("R58", 1, 2), ("C61", 2, 2)):
        put(ref, 38.0 + 3.2 * col, 27.4 + 1.8 * row, 0)

    # ---- стабілізатор 3,3 В і V_SYS (під контролером, ліворуч)
    put("U2", 20.5, 42.4, 0)
    put("C57", 12.2, 42.0, 90)
    put("C9", 14.5, 42.0, 90)
    put("C55", 13.4, 45.2, 0)
    put("C56", 19.0, 47.2, 0)
    put("D4", 29.0, 42.4, 0)
    put("D11", 29.0, 46.2, 0)
    # кнопки, світлодіоди, вхід KL15
    put("SW1", 15.5, 54.5, 0)
    put("SW2", 15.5, 61.0, 0)
    put("R62", 22.0, 61.0, 90)
    put("TP13", 22.6, 64.6)
    put("R65", 23.2, 50.4, 0)
    put("D13", 26.6, 50.4, 0)
    put("R66", 23.2, 52.2, 0)
    put("D14", 26.6, 52.2, 0)
    put("Q4", 23.6, 55.6, 0)
    put("R67", 28.5, 54.4, 0)
    put("C86", 28.5, 56.2, 0)
    put("R84", 28.5, 58.0, 0)

    # ---- модем A7670E, антена LTE, живлення VBAT
    put("U14", MODEM[0], MODEM[1], 0)
    put("C80", 80.0, 10.1, 90)                  # RF: вивід 60 -> C80 -> R80 -> J14
    put("R80", 80.0, 7.5, 90)
    put("C81", 81.5, 8.6, 0)                    # DNP, плече П-фільтра
    put("C82", 81.5, 6.15, 0)                   # DNP
    put("J14", 80.0, 3.0, 90)                   # U.FL: сигнальний контакт знизу
    put("C75", 83.5, 9.7, 90)                   # 10 пФ і 33 пФ просто над виводами VBAT
    put("C74", 84.7, 9.7, 90)
    put("C73", 86.4, 9.3, 90)
    put("C72", 88.1, 9.3, 90)
    put("C70", 87.7, 3.2, 0)                    # танталовий, плюс ліворуч
    put("FB8", 90.6, 6.7, 180)
    put("D15", 91.2, 9.3, 0)
    put("C71", 96.9, 14.3, 270)                 # другий танталовий праворуч від модема
    put("R90", 96.5, 20.3, 0)                   # світлодіод NETLIGHT
    put("R91", 96.5, 22.1, 0)
    put("Q8", 96.5, 25.0, 0)
    put("R92", 96.5, 28.0, 0)
    put("D16", 96.5, 29.8, 0)
    # перетворювач рівнів UART і ключі PWRKEY / RESET під модемом
    put("U15", 70.6, 42.0, 0)
    put("C76", 67.4, 46.2, 0)
    put("C79", 70.6, 46.2, 0)
    put("C77", 73.8, 46.2, 0)
    put("R81", 67.4, 48.0, 0)
    put("R82", 70.6, 48.0, 0)
    put("Q6", 70.0, 51.4, 0)
    put("R86", 73.6, 50.4, 0)
    put("R87", 73.6, 52.2, 0)
    put("Q7", 70.0, 55.2, 0)
    put("R88", 73.6, 54.2, 0)
    put("R89", 73.6, 56.0, 0)
    # SIM: резистори і захист згори, слот на нижньому боці
    put("U17", 79.3, 40.5, 0)
    put("C78", 82.6, 40.3, 90)
    put("R93", 84.3, 40.3, 90)
    put("R94", 85.9, 40.3, 90)
    put("R95", 87.5, 40.3, 90)
    put("J13", 81.0, 47.5, 0, B)
    # тест-пади модема на нижньому боці, під модемом
    put("TP17", 77.0, 31.5, 0, B)
    put("TP18", 80.5, 31.5, 0, B)
    put("TP19", 84.0, 31.5, 0, B)
    put("TP21", 73.5, 31.5, 0, B)
    put("TP20", 73.5, 20.5, 0, B)
    put("TP22", 73.5, 26.0, 0, B)

    # ---- розширювач виводів, підтяжки I2C, запасний іоністор (DNP)
    put("U13", 79.5, 47.2, 0)
    put("C65", 85.0, 45.2, 0)
    put("R30", 86.6, 47.2, 0)
    put("R31", 86.6, 49.0, 0)
    put("C58", 74.8, 62.5, 0, B)                # запасний іоністор (DNP) - знизу
    put("R53", 87.2, 55.0, 0)
    put("D12", 87.2, 60.0, 90)

    # ---- аналоговий тракт, АЦП, фільтри AVDD / VREF: як на платі осьового вузла, зі зсувом
    for ref, x, y, rot in (
        ("R22", 42.3, 26.2, 0), ("R23", 45.6, 26.2, 0), ("R24", 48.9, 26.2, 0),
        ("U4", 37.0, 33.0, 0), ("C17", 35.3, 29.0, 0), ("C18", 38.7, 29.0, 0),
        ("R11", 20.9, 33.6, 0), ("C19", 25.0, 33.6, 0), ("C20", 30.0, 28.95, 0),
        ("R12", 30.0, 31.0, 0), ("D8", 29.5, 34.4, 0), ("R13", 29.4, 37.4, 0),
        ("R14", 25.8, 37.4, 0), ("R15", 33.4, 37.6, 270), ("C21", 31.2, 40.0, 270),
        ("C22", 29.0, 40.3, 270), ("TP6", 24.5, 29.6, 0),
        ("R17", 53.1, 33.6, 180), ("C24", 49.0, 33.6, 180), ("C25", 44.0, 28.95, 180),
        ("R18", 44.0, 31.0, 180), ("D9", 44.5, 34.4, 180), ("R19", 44.6, 37.4, 180),
        ("R20", 48.2, 37.4, 180), ("R21", 40.6, 37.6, 270), ("C26", 42.8, 40.0, 270),
        ("C27", 45.0, 40.3, 270), ("TP7", 49.5, 29.6, 0),
        ("U5", 37.0, 45.4, 90), ("C33", 31.6, 46.0, 0), ("C32", 31.6, 48.1, 0),
        ("C28", 32.0, 51.2, 0), ("C29", 35.4, 51.2, 90), ("C30", 37.4, 51.2, 90),
        ("C31", 40.6, 51.2, 0), ("R25", 43.0, 44.2, 0),
        ("FB2", 22.8, 41.0, 0), ("C13", 22.8, 43.2, 0), ("C14", 22.8, 45.4, 0),
        ("R9", 26.3, 41.0, 0), ("R10", 26.3, 42.8, 0), ("C15", 26.3, 45.0, 0),
        ("C16", 26.3, 47.2, 0), ("TP2", 22.8, 48.2, 0), ("TP3", 26.3, 49.8, 0),
    ):
        put(ref, x + AFE_DX, y + AFE_DY, rot)
    put("D6", 14.8, 24.5 + AFE_DY, 0)           # захист біля KNOCK_L
    put("D7", 59.6 + 26.0, 29.5 + AFE_DY, 180)  # захист біля KNOCK_R

    # ---- термопари: дзеркально біля TC_L / TC_R
    for ref, x, y, rot in (
        ("U6", 15.3, 49.75, 0), ("FB3", 12.6, 44.8, 0), ("FB4", 12.6, 54.7, 0),
        ("R26", 16.0, 44.8, 0), ("R27", 16.0, 54.7, 0), ("R32", 19.2, 44.3, 0),
        ("R33", 19.5, 47.2, 90), ("C38", 19.5, 50.6, 90), ("R34", 19.5, 54.4, 0),
        ("C34", 15.0, 56.6, 0), ("C36", 15.0, 58.3, 0),
    ):
        put(ref, x, y + AFE_DY, rot)
    for ref, x, y, rot in (
        ("U8", 58.7, 49.75, 180), ("FB5", 61.4, 54.7, 180), ("FB6", 61.4, 44.8, 180),
        ("R28", 58.0, 54.7, 180), ("R29", 58.0, 44.8, 180), ("R37", 54.8, 44.3, 180),
        ("R36", 54.5, 47.2, 270), ("C39", 54.5, 50.6, 90), ("R35", 54.5, 54.4, 180),
        ("C35", 59.0, 56.6, 0), ("C37", 59.0, 58.3, 0),
    ):
        put(ref, x + 26.0, y + AFE_DY, rot)

    # ---- CAN: як на платі осьового вузла, над BUS_OUT
    for ref, x, y, rot in (
        ("U3", 45.0, 56.0, 180), ("C10", 50.2, 54.6, 90), ("C11", 50.2, 57.9, 90),
        ("R4", 45.0, 59.8, 0), ("R7", 38.8, 53.9, 0), ("R8", 38.8, 55.6, 0),
        ("L2", 38.2, 58.8, 0), ("D5", 32.5, 59.0, 90), ("R5", 26.2, 54.6, 0),
        ("R6", 26.2, 57.2, 0), ("C12", 22.5, 55.9, 90), ("JP1", 21.0, 60.2, 0),
        ("JP2", 25.0, 60.2, 0),
    ):
        put(ref, x + CAN_DX, y + CAN_DY, rot)

    # ---- ключ живлення шини BTT6050 (праворуч від BUS_OUT)
    put("U11", 84.5, 91.7, 180)                 # виходи 10-12 ліворуч, до запобіжника
    put("F2", 75.0, 91.7, 180)                  # BUS_SW (1) праворуч, +24V_BUS (2) ліворуч
    put("D18", 70.3, 85.0, 0)
    put("C85", 67.5, 91.7, 90)
    put("R60", 65.5, 94.6, 90)
    put("TP25", 67.8, 98.2)
    put("C84", 79.2, 96.2, 0)
    put("C87", 84.5, 85.2, 90)                  # VIN_PROT (1) знизу, до термопада U11
    put("D17", 76.3, 84.9, 0)
    put("C83", 80.0, 84.0, 0)
    put("R78", 80.0, 85.8, 0)
    put("R77", 89.4, 87.8, 90)
    put("R75", 89.4, 91.0, 90)
    put("R74", 89.4, 94.2, 90)
    put("R79", 89.4, 97.4, 90)
    put("R83", 91.2, 91.0, 90)
    put("R76", 91.2, 94.2, 90)

    # ---- слот microSD (ревізія B): лівий нижній кут згори, на місці модуля LoRa.
    #      Ряд контактів дивиться праворуч; підтяжки стовпчиком навпроти своїх контактів,
    #      розв'язка живлення навпроти контакту 4.
    put("J12", 17.9, 91.6, 270)
    put("R72", 27.0, 87.3, 180)                 # SD_D2
    put("R73", 27.0, 88.95, 180)                # SD_D3
    put("R69", 27.0, 90.6, 180)                 # SD_CMD
    put("R70", 27.0, 95.2, 180)                 # SD_D0
    put("R71", 27.0, 96.85, 180)                # SD_D1
    put("C69", 30.3, 92.4, 0)
    put("C68", 30.4, 94.3, 0)

    # ---- ряд тест-падів між аналоговою частиною і CAN
    for i, ref in enumerate(("TP24", "TP15", "TP26", "TP27", "TP5", "TP4", "TP8", "TP9", "TP10",
                             "TP23", "TP11", "TP12")):
        put(ref, 24.0 + 3.1 * i + (15.0 if i >= 9 else 0.0), 77.2)


TP_LABEL = {   # підпис і зсув по y відносно тест-пада
    "TP24": ("PF", -1.9), "TP15": ("TX0", -1.9), "TP26": ("MTX", -1.9), "TP27": ("MRX", -1.9),
    "TP5": ("GND", -1.9), "TP4": ("3V3", -1.9), "TP8": ("BCK", 1.9), "TP9": ("LR", 1.9),
    "TP10": ("DIN", 1.9), "TP23": ("GND", -1.9), "TP11": ("H", -1.9), "TP12": ("L", -1.9),
}

NETCLASSES = {
    "Power": dict(track=0.5, nets=[
        "3V3", "5V_MOD", "AVDD", "VBUS", "/power/V_SYS", "/power/VIN_F", "/power/VIN_M",
        "/power/+24V_IN", "/power/SW_5V", "/power/SW_3V8", "Net-(D12-A)", "Net-(Q5-D)"]),
    "Bus24": dict(track=0.8, nets=["+24V_BUS", "VIN_PROT", "/bus_can/BUS_SW", "MODEM_3V8",
                                   "/modem/VBAT"]),
}
a.NETCLASSES = NETCLASSES

# теплові переходи під термопадами MCP9600 (як на платі осьового вузла)
# площадки, які з'єднуємо з полігоном землі суцільно: термопади понижувачів і тісні виводи USB-C
SOLID_PADS = {(r, p) for r in ("U1", "U9") for p in ("7", "9")} | \
             {("J11", p) for p in ("A1", "A12", "B1", "B12")}
DNP_EXTRA = {"D12"}                 # у схемі позначено DNP, а в номіналі цього слова немає
THERMAL = [(15.3, 49.75), (14.45, 48.90), (16.15, 48.90), (14.45, 50.60), (16.15, 50.60)]
FIXED_GND_VIAS = ([(x, y + AFE_DY) for x, y in THERMAL] +
                  [(x + 69.4, y + AFE_DY) for x, y in THERMAL])
# заборонені зони під модемом (рис. 4 документа SIMCom), відносно центра модуля
MODEM_KEEPOUT = [(-10.9, -9.2, -8.85, -6.8), (1.45, 2.1, 3.55, 4.2)]


class Ctx:
    """Плата і все потрібне для ручного трасування."""

    def __init__(self, board, net):
        self.board, self.net = board, net

    def xy(self, ref, pin):
        return pad_xy(self.board, ref, pin)

    def track(self, netname, pts, w, layer=pcbnew.F_Cu):
        add_track(self.board, self.net(netname), layer, w, pts)

    def via(self, netname, x, y, dia=0.6, drill=0.3):
        return add_via(self.board, self.net(netname), x, y, dia_mm=dia, drill_mm=drill)

    def gnd(self, x, y):
        return self.via("GND", x, y, 0.55, 0.3)


def preroute_bucks(c):
    """SW, BOOT і FB обох понижувачів: коротко, на F.Cu, без переходів."""
    for u, sw, boot, fbn, cb, d, l, out, co, rlo, rhi in (
        ("U9", "/power/SW_3V8", "Net-(U9-BOOT)", "/power/FB_3V8", "C50", "D10", "L3",
         "MODEM_3V8", ("C53", "C54"), "R48", "R47"),
        ("U1", "/power/SW_5V", "Net-(U1-BOOT)", "/power/FB_5V", "C46", "D3", "L1",
         "5V_MOD", ("C4", "C5", "C49"), "R42", "R41"),
    ):
        p8, p1, p5 = c.xy(u, 8), c.xy(u, 1), c.xy(u, 5)
        cb1, cb2 = c.xy(cb, 1), c.xy(cb, 2)
        d1, l1, l2 = c.xy(d, 1), c.xy(l, 1), c.xy(l, 2)
        # SW: вивід 8 -> угору до дроселя; відгалуження до катода діода і до конденсатора BOOT
        c.track(sw, [p8, (p8[0], l1[1])], 1.0)
        c.track(sw, [(p8[0], d1[1]), d1], 1.0)
        c.track(sw, [cb2, (p8[0], cb2[1])], 0.4)
        # BOOT: вивід 1 -> конденсатор
        c.track(boot, [p1, (p1[0], cb1[1]), cb1], 0.4)
        # FB: вивід 5 -> спільна точка дільника
        lo1, hi2 = c.xy(rlo, 1), c.xy(rhi, 2)
        c.track(fbn, [p5, (lo1[0] - 0.9, p5[1]), lo1, hi2], 0.25)
        # вихід: дросель -> вихідні конденсатори
        first = c.xy(co[0], 1)
        c.track(out, [l2, (first[0], l2[1]), first], 1.5)
        prev = first
        for ref in co[1:]:
            nxt = c.xy(ref, 1)
            c.track(out, [prev, nxt], 1.5)
            prev = nxt
        # земля вихідних конденсаторів і анода діода - переходами просто в площину
        for ref in co:
            gx, gy = c.xy(ref, 2)
            c.track("GND", [(gx, gy), (gx, gy + 1.5)], 0.8)
            c.gnd(gx, gy + 1.5)
        ax, ay = c.xy(d, 2)
        for dy in (-0.55, 0.55):
            c.track("GND", [(ax, ay), (ax + 1.75, ay + dy)], 0.6)
            c.gnd(ax + 1.75, ay + dy)


def preroute_input(c):
    """Вхід +24 В: J10 -> D1 -> VIN_PROT -> електроліти, TVS, ферити понижувачів."""
    j, d1a, d1k = c.xy("J10", 1), c.xy("D1", 2), c.xy("D1", 1)
    c.track("/power/+24V_IN", [j, (j[0], d1a[1]), d1a], 1.2)
    d2, fb7 = c.xy("D2", 1), c.xy("FB7", 1)
    c40, c42 = c.xy("C40", 1), c.xy("C42", 1)
    c.track("VIN_PROT", [d1k, (d1k[0] + 1.0, d1k[1]), (d2[0], d1k[1] - 2.2), d2], 1.2)
    c.track("VIN_PROT", [d1k, (d1k[0], 15.3), (fb7[0], 15.3), fb7], 1.0)
    c.track("VIN_PROT", [(d1k[0], 15.3), (c40[0], 15.3), c40], 1.2)
    # другий електроліт: шина ліворуч від корпусів, під ними
    bx = c40[0] - 3.1
    c.track("VIN_PROT", [(c40[0], 15.3), (bx, 15.3), (bx, c42[1]), c42], 1.2)
    # VIN_M: ферит -> вхідні конденсатори -> вивід VIN понижувача 2
    fb7b, c43, c44, vin = c.xy("FB7", 2), c.xy("C43", 1), c.xy("C44", 1), c.xy("U9", 2)
    mid = (c43[1] + c44[1]) / 2
    c.track("/power/VIN_M", [fb7b, (fb7b[0] + 1.0, fb7b[1]), (fb7b[0] + 1.7, mid), (c43[0], mid)], 0.6)
    c.track("/power/VIN_M", [c43, c44], 1.0)
    c.track("/power/VIN_M", [(c43[0], vin[1]), vin], 0.6)
    # VIN_F: ферит -> вхідні конденсатори -> вивід VIN понижувача 1
    fb1b, c1, c2, vin1 = c.xy("FB1", 2), c.xy("C1", 1), c.xy("C2", 1), c.xy("U1", 2)
    c.track("/power/VIN_F", [fb1b, (c1[0], fb1b[1]), c1, c2], 1.0)
    c.track("/power/VIN_F", [(c1[0], vin1[1]), vin1], 0.6)


def preroute_modem(c):
    """Антена LTE, VBAT і транзит MODEM_3V8 на In2.Cu."""
    mx, my = MODEM
    # RF: вивід 60 -> C80 -> R80 -> J14, пряма лінія 0,35 мм над суцільною землею In1
    rf = "/modem/RF_ANT"
    p60, c80a, c80b = c.xy("U14", 60), c.xy("C80", 1), c.xy("C80", 2)
    r80a, r80b, j14 = c.xy("R80", 1), c.xy("R80", 2), c.xy("J14", 1)
    c.track(rf, [p60, c80a], 0.35)
    c.track("Net-(C80-Pad2)", [c80b, r80a], 0.35)
    c.track("Net-(C80-Pad2)", [(c80b[0], c.xy("C81", 1)[1]), c.xy("C81", 1)], 0.35)
    c.track("Net-(J14-In)", [r80b, j14], 0.35)
    c.track("Net-(J14-In)", [(r80b[0], c.xy("C82", 1)[1]), c.xy("C82", 1)], 0.35)
    # земляні переходи обабіч лінії RF і біля земляних контактів U.FL
    for x, y in ((mx - 1.5, 9.2), (mx - 1.5, 7.2), (mx - 1.5, 5.4), (mx + 3.3, 7.4),
                 (mx - 3.0, 3.0), (mx + 3.0, 3.0)):
        c.gnd(x, y)
    for ref in ("C81", "C82"):
        gx, gy = c.xy(ref, 2)
        c.track("GND", [(gx, gy), (mx + 3.3, 7.4)], 0.3)

    # вихід журналу модема (вивід 23): прямо вниз з-під модуля, перехід і по B.Cu до тест-пада
    p23, tp21 = c.xy("U14", 23), c.xy("TP21", 1)
    vx, vy = p23[0] - 0.8, p23[1] + 2.4
    c.track("/modem/MDM_DBG", [p23, (p23[0], p23[1] + 1.6), (vx, vy)], 0.25)
    c.via("/modem/MDM_DBG", vx, vy)
    c.track("/modem/MDM_DBG", [(vx, vy), (vx - 1.0, vy - 1.0), (vx - 1.0, tp21[1] + 1.7), tp21], 0.25,
            pcbnew.B_Cu)

    # VBAT: виводи 55-57 -> шина 10,75 мм над модемом -> нижні контакти конденсаторів -> D15 -> FB8;
    # танталовий C70 - окремою гілкою вище конденсаторів, C71 - праворуч від модема
    vb = "/modem/VBAT"
    bus_y = 10.75
    d15, fb8, c70, c71 = c.xy("D15", 1), c.xy("FB8", 2), c.xy("C70", 1), c.xy("C71", 1)
    for pin in (55, 56, 57):
        px, py = c.xy("U14", pin)
        c.track(vb, [(px, py), (px, bus_y)], 0.5)
    c.track(vb, [(c.xy("U14", 57)[0], bus_y), (d15[0], bus_y), d15], 0.6)
    for ref in ("C75", "C74", "C73", "C72"):
        x, y = c.xy(ref, 1)
        c.track(vb, [(x, y), (x, bus_y)], 0.5)
    c.track(vb, [d15, (d15[0], fb8[1] + 0.9), fb8], 0.8)
    c.track(vb, [fb8, (fb8[0] - 0.4, 6.3), (c70[0], 6.3), c70], 0.8)
    c.track(vb, [d15, (d15[0] + 0.9, bus_y), (c71[0] - 2.3, bus_y), (c71[0] - 1.6, c71[1]), c71], 0.8)
    # земля конденсаторів VBAT: переходи в площину поруч із верхніми контактами
    for ref, dx, dy in (("C75", 0.0, -1.25), ("C74", 0.0, -1.25), ("C73", 0.0, -1.1), ("C72", 0.0, -1.1),
                        ("C70", 1.6, -0.9), ("C71", -2.2, 0.0), ("D15", 0.0, -1.3)):
        gx, gy = c.xy(ref, 2)
        c.track("GND", [(gx, gy), (gx + dx, gy + dy)], 0.4)
        c.gnd(gx + dx, gy + dy)

    # MODEM_3V8: від вихідних конденсаторів понижувача по In2.Cu під лінією RF до ферита FB8
    c54, fb8a = c.xy("C54", 1), c.xy("FB8", 1)
    src = [(c54[0] + 1.3, c54[1] - 1.9), (c54[0] + 1.3, c54[1] - 3.1), (c54[0] + 0.1, c54[1] - 3.1)]
    c.track("MODEM_3V8", [c54, (c54[0], c54[1] - 3.1), (c54[0] + 1.3, c54[1] - 3.1)], 1.2)
    c.track("MODEM_3V8", [c54, (c54[0] + 1.3, c54[1] - 1.9)], 1.0)
    for x, y in src:
        c.via("MODEM_3V8", x, y)
    dst = [(90.5, 5.2), (91.5, 5.2), (92.5, 5.7)]
    for x, y in dst:
        c.via("MODEM_3V8", x, y)
        c.track("MODEM_3V8", [fb8a, (x, y)], 0.5)
    y2 = 1.5
    c.track("MODEM_3V8", [src[1], (src[1][0], y2 + 1.0), (src[1][0] + 1.0, y2), (89.5, y2),
                          (90.5, y2 + 1.0), dst[0]], 1.4, pcbnew.In2_Cu)
    c.track("MODEM_3V8", [src[0], src[1], src[2]], 1.2, pcbnew.In2_Cu)
    c.track("MODEM_3V8", [dst[0], dst[1], dst[2]], 0.8, pcbnew.In2_Cu)


def preroute_bus(c):
    """Ключ шини: VIN_PROT по In2.Cu до термопада U11, вихід через запобіжник на BUS_OUT."""
    sw = "/bus_can/BUS_SW"
    p10, p11, p12, f1 = c.xy("U11", 10), c.xy("U11", 11), c.xy("U11", 12), c.xy("F2", 1)
    c.track(sw, [p10, p12], 0.5)
    c.track(sw, [p11, f1], 1.0)
    # +24V_BUS: запобіжник -> уздовж нижнього краю під виводами J6 -> J6.1
    f2, j1 = c.xy("F2", 2), c.xy("J6", 1)
    tp = c.xy("TP25", 1)
    y = tp[1]
    c.track("+24V_BUS", [f2, (f2[0], y - 1.6), (f2[0] - 1.6, y), tp, (j1[0] + 1.6, y),
                         (j1[0], y - 1.6), j1], 1.0)
    # VIN_PROT: три переходи в термопаді (VS) і конденсатор C87
    ex, ey = c.xy("U11", 15)
    c87 = c.xy("C87", 1)
    c.track("VIN_PROT", [(ex, ey - 2.4), c87], 0.8)
    vias = [(ex, ey - 2.0), (ex, ey), (ex, ey + 2.0)]
    for x, y2 in vias:
        c.via("VIN_PROT", x, y2)
    # транзит: від плюса електроліта C42 униз лівою частиною плати, між аналоговою частиною і CAN
    c42 = c.xy("C42", 1)
    start = (c42[0] - 3.1, c42[1] + 3.2)
    c.track("VIN_PROT", [(c42[0] - 3.1, c42[1]), start], 1.2)
    for dy in (0.0, -1.3):
        c.via("VIN_PROT", start[0], start[1] + dy)
    c.track("VIN_PROT", [start, (start[0], 47.6), (31.0, 51.3), (31.0, 74.0), (33.8, 76.8),
                         (33.8, 78.6), (66.5, 78.6), (73.2, 85.3), (79.0, 85.3), (ex, ey - 2.0 - 2.9 + 2.9)],
            1.2, pcbnew.In2_Cu)
    c.track("VIN_PROT", [vias[0], vias[2]], 1.2, pcbnew.In2_Cu)
    c.track("VIN_PROT", [(start[0], start[1] - 1.3), start], 1.2, pcbnew.In2_Cu)


def rule_area(board, x1, y1, x2, y2, name):
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True)
    z.SetLayer(pcbnew.F_Cu)
    z.SetZoneName(name)
    for setter in ("SetDoNotAllowZoneFills", "SetDoNotAllowCopperPour"):
        if hasattr(z, setter):
            getattr(z, setter)(True)
    z.SetDoNotAllowTracks(True)
    z.SetDoNotAllowVias(True)
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    o = z.Outline()
    o.NewOutline()
    for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)):
        o.Append(mm(OX + x), mm(OY + y))
    board.Add(z)


def gnd_zone(board, net_item, layer, name, pads=True):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(net_item)
    z.SetZoneName(name)
    z.SetAssignedPriority(0)
    z.SetMinThickness(mm(0.2))
    z.SetLocalClearance(mm(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL if pads else pcbnew.ZONE_CONNECTION_NONE)
    z.SetThermalReliefGap(mm(0.25))
    z.SetThermalReliefSpokeWidth(mm(0.35))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    o = z.Outline()
    o.NewOutline()
    for x, y in ((0.55, 0.55), (W - 0.55, 0.55), (W - 0.55, H - 0.55), (0.55, H - 0.55)):
        o.Append(mm(OX + x), mm(OY + y))
    board.Add(z)
    return z


def build():
    table()
    comps, pad_net = a.load_netlist()
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)   # суцільна земля: трасувальник не чіпає
    nets = {}

    def net(name):
        if name not in nets:
            ni = pcbnew.NETINFO_ITEM(board, name)
            board.Add(ni)
            nets[name] = ni
        return nets[name]

    rect = pcbnew.PCB_SHAPE(board)
    rect.SetShape(pcbnew.SHAPE_T_RECT)
    rect.SetStart(P(0, 0))
    rect.SetEnd(P(W, H))
    rect.SetLayer(pcbnew.Edge_Cuts)
    rect.SetWidth(mm(0.1))
    board.Add(rect)

    missing = [r for r in comps if r not in PLACE and r not in CONNECTORS]
    extra = [r for r in list(PLACE) + list(CONNECTORS) if r not in comps]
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
        x, y, rot, side = CONNECTORS[ref] + (F,) if ref in CONNECTORS else PLACE[ref]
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
        for fname, fval in c["extra"].items():      # номери LCSC і типи деталей для монтажу
            fp.SetField(fname, fval)
            fp.GetField(fname).SetVisible(False)
        if "DNP" in c["value"] or ref in DNP_EXTRA:
            fp.SetDNP(True)
        # позначення всіх деталей - на шарі Fab; на шовкографії лише підписи нижче
        refo, val = fp.Reference(), fp.Value()
        val.SetVisible(False)
        if ref.startswith(("TP", "H")):
            refo.SetVisible(False)
        else:
            refo.SetLayer(pcbnew.B_Fab if side == B else pcbnew.F_Fab)
            small = fp.GetPadCount() <= 6
            refo.SetTextSize(pcbnew.VECTOR2I(mm(0.6 if small else 1.0), mm(0.6 if small else 1.0)))
            refo.SetTextThickness(mm(0.1 if small else 0.15))
            refo.SetPosition(fp.GetPosition())
            refo.SetTextAngleDegrees(0)

    def silk(text, x, y, size=0.8, just=None, layer=pcbnew.F_SilkS, angle=0):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(text)
        t.SetPosition(P(x, y))
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
        t.SetTextThickness(mm(max(0.12, size * 0.15)))
        t.SetTextAngleDegrees(angle)
        if layer == pcbnew.B_SilkS:
            t.SetMirrored(True)
        if just == "left":
            t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
        elif just == "right":
            t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_RIGHT)
        board.Add(t)

    for ref, (text, dy) in TP_LABEL.items():
        x, y, _, _ = PLACE[ref]
        silk(text, x, y + dy, 0.8)
    for i, t in enumerate(("24V", "GND", "H", "L", "SH")):
        silk(t, 43.0 + 3.5 * i, 88.4, 0.8)
    silk("BUS OUT", 41.4, 88.4, 0.8, "right")
    silk("TERM", 35.2, 84.15, 0.8)
    # підписи виводів PWR_IN і датчиків детонації - на нижньому боці: згори поруч стоять деталі
    bs = pcbnew.B_SilkS
    for i, t in enumerate(("24V", "GND", "KL15")):
        silk(t, 33.55 - 3.5 * i, 11.6, 0.8, layer=bs)
    silk("PWR IN", 30.05, 4.4, 0.9, layer=bs)
    for t, py in (("SIG", 45.5), ("RET", 49.0), ("SH", 52.5)):
        silk(t, 10.6, py, 0.8, "right", layer=bs)
    silk("KNOCK L", 14.0, 55.6, 0.9, layer=bs)
    for t, py in (("SH", 45.5), ("R", 49.0), ("S", 52.5)):     # згори: екран, RET, SIG
        silk(t, 89.0, py, 0.8, "right")
    silk("KNOCK R", 89.5, 57.6, 0.9, layer=bs)
    silk("TC L  + / -", 14.5, 77.6, 0.9, layer=bs)
    silk("TC R  - / +", 85.5, 77.6, 0.9, layer=bs)
    silk("+", 10.7, 71.0, 0.8, "left")
    silk("-", 10.7, 74.5, 0.8, "left")
    silk("-", 89.3, 71.0, 0.8, "right")
    silk("+", 89.3, 74.5, 0.8, "right")
    silk("RST", 15.5, 50.3, 0.8)
    silk("BOOT", 21.3, 58.5, 0.8)
    silk("LTE", 76.2, 1.7, 0.8)
    silk("TechBIT COMM v2 rev B", 50.0, 46.2, 1.0)
    silk("SIM", 81.0, 37.6, 1.0, layer=bs)
    silk("microSD", 19.3, 82.85, 0.9)

    gnd_zone(board, net("GND"), pcbnew.In1_Cu, "GND_In1")
    for i, (x1, y1, x2, y2) in enumerate(MODEM_KEEPOUT):
        rule_area(board, MODEM[0] + x1 - 0.2, MODEM[1] + y1 - 0.2,
                  MODEM[0] + x2 + 0.2, MODEM[1] + y2 + 0.2, f"A7670_forbidden_{i + 1}")
    for x, y in FIXED_GND_VIAS:
        add_via(board, net("GND"), x, y, dia_mm=0.55, drill_mm=0.30)

    c = Ctx(board, net)
    if not os.environ.get("NO_PREROUTE"):
        preroute_bucks(c)
        preroute_input(c)
        preroute_modem(c)
        preroute_bus(c)
    return board


# ------------------------------------------------------------------ перевірки
def courtyards(board):
    out = []
    for fp in board.GetFootprints():
        back = fp.GetLayer() == pcbnew.B_Cu
        bb = fp.GetCourtyard(pcbnew.B_CrtYd if back else pcbnew.F_CrtYd).BBox()
        if bb.GetWidth() == 0:
            continue
        out.append((fp.GetReference(), "B" if back else "F",
                    to_mm(bb.GetLeft()) - OX, to_mm(bb.GetTop()) - OY,
                    to_mm(bb.GetRight()) - OX, to_mm(bb.GetBottom()) - OY))
    return out


def verify_layout(board, routed=False):
    errors = []
    boxes = courtyards(board)
    back_ok = {"C58", "J13", "TP17", "TP18", "TP19", "TP20", "TP21", "TP22"}
    for ref, side, *_ in boxes:
        if side == "B" and ref not in back_ok:
            errors.append(f"{ref} is on the bottom side")
    tht = [b for b in boxes if b[0].startswith(("J1", "J2", "J3", "J4", "J6", "J10", "H"))
           and b[0] not in ("J11", "J12", "J13", "J14")]
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            r1, s1, x1a, y1a, x1b, y1b = boxes[i]
            r2, s2, x2a, y2a, x2b, y2b = boxes[j]
            same = s1 == s2 or boxes[i] in tht or boxes[j] in tht
            if same and x1a < x2b - 0.01 and x2a < x1b - 0.01 and y1a < y2b - 0.01 and y2a < y1b - 0.01:
                errors.append(f"Courtyard overlap: {r1} <-> {r2}")
    for ref, side, xa, ya, xb, yb in boxes:
        if ref in CONNECTORS or ref == "J11":
            continue
        if xa < 0.3 or ya < 0.3 or xb > W - 0.3 or yb > H - 0.3:
            errors.append(f"{ref} is too close to the board edge")
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            if "/power/SW_" in t.GetNetname() or "/power/FB_" in t.GetNetname() or \
                    t.GetNetname() == "/modem/RF_ANT":
                errors.append(f"Forbidden via on {t.GetNetname()}")
        elif board.GetLayerName(t.GetLayer()) == "In1.Cu":
            errors.append(f"Track on In1.Cu: {t.GetNetname()}")
    rf = sum(to_mm(t.GetLength()) for t in board.GetTracks() if not isinstance(t, pcbnew.PCB_VIA)
             and t.GetNetname() in ("/modem/RF_ANT", "Net-(C80-Pad2)", "Net-(J14-In)"))
    if not os.environ.get("NO_PREROUTE") and not 3.0 < rf < 20.0:
        errors.append(f"LTE antenna trace length {rf:.1f} mm is outside 3..20 mm")
    if errors:
        raise SystemExit("Layout verification FAILED:\n  - " + "\n  - ".join(errors))
    print(f"Layout verification OK: {len(boxes)} footprints, antenna trace {rf:.1f} mm")


# ------------------------------------------------------- зшивальні переходи
def _seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - x1 - t * dx, py - y1 - t * dy)


def stitch(board, step=5.0, r=0.275):
    """Додає зшивальні переходи GND на сітці там, де вони нічого не зачіпають на жодному шарі."""
    pads = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            bb = p.GetBoundingBox()
            pads.append((to_mm(bb.GetLeft()) - OX, to_mm(bb.GetTop()) - OY,
                         to_mm(bb.GetRight()) - OX, to_mm(bb.GetBottom()) - OY))
    segs, vias = [], []
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            vias.append((to_mm(t.GetPosition().x) - OX, to_mm(t.GetPosition().y) - OY))
        else:
            segs.append((to_mm(t.GetStart().x) - OX, to_mm(t.GetStart().y) - OY,
                         to_mm(t.GetEnd().x) - OX, to_mm(t.GetEnd().y) - OY, to_mm(t.GetWidth()) / 2))
    keep = [(MODEM[0] + x1 - 0.6, MODEM[1] + y1 - 0.6, MODEM[0] + x2 + 0.6, MODEM[1] + y2 + 0.6)
            for x1, y1, x2, y2 in MODEM_KEEPOUT]
    for fp in board.GetFootprints():            # заборонені зони самих посадкових місць (лоток SIM)
        for z in fp.Zones():
            bb = z.GetBoundingBox()
            keep.append((to_mm(bb.GetLeft()) - OX, to_mm(bb.GetTop()) - OY,
                         to_mm(bb.GetRight()) - OX, to_mm(bb.GetBottom()) - OY))
    gnd = board.FindNet("GND")
    added = 0
    y = 2.5
    while y < H - 2.0:
        x = 2.5
        while x < W - 2.0:
            ok = all(not (xa - r - 0.45 < x < xb + r + 0.45 and ya - r - 0.45 < y < yb + r + 0.45)
                     for xa, ya, xb, yb in pads + keep)
            ok = ok and all(_seg_dist(x, y, x1, y1, x2, y2) > hw + r + 0.3 for x1, y1, x2, y2, hw in segs)
            ok = ok and all(math.hypot(x - vx, y - vy) > 1.2 for vx, vy in vias)
            if ok:
                add_via(board, gnd, x, y, dia_mm=0.55, drill_mm=0.30)
                vias.append((x, y))
                added += 1
            x += step
        y += step
    print(f"stitching vias added: {added}")


def write_project(clearance=0.2):
    """Класи кіл і правила - як в осьового вузла; зазор класів задаємо окремо."""
    a.write_project()
    pro_path = os.path.join(PRJ, NAME + ".kicad_pro")
    pro = json.load(open(pro_path, encoding="utf-8"))
    for cl in pro["net_settings"]["classes"]:
        cl["clearance"] = clearance
    json.dump(pro, open(pro_path, "w", encoding="utf-8"), indent=2)


def main():
    stage = sys.argv[1] if len(sys.argv) > 1 else "place"
    path = os.path.join(PRJ, NAME + ".kicad_pcb")
    clr = float(os.environ.get("CLEARANCE", "0.2"))
    if stage == "place":
        write_project(clr)
        board = build()
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        pcbnew.SaveBoard(path, board)
        write_project(clr)
        verify_layout(board)
        print("saved", path)
        return
    # трасування: розміщення окремим процесом, щоб плата завантажилась із класами кіл із проєкту
    # трасувальнику даємо зазор 0,22 мм, перевіряємо потім на 0,20 мм: запас на округлення овальних площадок
    subprocess.run([sys.executable, os.path.abspath(__file__), "place"], check=True,
                   env=dict(os.environ, CLEARANCE="0.22"))
    board = pcbnew.LoadBoard(path)
    for n in ("+24V_BUS", "5V_MOD", "VIN_PROT"):
        print("netclass", n, board.FindNet(n).GetNetClassName())
    dsn = os.path.join(PRJ, NAME + ".dsn")
    ses = os.path.join(PRJ, NAME + ".ses")
    if os.path.exists(ses):
        os.remove(ses)
    if not pcbnew.ExportSpecctraDSN(board, dsn):
        raise SystemExit("DSN export failed")
    passes = os.environ.get("FR_PASSES", "40")
    r = subprocess.run([a.JAVA, "-jar", a.FREEROUTING, "-de", dsn, "-do", ses, "-mp", passes,
                        "--gui.enabled=false"], capture_output=True, text=True)
    open(os.path.join(PRJ, "freerouting.log"), "w").write(r.stdout + r.stderr)
    if not os.path.exists(ses):
        raise SystemExit("Freerouting produced no session file; see freerouting.log")
    if not pcbnew.ImportSpecctraSES(board, ses):
        raise SystemExit("SES import failed")
    if not os.environ.get("KEEP_DSN"):
        os.remove(dsn)
        os.remove(ses)
    a.widen_narrow_tracks(board, 0.20)
    stitch(board)
    for layer, name in ((pcbnew.F_Cu, "GND_F"), (pcbnew.In2_Cu, "GND_In2"), (pcbnew.B_Cu, "GND_B")):
        # на In2 виводні площадки з полігоном не з'єднуємо: вони вже сидять на землі In1, F і B
        gnd_zone(board, board.FindNet("GND"), layer, name, pads=layer != pcbnew.In2_Cu)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(path, board)
    write_project(0.2)
    verify_layout(board, routed=True)
    print("routed and saved", path)


if __name__ == "__main__":
    main()
