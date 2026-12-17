#!/usr/bin/env python3
"""Плата основного модуля TechBIT v2 (4 колеса), ревізія A.

Основа - готова плата зв'язкового вузла ревізії B (kicad/comm_node_v2, лише читаємо).
Скрипт робить з неї плату за схемою kicad/main_module_v2:

  1. знімає модем, SIM, шину CAN, понижувач 3,8 В, MCP9600 і все, що вело до них;
  2. лишає на місці живлення, контролер, USB і вузол вібрації разом із доріжками - це тепер вісь 2;
  3. копіює вузол вібрації (розміщення й доріжки) двома частинами вниз і праворуч - це вісь 1;
  4. ставить по два однакові клемники коліс ліворуч і праворуч, між ними - по одному ADS1118;
     слот microSD з обв'язкою і ключем живлення ставить далі від краю, ближче до середини плати;
     USB-C - вертикальний, отвором угору: до нього і до карти дістаються лише зі знятою кришкою корпусу;
  5. доводить решту кіл власним трасувальником, який уміє знімати доріжки, що заважають;
  6. пише підписи, зшивальні переходи, полігони.

Запускати інтерпретатором Python із KiCad (потрібні pcbnew і numpy), з кореня репозиторію:

  python scripts/gen_main_module_v2_pcb.py update     # готову плату підігнати під змінену схему
  python scripts/gen_main_module_v2_pcb.py update J12 R69   # те саме і переставити названі деталі за таблицею PLACE
  python scripts/gen_main_module_v2_pcb.py            # уся плата заново: розводка вийде іншою
  python scripts/gen_main_module_v2_pcb.py place      # лише розміщення + картинка
  python scripts/gen_main_module_v2_pcb.py fiducials  # лише реперні знаки FID1-FID3 на готову плату

Режим update лишає на місці всю мідь, крім доріжок до деталей, у яких змінилося посадкове місце
чи коло.
Для малих правок потрібен саме він; повний запуск стирає все, що зроблено на платі після генерації.

Шляхи до KiCad поза macOS задають змінні KICAD_CLI і KICAD_FOOTPRINT_DIR.
"""
import heapq
import math
import os
import shutil
import sys
import time
from collections import Counter

import numpy as np
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_comm_node_v2_pcb as cg              # noqa: E402
import comm_node_v2_revb_patch as rb           # noqa: E402

a = cg.a
REPO = os.path.normpath(os.path.join(HERE, ".."))
SRC = os.path.join(REPO, "kicad", "comm_node_v2", "comm_node_v2.kicad_pcb")
NAME = "main_module_v2"
PRJ = os.path.join(REPO, "kicad", NAME)
PCB = os.path.join(PRJ, NAME + ".kicad_pcb")
DBG = os.path.join(PRJ, "output", "debug")
for m in (a, cg):                               # спільні функції мають працювати з нашим проєктом
    m.PRJ, m.NAME = PRJ, NAME
a.NETCLASSES = {
    "Power": dict(track=0.5, nets=["3V3", "/sd/SD_VDD", "5V_MOD", "AVDD", "VBUS", "/power/V_SYS", "/power/VIN_F",
                                   "/power/+24V_RAW", "/power/+24V_IN", "/power/SW_5V", "Net-(D12-A)"]),
    "Bus24": dict(track=0.8, nets=["VIN_PROT"]),
}
cg.MODEM_KEEPOUT = []                           # заборонених зон модема тут немає

OX, OY = a.OX, a.OY
W = H = 100.0
mm, to_mm = pcbnew.FromMM, pcbnew.ToMM
GRID, NX, NY = rb.GRID, rb.NX, rb.NY
CLR = rb.CLR
RL = rb.RL
P, bxy = rb.P, rb.bxy

# ================================================================== розміщення
# Вузол вібрації ревізії B стоїть посередині, проти верхніх клемників, тому стає віссю 2 (номери +100).
# Його копія - вісь 1: підсилювач знизу, проти нижніх клемників, АЦП з фільтрами - праворуч.
AMP_SHIFT, ADC_SHIFT = (0.0, 29.5), (23.0, 7.0)
AMP_PARTS = [f"{p}{n}" for p, ns in (("R", (11, 12, 13, 14, 17, 18, 19, 20)), ("C", (17, 18, 19, 20, 24, 25)),
                                     ("D", (8, 9)), ("U", (4,)), ("TP", (6, 7))) for n in ns]
ADC_PARTS = [f"{p}{n}" for p, ns in (("R", (15, 21, 25)), ("C", (21, 22, 26, 27, 28, 29, 30, 31, 32, 33)),
                                     ("U", (5,))) for n in ns]
CLK_PARTS = ["R22", "R23", "R24"]               # теж стають віссю 2
REFRESH = ("U5", "U105")                        # посадкове місце беремо з нинішньої бібліотеки KiCad


def plus100(ref):
    head = ref.rstrip("0123456789")
    return f"{head}{int(ref[len(head):]) + 100}"


# --- лівий край: два клемники по 5 контактів, між виводами термопар - U106
LEFT = {
    "J2": (8.0, 41.95, 270), "J1": (8.0, 71.0, 270),
    "U106": (16.6, 68.7, 270), "C34": (20.8, 70.9, 0), "R142": (20.9, 66.9, 0), "R144": (20.9, 68.8, 180),
    # колесо 2L: від клемника вниз до верхнього ряду виводів U106
    "FB103": (12.6, 52.45, 0), "R132": (12.6, 50.65, 0), "R133": (15.9, 52.45, 0),
    "FB104": (12.6, 55.95, 0), "R134": (15.9, 55.95, 0),
    "R127": (14.2, 62.0, 270), "R126": (17.6, 62.0, 270),
    "C143": (12.5, 64.3, 180), "C138": (15.9, 64.3, 180), "C142": (19.3, 64.3, 0),
    # колесо 1L: від клемника вгору до нижнього ряду
    "FB3": (12.6, 81.5, 0), "R32": (12.6, 79.7, 0), "R33": (15.9, 81.5, 0),
    "FB4": (12.6, 85.0, 0), "R34": (15.9, 85.0, 0),
    "R26": (14.2, 75.4, 90), "R27": (17.6, 75.4, 90),
    "C140": (12.5, 73.1, 180), "C38": (15.9, 73.1, 0), "C141": (19.3, 73.1, 0),
    "D6": (11.5, 76.2, 270),
    # захист входів АЦП: праворуч від конденсаторів фільтра
    "D111": (22.9, 63.5, 0), "D112": (27.0, 63.5, 0), "D113": (27.0, 73.6, 0), "D114": (22.9, 73.6, 0),
}
# --- правий край - той самий малюнок, повернутий на 180 градусів
TWIN = {"J2": "J3", "J1": "J4", "U106": "U108", "C34": "C35", "R142": "R143", "R144": "R145",
        "FB103": "FB5", "FB104": "FB6", "R132": "R35", "R133": "R36", "R134": "R37", "R126": "R28",
        "R127": "R29", "C138": "C39", "C142": "C144", "C143": "C145",
        "FB3": "FB105", "FB4": "FB106", "R32": "R135", "R33": "R136", "R34": "R137", "R26": "R128",
        "R27": "R129", "C38": "C139", "C140": "C146", "C141": "C147", "D6": "D107",
        "D111": "D115", "D112": "D116", "D113": "D117", "D114": "D118"}
TWIN_Y = 126.84
PLACE = dict(LEFT)
PLACE.update({TWIN[r]: (100.0 - x, TWIN_Y - y, (rot + 180) % 360) for r, (x, y, rot) in LEFT.items()})
PLACE.update({
    "D106": (12.6, 48.3, 0), "D7": (86.0, 84.89, 180),
    # --- біля контролера: місце під ним зайняв клемник J2
    "C63": (12.1, 36.3, 0), "C62": (12.3, 38.2, 0), "C64": (15.25, 36.3, 0), "R61": (18.4, 36.3, 0),
    "R146": (21.5, 36.3, 180), "R147": (21.5, 37.95, 180),
    "R140": (23.05, 25.1, 0), "R141": (23.05, 26.9, 0),
    # --- кнопки - до нижнього краю
    "SW1": (15.5, 96.4, 0), "SW2": (24.8, 96.4, 0),
    "R62": (28.6, 90.6, 0),
    # --- вхід живлення: на один крок клемника (3,5 мм) правіше, щоб не заважав штекеру USB-C
    "J10": (37.05, 8.0, 180), "F1": (44.8, 12.4, 0), "D1": (38.7, 12.4, 180), "D2": (48.1, 5.6, 90),
    # --- вхід запалення: уся високоомна частина біля J10
    "R59": (28.0, 12.4, 180), "D110": (22.9, 13.0, 180), "R68": (19.5, 12.6, 90), "Q4": (20.7, 7.6, 90),
    "R67": (20.6, 4.2, 0), "C86": (20.6, 2.4, 180), "R84": (23.6, 17.6, 90),
    # --- запасний іоністор з діодом і резистором, верхній бік, ближче до V_SYS
    "C58": (68.0, 41.0, 0), "D12": (60.0, 42.0, 90), "R53": (64.6, 48.8, 0),
    # --- USB-C: вертикальний, отвором угору
    "J11": (13.45, 4.35, 0),
    # --- карта: слот далі від краю, ближче до середини; ліворуч підтяжки, конденсатори і ключ живлення
    "J12": (63.1, 19.9, 90),
    "R71": (54.0, 14.65, 0), "R70": (54.0, 16.3, 0), "R69": (54.0, 20.9, 0), "R73": (54.0, 22.55, 0),
    "R72": (54.0, 24.2, 0),
    "C69": (53.9, 18.9, 0), "C68": (50.0, 18.9, 0),
    "Q101": (46.6, 24.1, 0), "R149": (46.4, 21.1, 0), "R148": (46.4, 17.8, 0), "C149": (46.4, 16.1, 180),
    "R150": (50.2, 16.1, 0),
    # --- вісь 1: резистори тактів біля АЦП, VREF біля підсилювача
    "R22": (79.0, 75.85, 0), "R24": (79.0, 77.45, 0), "R23": (79.0, 79.05, 0),
    "C148": (46.0, 89.9, 0),
    # --- нові тест-пади в ряду
    "TP110": (51.9, 77.2, 0), "TP111": (25.4, 70.2, 0), "TP112": (25.4, 67.0, 0),
    # --- вісь 2: резистори тактів біля АЦП, так само як на осі 1
    "R122": (56.0, 68.85, 0), "R124": (56.0, 70.45, 0), "R123": (56.0, 72.05, 0),
})

# Вихід доріжок з-під вертикального USB-C: між ніжкою кожуха і штирем корпуса вміщаються рівно дві, тому перші
# міліметри задано тут (x, y від центра J11). Однойменні контакти VBUS і GND двох рядів з'єднано напряму.
J11_FANOUT = {
    "A5": ((-1.2, -0.76), (-1.2, -1.2), (-1.45, -1.45), (-1.45, -2.95)),
    "A6": ((-0.41, -0.76), (-0.41, -1.4), (-0.66, -1.65), (-0.95, -1.65), (-0.95, -2.95)),
    "A7": ((0.38, -0.76), (0.38, -1.4), (0.63, -1.65), (0.95, -1.65), (0.95, -2.95)),
    "A9": ((1.96, 0.76), (1.96, -0.76), (1.96, -1.1), (1.7, -1.35), (1.45, -1.65), (1.45, -2.95)),
    "B5": ((1.17, 0.76), (1.17, 1.2), (1.45, 1.48), (1.45, 2.95)),
    "B6": ((0.38, 0.76), (0.38, 1.4), (0.63, 1.65), (0.95, 1.65), (0.95, 2.95)),
    "B7": ((-0.41, 0.76), (-0.41, 1.4), (-0.66, 1.65), (-0.95, 1.65), (-0.95, 2.95)),
    "B9": ((-1.99, -0.76), (-1.99, 0.76), (-1.99, 1.1), (-1.73, 1.37), (-1.45, 1.65), (-1.45, 2.95)),
    "A1": ((-2.4, -2.15), (-2.78, -0.76), (-2.78, 0.76), (-2.4, 2.15)),
    "A12": ((2.4, -2.15), (2.6, -0.76), (2.6, 0.76), (2.4, 2.15)),        # 2,6: далі від прорізу корпуса
}
D2_GND = [(45.4, 1.3), (45.4, 2.6), (50.8, 1.3), (50.8, 2.6), (48.1, 4.4), (47.1, 4.4), (49.1, 4.4)]
# стабілізатор U2: переходи біля фланця і полігони 3V3 (згори - біля фланця, знизу - більший)
U2_HEAT = [(22.2, 44.8), (23.2, 45.1), (24.2, 45.0), (22.2, 45.9), (23.1, 46.0), (22.4, 39.4), (23.4, 39.4), (24.4, 39.4)]
U2_POUR = ((pcbnew.F_Cu, (21.6, 38.9, 25.4, 48.0)), (pcbnew.B_Cu, (17.0, 37.0, 32.0, 50.0)))

FINE, FINE_CLR = ("U106", "U108"), 0.15         # крок виводів 0,5 мм: між площадками рівно 0,15 мм

# ---------------------------------------------------------------- кола
HARD_OLD = {"GND", "3V3", "5V_MOD", "AVDD", "VREF", "VBUS", "VIN_PROT", "VIN_SENSE",
            "/power/V_SYS", "/power/VIN_F", "/power/+24V_RAW", "/power/+24V_IN", "/power/SW_5V", "/power/COMP_5V",
            "/power/FB_5V", "/power/KL15", "/power/PF_DIV", "Net-(C47-Pad1)", "Net-(U1-BOOT)",
            "Net-(U1-RT{slash}CLK)", "/mcu/USB_DN", "/mcu/USB_DP"}
REROUTE = ("/sd/", "KL15", "/power/KL15", "SD_PWR", "/temp/", "KNOCK_", "TC1", "TC2", "SD_C", "SD_D", "Net-(FB", "Net-(D12-A)", "I2S_DIN",
           "I2S2_", "I2S_", "SPI_", "/mcu/BOOT", "PFAIL", "Net-(U105-SCKI)", "Net-(U105-BCK)", "Net-(U105-LRCK)",
           "/mcu/USB_CON_", "/mcu/CC")
OLD_USB = (8.0, 0.0, 19.0, 9.5)                 # тут у ревізії B стояв горизонтальний USB-C: його доріжки VBUS і GND знімаємо
WIDTH = {"/power/V_SYS": 0.5, "/power/+24V_RAW": 1.2, "/power/+24V_IN": 1.2, "/sd/SD_VDD": 0.4, "3V3": 0.4, "AVDD": 0.4, "5V_MOD": 0.6, "Net-(D12-A)": 0.5}
MODELS_3D = {
    "U1": "${KICAD10_3DMODEL_DIR}/Package_SO.3dshapes/HTSOP-8-1EP_3.9x4.9mm_P1.27mm_EP2.4x3.2mm.step",
    "U7": "${KIPRJMOD}/3dmodels/ESP32-S3-WROOM-1U.step",
    "J11": "${KIPRJMOD}/3dmodels/USB_C_Receptacle_G-Switch_GT-USB-7051A.step",
    "J12": "${KIPRJMOD}/3dmodels/microSD_HC_Molex_47219-2001.step",
    "SW1": "${KIPRJMOD}/3dmodels/SW_Push_1P1T_XKB_TS-1187A.step",
    "SW2": "${KIPRJMOD}/3dmodels/SW_Push_1P1T_XKB_TS-1187A.step",
}
SHARED = ("GND", "3V3", "VBUS")                 # кола на всю плату: режим update з назвами деталей їх цілком не знімає
SENS = ("/INN_", "KNOCK_", "Net-(C19-", "Net-(C24-", "Net-(C119-", "Net-(C124-", "/INP_")
ANALOG = SENS + ("/afe1/", "/afe2/", "/temp/TC", "TC1", "TC2", "Net-(FB", "Net-(C21-", "Net-(C26-", "Net-(C121-",
                 "Net-(C126-", "VREF", "AVDD")
QUIET = SENS + ("/afe1/", "/afe2/", "/temp/TC", "TC1", "TC2", "VREF")
AFE_BOX = [(32.0, 50.0, 68.5, 66.0), (32.0, 79.6, 68.5, 92.0), (64.0, 66.0, 82.0, 72.5)]
TC_BOX = [(10.4, 49.5, 19.5, 87.0), (80.5, 39.8, 89.6, 77.3)]


def fanout(pad_net):
    """Закріплені доріжки від контактів J11 (таблиця J11_FANOUT)."""
    x, y, _rot = PLACE["J11"]
    return [Item("s", pad_net["J11", num], (0,), (x + p[0], y + p[1], x + q[0], y + q[1]), 0.125)
            for num, pts in J11_FANOUT.items() for p, q in zip(pts, pts[1:])]


def starts(net, prefixes):
    return any(p in net if p.startswith("/") and p.endswith("_") else net.startswith(p) for p in prefixes)


# ================================================================== модель міді
class Item:
    __slots__ = ("k", "net", "ls", "g", "r", "unit", "drill", "clr", "src")

    def __init__(self, k, net, ls, g, r, unit=None, drill=0.3):
        self.k, self.net, self.ls, self.g, self.r, self.unit, self.drill = k, net, ls, g, r, unit, drill
        self.clr = CLR                          # зазор до чужої міді; для площадок ADS1118 менший
        self.src = None                         # доріжка чи перехід на платі, з якого прочитано елемент


def seg_seg(p, q):
    """Відстань між осями двох відрізків (x1, y1, x2, y2)."""
    def cross(ax, ay, bx, by):
        return ax * by - ay * bx
    x1, y1, x2, y2 = p
    x3, y3, x4, y4 = q
    d1 = cross(x4 - x3, y4 - y3, x1 - x3, y1 - y3)
    d2 = cross(x4 - x3, y4 - y3, x2 - x3, y2 - y3)
    d3 = cross(x2 - x1, y2 - y1, x3 - x1, y3 - y1)
    d4 = cross(x2 - x1, y2 - y1, x4 - x1, y4 - y1)
    if d1 * d2 < 0 and d3 * d4 < 0:
        return 0.0
    f = rb._pt_seg
    return min(f(x1, y1, *q), f(x2, y2, *q), f(x3, y3, *p), f(x4, y4, *p))


def seg_rect(s, r):
    x1, y1, x2, y2 = s
    a1, b1, a2, b2 = r
    if a1 <= x1 <= a2 and b1 <= y1 <= b2 or a1 <= x2 <= a2 and b1 <= y2 <= b2:
        return 0.0
    return min(seg_seg(s, e) for e in ((a1, b1, a2, b1), (a2, b1, a2, b2), (a2, b2, a1, b2), (a1, b2, a1, b1)))


def line_of(it):
    return it.g if it.k == "s" else it.g + it.g


def gap(p, q):
    """Зазор між міддю двох об'єктів моделі на спільному шарі (велике число, якщо шарів спільних немає)."""
    if not set(p.ls) & set(q.ls):
        return 99.0
    if p.k == "p" and q.k == "p":
        dx = max(p.g[0] - q.g[2], q.g[0] - p.g[2], 0.0)
        dy = max(p.g[1] - q.g[3], q.g[1] - p.g[3], 0.0)
        return math.hypot(dx, dy)
    if p.k == "p":
        p, q = q, p
    if q.k == "p":
        return seg_rect(line_of(p), q.g) - p.r
    return seg_seg(line_of(p), line_of(q)) - p.r - q.r


ALL = (0, 1, 2)


class Model:
    def __init__(self):
        self.items = []
        self.keep = []
        self.read = []                          # доріжки плати, прочитані в load_tracks
        self.n = 0
        self.rips = {}

    # ---- читання плати
    def load_pads(self, board):
        cu = rb.Copper.__new__(rb.Copper)
        cu.board, cu.segs, cu.circ, cu.rect, cu.keep = board, [], [], [], []
        for fp in board.GetFootprints():
            for pad in fp.Pads():
                cu.add_pad(pad)
            for z in fp.Zones():
                cu.add_keepout(z)
        for z in board.Zones():
            cu.add_keepout(z)
        self.items = [i for i in self.items if i.k in "sv" and i.unit != "npth"]
        for layers, n, x1, y1, x2, y2, smd in cu.rect:
            self.items.append(Item("p", n, layers, (x1, y1, x2, y2), 0.0, "smd" if smd else "tht"))
        fine = [bxy(p.GetPosition()) for fp in board.GetFootprints() if fp.GetReference() in FINE for p in fp.Pads()]
        for i in self.items:
            if i.k == "p" and any(i.g[0] < x < i.g[2] and i.g[1] < y < i.g[3] for x, y in fine):
                i.clr = FINE_CLR
        for n, x, y, r in cu.circ:
            self.items.append(Item("v", n, ALL, (x, y), r, "npth"))
        self.keep = cu.keep

    def load_tracks(self, board):
        for t in board.GetTracks():
            n = t.GetNetname()
            if isinstance(t, pcbnew.PCB_VIA):
                self.items.append(Item("v", n, ALL, bxy(t.GetPosition()), to_mm(t.GetWidth(pcbnew.F_Cu)) / 2,
                                       None, to_mm(t.GetDrillValue())))
            elif to_mm(t.GetLength()) > 0.03 or "USB" in n:     # мікрообрізки заважають шукати глухі кінці
                self.items.append(Item("s", n, (RL.index(t.GetLayer()),), bxy(t.GetStart()) + bxy(t.GetEnd()),
                                       to_mm(t.GetWidth()) / 2))
            else:
                continue
            self.items[-1].src = t
            self.read.append(t)

    def store(self, board, net, changed=False):
        """Пише доріжки на плату: усі заново або (changed) лише зняті й додані."""
        alive = {id(i.src) for i in self.items if i.src is not None} if changed else set()
        for t in self.read if changed else list(board.GetTracks()):
            if id(t) not in alive:
                rb.take(board, t)
        for i in self.items:
            if changed and i.src is not None:
                continue
            if i.k == "s" and math.hypot(i.g[0] - i.g[2], i.g[1] - i.g[3]) > 1e-4:
                t = pcbnew.PCB_TRACK(board)
                t.SetStart(P(*i.g[:2]))
                t.SetEnd(P(*i.g[2:]))
                t.SetLayer(RL[i.ls[0]])
                t.SetWidth(mm(i.r * 2))
            elif i.k == "v" and i.unit != "npth":
                t = pcbnew.PCB_VIA(board)
                t.SetPosition(P(*i.g))
                t.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
                t.SetDrill(mm(i.drill))
                t.SetWidth(pcbnew.F_Cu, mm(i.r * 2))
            else:
                continue
            t.SetNet(net(i.net))
            board.Add(t)

    # ---- зв'язність
    def of(self, name):
        return [i for i in self.items if i.net == name]

    @staticmethod
    def _cu(items):
        cu = rb._Sub()
        for i in items:
            if i.k == "s":
                cu.segs.append((i.ls[0], i.net) + tuple(i.g) + (i.r,))
            elif i.k == "v":
                cu.circ.append((i.net,) + tuple(i.g) + (i.r,))
            else:
                cu.rect.append((i.ls, i.net) + tuple(i.g) + (i.unit == "smd",))
        return cu

    def clusters(self, name):
        return rb.clusters(self._cu(self.of(name)), name)

    def drop_islands(self, name):
        """Прибирає доріжки й переходи кола, які не доходять до жодної площадки."""
        gone = set()
        for sub in self.clusters(name):
            if not sub.rect:
                gone |= {tuple(s[2:6]) + (s[0],) for s in sub.segs} | {tuple(c[1:3]) for c in sub.circ}
        keep = [i for i in self.items if i.net != name or i.k == "p" or
                (tuple(i.g) + (i.ls[0],) if i.k == "s" else tuple(i.g)) not in gone]
        n, self.items = len(self.items) - len(keep), keep
        return n

    def merge_stubs(self):
        """Відрізок до 0,12 мм, коротший за власну ширину, DRC вважає висячим: стягуємо його в сусідній."""
        for i in [i for i in self.items if i.k == "s" and 1e-4 < math.hypot(i.g[0] - i.g[2], i.g[1] - i.g[3]) < 0.12]:
            for a_, b_ in ((i.g[:2], i.g[2:]), (i.g[2:], i.g[:2])):
                at = [o for o in self.items if o is not i and o.net == i.net and
                      (o.k == "p" and set(o.ls) & set(i.ls) and o.g[0] <= a_[0] <= o.g[2] and
                       o.g[1] <= a_[1] <= o.g[3] or
                       o.k != "p" and set(o.ls) & set(i.ls) and
                       min(math.dist(a_, line_of(o)[:2]), math.dist(a_, line_of(o)[2:])) < 1e-3)]
                if len(at) == 1 and at[0].k == "s":
                    o = at[0]
                    o.g = tuple(b_) + tuple(o.g[2:]) if math.dist(a_, o.g[:2]) < 1e-3 else tuple(o.g[:2]) + tuple(b_)
                    self.items = [x for x in self.items if x is not i]
                    break

    @staticmethod
    def via_layers(v, its):
        """Шари, на яких до переходу підходять доріжки чи площадки його кола."""
        ls = set()
        for o in its:
            if o is v:
                continue
            if o.k == "p" and o.g[0] <= v.g[0] <= o.g[2] and o.g[1] <= v.g[1] <= o.g[3]:
                ls.update(o.ls)
            elif o.k == "s" and rb._pt_seg(*v.g, *o.g) <= max(o.r, v.r) + 1e-3:
                ls.update(o.ls)
        return ls

    def trim(self, name):
        """Прибирає глухі кінці кола. Переходи землі лишаємо: їх тримають площини."""
        removed = 0
        while True:
            its = self.of(name)
            dead = []
            for i in its:
                if i.k == "s":
                    l = i.ls[0]
                    for x, y in (i.g[:2], i.g[2:]):
                        ok = False
                        for o in its:
                            if o is i or l not in o.ls:
                                continue
                            if o.k == "p":
                                ok = o.g[0] - 1e-3 <= x <= o.g[2] + 1e-3 and o.g[1] - 1e-3 <= y <= o.g[3] + 1e-3
                            elif o.k == "v":
                                ok = math.hypot(o.g[0] - x, o.g[1] - y) <= o.r + 1e-3
                            else:
                                ok = rb._end_on_track(x, y, *o.g, o.r)
                            if ok:
                                break
                        if not ok:
                            dead.append(i)
                            break
                elif i.k == "v" and name != "GND" and len(self.via_layers(i, its)) < 2:
                    dead.append(i)
            if not dead:
                return removed
            ids = set(map(id, dead))
            self.items = [i for i in self.items if id(i) not in ids]
            removed += len(dead)

    # ---- карти для трасувальника
    def pen(self, name):
        return min(60 * (1 + self.rips.get(name, 0)), 900)

    def maps(self, name, hw, region):
        infl = hw + CLR + rb.MARGIN
        vr = rb.VIA_D / 2
        vinfl = vr + CLR + rb.MARGIN
        hard = [np.zeros((NY, NX), bool) for _ in RL]
        vhard = np.zeros((NY, NX), bool)
        soft, vsoft = {}, {}
        for i in self.items:
            if i.net == name:
                if i.k == "v":
                    rb.stamp_seg(vhard, *i.g, *i.g, i.r + vr + 0.25)
                elif i.k == "p":
                    rb.stamp_rect(vhard, *i.g, vr + 0.05)
                continue
            if i.k == "p":
                for l in i.ls:
                    rb.stamp_rect(hard[l], *i.g, infl - CLR + i.clr)
                rb.stamp_rect(vhard, *i.g, vinfl)
                continue
            g = line_of(i)
            if i.unit in (None, "npth"):
                tg, tv = hard, vhard
            else:
                q = self.pen(i.net)
                if q not in soft:
                    soft[q] = [np.zeros((NY, NX), bool) for _ in RL]
                    vsoft[q] = np.zeros((NY, NX), bool)
                tg, tv = soft[q], vsoft[q]
            for l in i.ls:
                rb.stamp_seg(tg[l], *g, i.r + infl)
            rb.stamp_seg(tv, *g, i.r + vinfl)
        if not starts(name, ANALOG):                # цифру тримаємо за 1 мм від аналогових доріжок
            near = soft[25] = [np.zeros((NY, NX), bool) for _ in RL]
            vsoft[25] = np.zeros((NY, NX), bool)
            for i in self.items:
                if i.k != "p" and i.net and starts(i.net, QUIET):
                    for l in i.ls:
                        rb.stamp_seg(near[l], *line_of(i), i.r + hw + 1.0)
            # In2 і B.Cu - сусідні шари без землі між ними: над аналоговою доріжкою цифру не ведемо
            over = soft[405] = [np.zeros((NY, NX), bool) for _ in RL]
            vsoft[405] = np.zeros((NY, NX), bool)
            for i in self.items:
                if i.k == "s" and i.ls[0] in (1, 2) and i.net and starts(i.net, QUIET):
                    rb.stamp_seg(over[3 - i.ls[0]], *line_of(i), i.r + hw + 0.3)
        for l, x1, y1, x2, y2 in self.keep:
            rb.stamp_rect(hard[l], x1, y1, x2, y2, hw)
            rb.stamp_rect(vhard, x1, y1, x2, y2, vr)
        cost = []
        for l in range(3):
            c = np.zeros((NY, NX), np.int32)
            for q, m in soft.items():
                c[m[l]] = np.maximum(c[m[l]], q)
            for rl, x1, y1, x2, y2, q in region:
                if rl == l:
                    c[int(y1 / GRID):int(y2 / GRID) + 1, int(x1 / GRID):int(x2 / GRID) + 1] += q
            rb.edge_mask(hard[l], rb.EDGE + hw + rb.MARGIN)
            c[hard[l]] = -1
            cost.append(c)
        vc = np.zeros((NY, NX), np.int32)
        for q, m in vsoft.items():
            vc[m] = np.maximum(vc[m], q * 6)
        for rl, x1, y1, x2, y2, q in region:
            if rl == 3:
                vc[int(y1 / GRID):int(y2 / GRID) + 1, int(x1 / GRID):int(x2 / GRID) + 1] += q
        rb.edge_mask(vhard, rb.EDGE + vr + rb.MARGIN)
        vc[vhard] = -1
        return cost, vc


def search(cost, vc, start, goal, via_cost, lcost, bbox):
    """A* сіткою. cost[l] - надбавка за клітинку (-1 = зайнято), vc - те саме для переходу."""
    gy, gx = np.nonzero(goal[0] | goal[1] | goal[2])
    if not len(gx):
        return None
    gx1, gx2, gy1, gy2 = int(gx.min()), int(gx.max()), int(gy.min()), int(gy.max())
    x_lo, y_lo, x_hi, y_hi = bbox
    plane = NX * NY
    co = [c.ravel().tolist() for c in cost]
    vo = vc.ravel().tolist()
    gl = [m.tobytes() for m in goal]
    cmin = min(lcost)
    steps = [[(1, 0, 10 * c // 10), (-1, 0, 10 * c // 10), (0, 1, 10 * c // 10), (0, -1, 10 * c // 10),
              (1, 1, 14 * c // 10), (1, -1, 14 * c // 10), (-1, 1, 14 * c // 10), (-1, -1, 14 * c // 10)]
             for c in lcost]
    best, parent, heap = {}, {}, []
    push, pop = heapq.heappush, heapq.heappop

    def h(x, y):
        dx = gx1 - x if x < gx1 else (x - gx2 if x > gx2 else 0)
        dy = gy1 - y if y < gy1 else (y - gy2 if y > gy2 else 0)
        return (10 * dx + 4 * dy if dx > dy else 10 * dy + 4 * dx) * cmin // 10

    for l in range(3):
        ys, xs = np.nonzero(start[l])
        for x, y in zip(xs.tolist(), ys.tolist()):
            k = l * plane + y * NX + x
            best[k] = 0
            push(heap, (h(x, y), 0, k))
    inf = 1 << 60
    while heap:
        _f, g, k = pop(heap)
        if g > best[k]:
            continue
        l, rem = divmod(k, plane)
        if gl[l][rem]:
            path = [k]
            while k in parent:
                k = parent[k]
                path.append(k)
            return [(q // plane, q % plane % NX, q % plane // NX) for q in path[::-1]], g
        y, x = divmod(rem, NX)
        c_l, g_l = co[l], gl[l]
        for dx, dy, c in steps[l]:
            jx, jy = x + dx, y + dy
            if jx < x_lo or jx > x_hi or jy < y_lo or jy > y_hi:
                continue
            r2 = rem + dy * NX + dx
            e = c_l[r2]
            if e < 0:
                if not g_l[r2]:
                    continue
                e = 0
            g2 = g + c + e
            k2 = k + dy * NX + dx
            if g2 < best.get(k2, inf):
                best[k2] = g2
                parent[k2] = k
                push(heap, (g2 + h(jx, jy), g2, k2))
        v = vo[rem]
        if v >= 0 and via_cost:
            for l2 in (0, 1, 2):
                if l2 != l and co[l2][rem] >= 0:
                    k2 = l2 * plane + rem
                    g2 = g + via_cost + v
                    if g2 < best.get(k2, inf):
                        best[k2] = g2
                        parent[k2] = k
                        push(heap, (g2 + h(x, y), g2, k2))
    return None


def corners(pts):
    out = [pts[0]]
    for p, q, r in zip(pts, pts[1:], pts[2:]):
        if (q[0] - p[0], q[1] - p[1]) != (r[0] - q[0], r[1] - q[1]):
            out.append(q)
    if len(pts) > 1:
        out.append(pts[-1])
    return out


def sub_box(sub):
    xs, ys = [], []
    for s in sub.segs:
        xs += [s[2], s[4]]
        ys += [s[3], s[5]]
    for c in sub.circ:
        xs.append(c[1])
        ys.append(c[2])
    for r in sub.rect:
        xs += [r[2], r[4]]
        ys += [r[3], r[5]]
    return min(xs), min(ys), max(xs), max(ys)


def rules(name, sens_boxes):
    """(ціна шарів F/In2/B, ціна переходу, надбавки районів) для кола."""
    if starts(name, SENS):
        return (10, 30, 30), 0 if "/INP_" not in name else 900, []
    reg = []
    if starts(name, ANALOG):
        if name.startswith(("/temp/TC", "TC1", "TC2", "Net-(FB")):
            return (10, 20, 14), 500, reg
        return (10, 13, 12), 400, reg
    for x1, y1, x2, y2 in AFE_BOX:
        reg.append((0, x1, y1, x2, y2, 60))
    for x1, y1, x2, y2 in TC_BOX:
        reg.append((0, x1, y1, x2, y2, 15))
    for b in sens_boxes:
        reg.append((3,) + b + (800,))
    return (12, 10, 11), 350, reg


class NoRoute(Exception):
    pass


class Autoroute:
    def __init__(self, model):
        self.m = model
        self.sens = []
        for i in model.items:
            if i.net and starts(i.net, ("/INN_", "KNOCK_")):
                x1, y1, x2, y2 = (min(line_of(i)[0::2]), min(line_of(i)[1::2]),
                                  max(line_of(i)[0::2]), max(line_of(i)[1::2])) if i.k != "p" else i.g
                self.sens.append((max(0, x1 - 1.5), max(0, y1 - 1.5), min(W, x2 + 1.5), min(H, y2 + 1.5)))

    def width(self, name, sub):
        w = WIDTH.get(name, 0.25)
        if len(sub.rect) == 1 and not sub.segs:
            r = sub.rect[0]
            if min(r[4] - r[2], r[5] - r[3]) < 0.5:
                w = 0.25
        return w

    def anchor(self, name, l, x, y):
        """Точка на осі доріжки або центр переходу того самого кола під точкою (x, y), якщо вона не на площадці."""
        best = None
        for i in self.m.items:
            if i.net != name or l not in i.ls:
                continue
            if i.k == "p":
                if i.g[0] <= x <= i.g[2] and i.g[1] <= y <= i.g[3]:
                    return None
                continue
            x1, y1, x2, y2 = line_of(i)
            dx, dy = x2 - x1, y2 - y1
            l2 = dx * dx + dy * dy
            t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / l2))
            c = (x1 + t * dx, y1 + t * dy)
            d = math.hypot(c[0] - x, c[1] - y)
            if d <= i.r + 1e-3 and (best is None or d < best[0]):
                best = (d, c)
        return best[1] if best and best[0] > 1e-3 else None

    def lay(self, name, path, hw, unit):
        runs, cur = [], [path[0]]
        for n in path[1:]:
            if n[0] != cur[-1][0]:
                runs.append(cur)
                cur = [n]
            else:
                cur.append(n)
        runs.append(cur)
        new = []
        for ri, run in enumerate(runs):
            l = run[0][0]
            pts = corners([(x, y) for _l, x, y in run])
            if len(pts) > 2:
                pts = rb.smooth(self.cur_cost[l] != 0, pts)
            xy = [(x * GRID, y * GRID) for x, y in pts]
            for end, at in ((0, ri == 0), (-1, ri == len(runs) - 1)):
                if not at:
                    continue
                x, y = xy[end]
                c = self.anchor(name, l, x, y)
                if c:                               # кінець доріжки - на вісь чужого відрізка чи в центр переходу
                    xy.insert(0, c) if end == 0 else xy.append(c)
                for p in self.m.items:              # або в центр площадки
                    if p.k == "p" and p.net == name and l in p.ls and \
                            p.g[0] <= x <= p.g[2] and p.g[1] <= y <= p.g[3] and \
                            max(p.g[2] - p.g[0], p.g[3] - p.g[1]) < 4:
                        c = ((p.g[0] + p.g[2]) / 2, (p.g[1] + p.g[3]) / 2)
                        if math.hypot(c[0] - x, c[1] - y) > 1e-3:
                            xy.insert(0, c) if end == 0 else xy.append(c)
                        break
            for p, q in zip(xy, xy[1:]):
                new.append(Item("s", name, (l,), p + q, hw, unit))
            if ri < len(runs) - 1:
                new.append(Item("v", name, ALL, (run[-1][1] * GRID, run[-1][2] * GRID), rb.VIA_D / 2, unit))
        return new

    def commit(self, name, new):
        """Кладе нові доріжки і знімає м'які, яким вони заважають. Повертає назви зачеплених кіл."""
        hit = set()
        for o in self.m.items:
            if o.net == name:
                continue
            for i in new:
                if gap(i, o) < o.clr - 1e-3:
                    if o.k == "p" or o.unit in (None, "npth"):
                        raise RuntimeError(f"{name} перетинає закріплене коло {o.net} біля {o.g}")
                    hit.add((o.net, o.unit))
                    break
        if hit:
            self.m.items = [o for o in self.m.items if (o.net, o.unit) not in hit]
            for n in {h[0] for h in hit}:
                self.m.rips[n] = self.m.rips.get(n, 0) + 1
        self.m.items += new
        return {h[0] if h[0] != "GND" else h[1] for h in hit}

    def find(self, name, w, src, goal_subs, lcost, vcost, reg):
        cost, vc = self.m.maps(name, w / 2, reg)
        self.cur_cost = cost
        start = rb.copper_mask(src, name, w / 2)
        goal = [np.zeros((NY, NX), bool) for _ in RL]
        for s in goal_subs:
            for l, g in enumerate(rb.copper_mask(s, name, w / 2)):
                goal[l] |= g
        b1 = sub_box(src)
        near = min(goal_subs, key=lambda s: math.hypot(
            max(sub_box(s)[0] - b1[2], b1[0] - sub_box(s)[2], 0),
            max(sub_box(s)[1] - b1[3], b1[1] - sub_box(s)[3], 0)))
        b2 = sub_box(near)
        for margin in (12, 100):
            box = (min(b1[0], b2[0]) - margin, min(b1[1], b2[1]) - margin,
                   max(b1[2], b2[2]) + margin, max(b1[3], b2[3]) + margin)
            ib = (max(0, int(box[0] / GRID)), max(0, int(box[1] / GRID)),
                  min(NX - 1, int(box[2] / GRID)), min(NY - 1, int(box[3] / GRID)))
            res = search(cost, vc, start, goal, vcost, lcost, ib)
            if res:
                return res
        return None

    def net(self, name):
        """З'єднує всі острівці кола. Повертає кола, які довелося зняти."""
        hit = set()
        while True:
            subs = self.m.clusters(name)
            if len(subs) < 2:
                return hit
            subs.sort(key=lambda s: (len(s.rect), len(s.segs)))
            src = subs[0]
            lcost, vcost, reg = rules(name, self.sens)
            w = self.width(name, src)
            res = self.find(name, w, src, subs[1:], lcost, vcost, reg)
            if res is None and w > 0.25:
                w = 0.25
                res = self.find(name, w, src, subs[1:], lcost, vcost, reg)
            if res is None:
                raise NoRoute(f"{name}: немає шляху від {tuple(round(v, 1) for v in sub_box(src))}")
            self.m.n += 1
            hit |= self.commit(name, self.lay(name, res[0], w / 2, f"n{self.m.n}"))

    def ground(self, key):
        """Земляна площадка -> коротка доріжка -> перехід у площину. key = 'G:x:y:шар'."""
        _g, x, y, l = key.split(":")
        x, y, l = float(x), float(y), int(l)
        for s in self.m.clusters("GND"):
            if (s.circ or any(not r[6] for r in s.rect)) and any(l in r[0] and r[2] <= x <= r[4] and r[3] <= y <= r[5] for r in s.rect):
                return set()
        pad = next(i for i in self.m.items if i.k == "p" and i.net == "GND" and l in i.ls and
                   i.g[0] <= x <= i.g[2] and i.g[1] <= y <= i.g[3])
        w = 0.4 if min(pad.g[2] - pad.g[0], pad.g[3] - pad.g[1]) >= 0.5 else 0.25
        for w in (w, 0.25):
            cost, vc = self.m.maps("GND", w / 2, [])
            self.cur_cost = cost
            src = self.m._cu([pad])
            start = rb.copper_mask(src, "GND", w / 2)
            # ціль - будь-яке місце під перехід; зайняті м'якими доріжками місця дорожчі
            for lim in (0, 400, 10000):
                goal = [np.zeros((NY, NX), bool) for _ in RL]
                goal[l] = (vc >= 0) & (vc <= lim) & (cost[l] >= 0)
                reach = 2.5 if lim == 0 else 4.0
                ib = (max(0, int((x - reach) / GRID)), max(0, int((y - reach) / GRID)),
                      min(NX - 1, int((x + reach) / GRID)), min(NY - 1, int((y + reach) / GRID)))
                res = search(cost, vc, start, goal, 0, (10, 10, 10), ib)
                if res:
                    new = self.lay("GND", res[0], w / 2, key)
                    new.append(Item("v", "GND", ALL, (res[0][-1][1] * GRID, res[0][-1][2] * GRID),
                                    rb.VIA_D / 2, key))
                    return self.commit("GND", new)
        raise NoRoute(f"земля {key}")

    def run(self, queue, limit=600):
        t0, done, fails = time.time(), 0, {}
        queue = list(queue)
        while queue and done < limit:
            name = queue.pop(0)
            t1 = time.time()
            try:
                hit = self.ground(name) if name.startswith("G:") else self.net(name)
            except NoRoute as e:
                fails[name] = fails.get(name, 0) + 1
                print("  !", e, flush=True)
                if fails[name] < 3:
                    queue.append(name)
                continue
            done += 1
            for h in sorted(hit):
                if h not in queue:
                    queue.append(h)
            if hit or time.time() - t1 > 5:
                print(f"  {done:3} {name:22} {time.time() - t1:5.1f} с, у черзі {len(queue)}"
                      + (f", знято: {', '.join(sorted(hit))}" if hit else ""), flush=True)
        print(f"трасування: {done} кроків, {time.time() - t0:.0f} с, лишилось {len(queue)}")
        return queue


# ================================================================== складання плати
def add_footprint(board, ref, comp):
    lib, name = comp["fp"].split(":")
    fp = pcbnew.FootprintLoad(a.lib_path(lib), name)
    if fp is None:
        raise SystemExit(f"немає посадкового місця {comp['fp']}")
    fp.SetReference(ref)
    fp.SetFPID(pcbnew.LIB_ID(lib, name))
    board.Add(fp)
    refo = fp.Reference()
    fp.Value().SetVisible(False)
    if ref.startswith("TP"):
        refo.SetVisible(False)
    else:
        refo.SetLayer(pcbnew.F_Fab)
        small = fp.GetPadCount() <= 6
        refo.SetTextSize(pcbnew.VECTOR2I(mm(0.6 if small else 1.0), mm(0.6 if small else 1.0)))
        refo.SetTextThickness(mm(0.1 if small else 0.15))
    return fp


def move(fp, x, y, rot):
    if fp.IsFlipped():                              # іоністор у зв'язковому вузлі стояв на нижньому боці
        fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    fp.SetPosition(P(x, y))
    fp.SetOrientationDegrees(rot)
    refo = fp.Reference()
    if refo.IsVisible():
        refo.SetPosition(fp.GetPosition())
        refo.SetTextAngleDegrees(0)


def write_rules():
    """Правило DRC для J11: у бібліотечному посадковому місці від прорізу під штир до площадок A12, B1 - 0,42 мм."""
    with open(os.path.join(PRJ, NAME + ".kicad_dru"), "w", encoding="utf-8") as f:
        f.write("(version 1)\n\n(rule \"J11 peg slot\"\n"
                "  (condition \"A.memberOfFootprint('J11') && B.memberOfFootprint('J11')\")\n"
                "  (constraint edge_clearance (min 0.4mm)))\n")


def net_maker(board):
    nets = {}

    def net(name):
        if name not in nets:
            ni = board.FindNet(name)
            if ni is None:
                ni = pcbnew.NETINFO_ITEM(board, name)
                board.Add(ni)
            nets[name] = ni
        return nets[name]
    return net


def dress(fp, ref, comp, pad_net, net):
    """Усе, що деталь бере зі схеми: аркуш, номінал, DNP, поля, кола площадок."""
    fp.SetPath(pcbnew.KIID_PATH(comp["sheet"] + comp["uuid"]))
    fp.SetValue(comp["value"])
    fp.SetDNP("DNP" in comp["value"] or ref in cg.DNP_EXTRA)
    for fname, text in [("Datasheet", comp["datasheet"]), ("Description", comp["description"])] + \
            list(comp["extra"].items()):
        if fp.HasField(fname):
            fp.GetField(fname).SetText(text)
        else:
            fp.SetField(fname, text)
        fp.GetField(fname).SetVisible(False)
    for pad in fp.Pads():
        want = pad_net.get((ref, pad.GetNumber()), "")
        if want:
            pad.SetNet(net(want))
        else:
            pad.SetNetCode(0)
        if (ref, pad.GetNumber()) in cg.SOLID_PADS:
            pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)


def pads_at(board):
    return {(fp.GetReference(), p.GetNumber()): p.GetNetname() for fp in board.GetFootprints() for p in fp.Pads()}


def in_box(g, b):
    return all(b[0] <= x <= b[2] for x in g[0::2]) and all(b[1] <= y <= b[3] for y in g[1::2])


def build():
    os.makedirs(os.path.join(PRJ, "output"), exist_ok=True)
    shutil.copyfile(SRC, PCB)
    a.write_project()
    comps, pad_net = a.load_netlist()
    board = pcbnew.LoadBoard(PCB)
    for r in AMP_PARTS + ADC_PARTS + CLK_PARTS:      # наявний вузол вібрації стає віссю 2
        fp = board.FindFootprintByReference(r)
        fp.SetReference(plus100(r))
    old_net = pads_at(board)
    for z in list(board.Zones()):
        if z.GetIsRuleArea():
            rb.take(board, z)
    for d in list(board.GetDrawings()):
        if isinstance(d, pcbnew.PCB_TEXT):
            rb.take(board, d)
    where = {fp.GetReference(): (*bxy(fp.GetPosition()), fp.GetOrientationDegrees())
             for fp in board.GetFootprints()}
    for fp in list(board.GetFootprints()):
        ref = fp.GetReference()
        if ref not in comps or fp.GetFPIDAsString().split(":")[-1] != comps[ref]["fp"].split(":")[-1]:
            rb.take(board, fp)

    m = Model()
    m.load_tracks(board)

    # --- розміщення
    place = dict(PLACE)
    for parts, (dx, dy) in ((AMP_PARTS, AMP_SHIFT), (ADC_PARTS, ADC_SHIFT)):
        for r in parts:
            x, y, rot = where[plus100(r)]
            place[r] = (x + dx, y + dy, rot)
    have = {fp.GetReference(): fp for fp in board.GetFootprints()}
    for ref in sorted(comps):
        if ref not in have:
            if ref not in place:
                raise SystemExit(f"немає місця для {ref}")
            have[ref] = add_footprint(board, ref, comps[ref])
        if ref in place:
            move(have[ref], *place[ref])
        elif ref in REFRESH:
            rb.take(board, have[ref])
            have[ref] = add_footprint(board, ref, comps[ref])
            move(have[ref], *where[ref])
    for p in have["U7"].Pads():                     # теплові отвори 0,2 -> 0,3 мм, як у TechBIT_main.pretty
        if p.GetNumber() == "41" and p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
            p.SetDrillSize(pcbnew.VECTOR2I(mm(0.3), mm(0.3)))
    have["U7"].SetFPID(pcbnew.LIB_ID(*comps["U7"]["fp"].split(":")))
    for ref in FINE:
        have[ref].SetLocalClearance(mm(FINE_CLR))

    # --- кола, поля, шляхи аркушів
    net = net_maker(board)
    rename = {}
    for ref, fp in have.items():
        for pad in fp.Pads():
            want = pad_net.get((ref, pad.GetNumber()), "")
            was = old_net.get((ref, pad.GetNumber()), "")
            if was and want and was != want and ref not in ("U7",) and ref not in place:
                rename[was] = want
        dress(fp, ref, comps[ref], pad_net, net)
    for i in m.items:
        i.net = rename.get(i.net, i.net)

    # --- доріжки: копія вузла вібрації для осі 1
    live = set(pad_net.values())
    copied = []
    shared = ("GND", "AVDD", "3V3", "VREF", "DIAG_1K")
    for parts, (dx, dy), box in ((AMP_PARTS, AMP_SHIFT, (32.0, 50.2, 68.2, 62.6)),
                                 (ADC_PARTS, ADC_SHIFT, (40.9, 58.9, 59.2, 76.0))):
        amap = {}
        for r in parts:
            for (ref, num), n in pad_net.items():
                if ref == plus100(r):
                    amap.setdefault(n, pad_net[(r, num)])
        for i in m.items:
            if i.net in amap and in_box(line_of(i), box) and (amap[i.net] != i.net or i.net in shared):
                g = tuple(v + (dx if k % 2 == 0 else dy) for k, v in enumerate(i.g))
                copied.append(Item(i.k, amap[i.net], i.ls, g, i.r, None, i.drill))
    sd_box = (9.5, 82.5, 36.0, 99.6)
    sd_nets = {"SD_CMD", "SD_D0", "/sd/SD_D1", "/sd/SD_D2", "/sd/SD_D3", "/sd/SD_CLK_R", "3V3", "GND"}
    # вхід живлення: клемник -> D2 (TVS) і D1, далі на стару шину VIN_PROT
    for n, w, pts in (("/power/+24V_IN", 1.2, ((37.05, 8.0), (37.05, 12.05), (36.7, 12.4))),
                      ("/power/+24V_IN", 1.2, ((37.05, 8.0), (47.1, 8.0), (48.1, 9.0))),
                      ("VIN_PROT", 1.2, ((40.7, 12.4), (40.7, 15.3), (37.2, 15.3)))):
        for p_, q_ in zip(pts, pts[1:]):
            copied.append(Item("s", n, (0,), p_ + q_, w / 2))
    # живлення контролера: старі обрізки до колишніх місць C62, C63 знімаємо, натомість широка доріжка від виводу 2 до C62, C63 (проходить під корпусом клемника J2)
    px, py = bxy(next(p for p in have["U7"].Pads() if p.GetNumber() == "2").GetPosition())
    cx, cy = bxy(next(p for p in have["C63"].Pads() if p.GetNumber() == "1").GetPosition())
    dx, dy = bxy(next(p for p in have["C62"].Pads() if p.GetNumber() == "1").GetPosition())
    m.items = [i for i in m.items if not (i.net == "3V3" and i.k == "s" and i.ls == (0,) and
                                          in_box(i.g, (3.4, 33.0, 10.2, 37.8)))]
    for g, w in (((px, py, px, cy), 0.8), ((px, cy, cx, cy), 0.8), ((cx, cy, dx, dy), 0.6)):
        copied.append(Item("s", "3V3", (0,), g, w / 2))
    m.items = [i for i in m.items if i.net in live and
               not any(i.net.startswith(p) for p in REROUTE) and
               not (i.net in sd_nets and in_box(line_of(i), sd_box)) and
               not (i.net in SHARED and in_box(line_of(i), OLD_USB))]
    m.load_pads(board)
    for x, y in D2_GND + U2_HEAT:                   # місця під ці переходи тримаємо вільними, ставимо їх у finish()
        q = rb.VIA_D / 2 + CLR
        m.keep += [(l, x - q, y - q, x + q, y + q) for l in ALL]

    # --- старі доріжки, що заважають новим площадкам або копіям, знімаємо
    moved = {r for r in have if r in place}
    fresh = [p for p in m.items if p.k == "p"]
    centers = {tuple(round(v, 3) for v in bxy(p.GetPosition())) for r in moved for p in have[r].Pads()}
    new_pads = [p for p in fresh if any(p.g[0] < x < p.g[2] and p.g[1] < y < p.g[3] for x, y in centers)]
    old = [i for i in m.items if i.k != "p" and i.unit != "npth"]
    npth = [i for i in m.items if i.unit == "npth"]
    for c in copied:                            # копії не мають зачіпати те, що стоїть на новому місці
        c.unit = "bad" if any(p.net != c.net and gap(c, p) < CLR - 1e-3 for p in fresh + npth) else None
    copied = [c for c in copied if c.unit is None]
    drop, n_drop = set(), 0
    gvias = [c for c in copied if c.net == "GND" and c.k == "v"]
    for i in old:
        if any(p.net != i.net and gap(i, p) < CLR - 1e-3 for p in new_pads) or \
                any(c.net != i.net and gap(i, c) < CLR - 1e-3 for c in copied):
            drop.add(id(i))
        elif i.net == "GND" and i.k == "v":         # два отвори впритул не свердлимо
            if any(p.net == "GND" and gap(i, p) < 0.1 for p in new_pads) or \
                    any(math.hypot(i.g[0] - v.g[0], i.g[1] - v.g[1]) < 0.9 for v in gvias):
                drop.add(id(i))
    m.items = [i for i in m.items if id(i) not in drop] + copied
    n_drop = len(drop)
    # від ферита FB7 (понижувач 3,8 В) на шині VIN_PROT лишається обрізок 0,3 мм
    m.items = [i for i in m.items if not (i.net == "VIN_PROT" and i.k == "s" and
                                          math.hypot(i.g[0] - i.g[2], i.g[1] - i.g[3]) < 0.35)]
    n_trim = sum(m.trim(n) for n in sorted({i.net for i in m.items if i.k == "s"}))
    for n in sorted({i.net for i in m.items if i.k != "p" and i.net and i.net != "GND"}):
        n_trim += m.drop_islands(n)             # обрізки, які вже не торкаються жодної площадки
    # вільні зшивальні переходи старої плати знімаємо: наприкінці ставимо заново
    gnd = [i for i in m.items if i.net == "GND"]
    tied = []
    for v in gnd:
        if v.k == "v" and v.unit is None and not any(
                o.k == "p" and o.g[0] <= v.g[0] <= o.g[2] and o.g[1] <= v.g[1] <= o.g[3] or
                o.k == "s" and rb._pt_seg(*v.g, *o.g) <= o.r + v.r for o in gnd):
            tied.append(id(v))
    m.items = [i for i in m.items if id(i) not in set(tied)]
    for i in m.items:
        if i.k in "sv" and i.unit is None and i.net not in HARD_OLD and not i.net.startswith("/afe") \
                and not i.net.startswith("Net-(C"):
            i.unit = "old"
    spots = [Item("v", "", ALL, at, rb.VIA_D / 2) for at in D2_GND + U2_HEAT]
    busy = {i.net for i in m.items if i.unit == "old" and any(gap(i, v) < CLR for v in spots)}
    m.items = [i for i in m.items if not (i.unit == "old" and i.net in busy)]      # трасувальник проведе їх заново
    m.items += fanout(pad_net)                  # після очищення: доти це глухі кінці
    print(f"скопійовано доріжок: {len(copied)}; знято через нові деталі: {n_drop}; глухих кінців: {n_trim}; "
          f"зшивальних переходів знято: {len(tied)}; деталей {len(have)}, з них нових або перенесених {len(moved)}")
    return board, net, m, moved


def open_nets(m):
    out = []
    for n in sorted({i.net for i in m.items if i.k == "p" and i.net and i.net != "GND"}):
        if len(m.clusters(n)) > 1:
            out.append(n)
    return out


def order(m, names):
    def key(n):
        xs = [(i.g[0] + i.g[2]) / 2 for i in m.of(n) if i.k == "p"]
        ys = [(i.g[1] + i.g[3]) / 2 for i in m.of(n) if i.k == "p"]
        size = max(xs) - min(xs) + max(ys) - min(ys)
        cls = 0 if starts(n, SENS) else 1 if n.startswith(("/temp/TC", "TC1", "TC2", "Net-(FB")) else 2 if size < 12 else 3
        return cls, size
    return sorted(names, key=key)


def ground_jobs(board, moved):
    out = []
    for fp in board.GetFootprints():
        if fp.GetReference() not in moved:
            continue
        for p in fp.Pads():
            if p.GetNetname() == "GND" and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                x, y = bxy(p.GetPosition())
                out.append(f"G:{x:.3f}:{y:.3f}:0")
    return out


# ================================================================== підписи
MOVED_TEXT = {"PWR IN": (41.6, 15.6), "microSD": (63.1, 11.0)}      # режим update пересуває їх і на готовій платі


def silk(board):
    """Підписи на шовкографії. Ті, що вже є на платі, не чіпає, навіть якщо їх посунули вручну."""
    there = Counter((d.GetText(), d.GetLayer()) for d in board.GetDrawings() if isinstance(d, pcbnew.PCB_TEXT))

    def text(s, x, y, size=0.8, just=None, layer=pcbnew.F_SilkS, angle=0):
        if there[s, layer]:
            there[s, layer] -= 1
            return
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s)
        t.SetPosition(P(x, y))
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
        t.SetTextThickness(mm(max(0.12, size * 0.15)))
        t.SetTextAngleDegrees(angle)
        if layer == pcbnew.B_SilkS:
            t.SetMirrored(True)
        if just:
            t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT if just == "left" else pcbnew.GR_TEXT_H_ALIGN_RIGHT)
        board.Add(t)

    bs = pcbnew.B_SilkS
    for x, s, dy in ((24.0, "PF", 1.8), (27.1, "TX0", 1.8), (36.4, "GND", -1.95), (39.5, "3V3", -1.95), (42.6, "BCK", 1.95), (45.7, "LR", 1.95),
                     (48.8, "DIN1", 1.95)):
        text(s, x, 77.2 + dy)
    text("DIN2", 53.3, 77.2, just="left")
    text("SCK", 26.8, 70.2, just="left")
    text("MISO", 26.8, 67.0, just="left")
    text("5V", 60.45, 35.5, just="left")
    text("VIN", 34.8, 40.75)
    text("AVDD", 34.35, 71.2, just="right")
    text("VREF", 38.15, 73.5, just="right")
    for s, x, y in (("AMP 1L", 37.5, 83.95), ("AMP 1R", 62.5, 83.95), ("AMP 2L", 37.5, 54.45), ("AMP 2R", 62.5, 54.45)):
        text(s, x, y)
    text("STAT", 28.5, 50.4, just="left")       # D13, зелений: стан, керує контролер
    text("PWR", 28.5, 52.2, just="left")        # D14, червоний: є 3V3
    # назви виводів знизу: згори їх закривають роз'єми і деталі
    for i, s in enumerate(("24V", "GND", "KL15")):
        text(s, 37.05 - 3.5 * i, 11.6, layer=bs)
    text("PWR IN", 33.55, 4.4, 0.9, layer=bs)
    wheels = (("J2", "WHEEL 2L"), ("J1", "WHEEL 1L"), ("J4", "WHEEL 2R"), ("J3", "WHEEL 1R"))
    for ref, name in wheels:
        x, y, rot = PLACE[ref]
        left = rot == 270
        for i, s in enumerate(("SIG", "RET", "SH", "TC+", "TC-")):
            text(s, 10.6 if left else 89.4, y + 3.5 * i * (1 if left else -1), 0.8, "right" if left else "left",
                 layer=bs)
        mid = y + (7.0 if left else -7.0)
        text(name, 3.6 if left else 96.4, mid, 1.2, layer=bs, angle=90)
    # назви клемників згори: однакові роз'єми стоять поруч, їх легко переплутати
    text("PWR IN", *MOVED_TEXT["PWR IN"])
    text("1L", 11.6, 88.6, 1.5)
    text("2L", 11.8, 59.0, 1.5)
    text("1R", 88.4, 88.6, 1.5)
    text("2R", 88.4, 37.0, 1.5)
    text("RST", 15.5, 92.6)
    text("BOOT", 24.8, 92.6)
    text("microSD", *MOVED_TEXT["microSD"], 0.9)
    text("TechBIT MAIN v2 rev A", 72.0, 95.5, 1.2)
    text("AXLE 2", 50.0, 47.4, 1.0)
    text("AXLE 1", 50.0, 92.6, 1.0)


def pour_3v3(board, net):
    for layer, (x1, y1, x2, y2) in U2_POUR:
        z = cg.gnd_zone(board, net("3V3"), layer, "U2_HEAT")
        z.SetAssignedPriority(1)
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        o = z.Outline()
        o.RemoveAllContours()
        o.NewOutline()
        for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)):
            o.Append(P(x, y))


def extra_vias(m):
    """Переходи, що не входять у трасування: струм сплеску від D2 у землю, тепло фланця U2 у полігони 3V3."""
    n = 0
    for name, spots in (("GND", D2_GND), ("3V3", U2_HEAT)):
        for x, y in spots:
            v = Item("v", name, ALL, (x, y), rb.VIA_D / 2)
            if any(gap(v, o) < (o.clr if o.net != name else 0.0) - 1e-3 and not (o.net == name and o.k == "s")
                   for o in m.items):
                print(f"  перехід {name} ({x}, {y}) не стає")
                continue
            m.items.append(v)
            n += 1
    print(f"переходів для сплеску і тепла: {n} з {len(D2_GND) + len(U2_HEAT)}")


def attach_3d_models(board):
    for ref, path in MODELS_3D.items():
        fp = board.FindFootprintByReference(ref)
        if not fp:
            continue
        ms = fp.Models()
        if ms:
            ms[0].m_Filename = path
        else:
            m = pcbnew.FP_3DMODEL()
            m.m_Filename = path
            ms.append(m)


# Реперні знаки для автоматичного монтажу: центр за 5 мм від країв. Три кути з чотирьох, щоб
# перевернуту на 180° плату автомат не сплутав. Знак не має кола, у схемі його немає.
FIDUCIALS = {"FID1": (5.0, 10.0), "FID2": (95.0, 10.0), "FID3": (90.0, 95.0)}


def fiducials(board):
    """Ставить знаки, яких ще немає. Наявні не чіпає. Повертає позначення доданих."""
    have = {fp.GetReference() for fp in board.GetFootprints()}
    new = [r for r in FIDUCIALS if r not in have]
    for ref in new:
        fp = pcbnew.FootprintLoad(a.lib_path("Fiducial"), "Fiducial_1mm_Mask2mm")
        fp.SetFPID(pcbnew.LIB_ID("Fiducial", "Fiducial_1mm_Mask2mm"))
        fp.SetReference(ref)
        fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM)
        fp.Reference().SetVisible(False)
        fp.Value().SetVisible(False)
        board.Add(fp)
        fp.SetPosition(P(*FIDUCIALS[ref]))
    return new


def only_fiducials():
    board = pcbnew.LoadBoard(PCB)
    new = fiducials(board)
    if not new:
        print("знаки вже стоять, плату не змінено")
        return
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    print("додано", ", ".join(new), "->", PCB)


def finish(board, net, m):
    for n in sorted({i.net for i in m.items if i.k == "s"}):
        m.trim(n)
    m.merge_stubs()
    broken = open_nets(m)
    if broken:
        raise SystemExit(f"очищення доріжок розірвало кола: {broken}")
    extra_vias(m)
    m.store(board, net)
    attach_3d_models(board)
    silk(board)
    fiducials(board)
    pour_3v3(board, net)
    cg.stitch(board)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    a.write_project()
    write_rules()
    print("збережено", PCB)


def ratsnest(board, m, path):
    """Картинка розміщення: мідь, контури і прямі лінії незведених кіл."""
    ghosts = []
    for n in open_nets(m):
        subs = m.clusters(n)
        pts = [((sub_box(s)[0] + sub_box(s)[2]) / 2, (sub_box(s)[1] + sub_box(s)[3]) / 2) for s in subs]
        left, tree = pts[1:], pts[:1]
        while left:
            d, p, q = min((math.hypot(p[0] - q[0], p[1] - q[1]), p, q) for p in tree for q in left)
            ghosts.append((p, q))
            left.remove(q)
            tree.append(q)
    gnet = pcbnew.NETINFO_ITEM(board, "_rats")
    board.Add(gnet)
    tmp = []
    for p, q in ghosts:
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(P(*p))
        t.SetEnd(P(*q))
        t.SetLayer(pcbnew.F_Cu)
        t.SetWidth(mm(0.1))
        t.SetNet(gnet)
        board.Add(t)
        tmp.append(t)
    rb.debug_png(board, path, (0, 0, 100, 100), 2, highlight=("_rats",))
    for t in tmp:
        rb.take(board, t)


def update():
    """Підганяє готову плату під змінену схему: номінали й поля - усім, нові посадкові місця - лише там, де вони
    змінилися. Трасувальник веде доріжки тільки до цих деталей, решту міді вважає закріпленою.
    Деталі, названі в командному рядку, ставить заново: на місце з таблиці PLACE, а якщо їх там немає - на те саме."""
    comps, pad_net = a.load_netlist()
    board = pcbnew.LoadBoard(PCB)
    net = net_maker(board)
    have = {fp.GetReference(): fp for fp in board.GetFootprints() if not fp.IsBoardOnly()}
    named = [r for r in sys.argv[1:] if r != "update"]
    unknown = [r for r in named if r not in comps]
    if unknown:
        raise SystemExit(f"немає у схемі: {', '.join(unknown)}; плату не змінено")
    new = sorted(r for r in comps if r in named or r not in have or have[r].GetFPIDAsString() != comps[r]["fp"])
    homeless = [r for r in new if r not in have and r not in PLACE]
    if homeless:
        raise SystemExit(f"впишіть координати в PLACE: {', '.join(homeless)}; плату не змінено")
    at = {r: PLACE[r] if r not in have or r in named and r in PLACE else
          (*bxy(have[r].GetPosition()), have[r].GetOrientationDegrees()) for r in new}
    for r in REFRESH:                           # те саме місце в новішій редакції бібліотеки: мідь не чіпаємо
        if r in have and r not in new:
            x, y, rot = (*bxy(have[r].GetPosition()), have[r].GetOrientationDegrees())
            rb.take(board, have[r])
            have[r] = add_footprint(board, r, comps[r])
            move(have[r], x, y, rot)
            dress(have[r], r, comps[r], pad_net, net)
    m = Model()
    m.load_tracks(board)
    m.load_pads(board)
    for v in [i for i in m.items if i.k == "v" and i.unit != "npth" and i.net not in ("", "GND") and
              len(m.via_layers(i, m.of(i.net))) < 2]:
        v.net += " (полігон)"                   # перехід тримає полігон, якого модель не бачить: це просто перешкода
    # 1. знімаємо старі посадкові місця; решта деталей бере зі схеми номінали й кола
    gone = [have.pop(r) for r in sorted(have) if r in new or r not in comps]
    before = {(r, p.GetNumber()): p.GetNetname() for r, fp in have.items() for p in fp.Pads()}
    for r, fp in have.items():
        dress(fp, r, comps[r], pad_net, net)
    turned = [p for r, fp in have.items() for p in fp.Pads() if p.GetNetname() != before[r, p.GetNumber()]]
    loose = {p.GetNetname() for fp in gone for p in fp.Pads()} | \
            {n for (r, num), n in before.items() if n != pad_net.get((r, num), "")}
    if named:                                   # кола переставлених деталей ведемо заново, спільні - лише поруч із ними
        ours = {p.GetNetname() for fp in gone for p in fp.Pads()} - {""}
        spots = [sub_box(m._cu([i for i in m.items if i.k == "p" and any(
            i.g[0] < x < i.g[2] and i.g[1] < y < i.g[3] for x, y in (bxy(p.GetPosition()) for p in fp.Pads()))]))
            for fp in gone]
        spots = [(x1 - 1.0, y1 - 1.0, x2 + 1.0, y2 + 1.0) for x1, y1, x2, y2 in spots]
        m.items = [i for i in m.items if i.k == "p" or i.unit == "npth" or i.net not in ours or
                   i.net in SHARED and not any(in_box(line_of(i), b) for b in spots)]
    for fp in gone:
        rb.take(board, fp)
    m.load_pads(board)
    for n in sorted(loose - {""}):              # доріжки до знятих площадок - до найближчого розгалуження
        m.trim(n)
    # 2. ставимо нові й прибираємо чужу мідь, на яку вони наступили
    for r in new:
        have[r] = add_footprint(board, r, comps[r])
        move(have[r], *at[r])
        dress(have[r], r, comps[r], pad_net, net)
    m.load_pads(board)
    spots = [bxy(p.GetPosition()) for p in turned + [p for r in new for p in have[r].Pads()]]
    pads = [i for i in m.items if i.k == "p" and any(i.g[0] < x < i.g[2] and i.g[1] < y < i.g[3] for x, y in spots)]
    hit = {id(i): i.net for i in m.items if i.k != "p" and i.unit != "npth" and
           any(p.net != i.net and gap(i, p) < p.clr - 1e-3 for p in pads)}
    m.items = [i for i in m.items if id(i) not in hit]
    for n in sorted(set(hit.values())):
        m.trim(n)
    if "J11" in new:
        m.items += fanout(pad_net)
    # 3. доводимо лише те, що розірвалося
    left = Autoroute(m).run(ground_jobs(board, new) + order(m, open_nets(m)))
    if left or open_nets(m):
        raise SystemExit(f"не доведено: {left or open_nets(m)}; плату не змінено")
    m.store(board, net, changed=True)
    attach_3d_models(board)
    for d in board.GetDrawings():
        if isinstance(d, pcbnew.PCB_TEXT) and d.GetLayer() == pcbnew.F_SilkS and d.GetText() in MOVED_TEXT:
            d.SetPosition(P(*MOVED_TEXT[d.GetText()]))
    silk(board)
    fiducials(board)
    if named:                                   # зшивальні переходи там, де деталі звільнили місце
        cg.stitch(board)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    a.write_project()
    write_rules()
    print(f"нові посадкові місця: {', '.join(new) or 'немає'}; знято доріжок: "
          f"{len(m.read) - sum(i.src is not None for i in m.items)}, додано: "
          f"{sum(i.k in 'sv' and i.unit != 'npth' and i.src is None for i in m.items)}")
    print("збережено", PCB)


def main():
    if "update" in sys.argv:
        return update()
    if "fiducials" in sys.argv:
        return only_fiducials()
    board, net, m, moved = build()
    todo = open_nets(m)
    print(f"кіл довести: {len(todo)}")
    if "place" in sys.argv:
        m.store(board, net)
        ratsnest(board, m, os.path.join(DBG, "place.png"))
        pcbnew.SaveBoard(PCB, board)
        return
    ar = Autoroute(m)
    left = ar.run(ground_jobs(board, moved) + order(m, todo))
    still = open_nets(m)
    print("не доведено:", still or "нічого", left or "")
    finish(board, net, m)
    if still or left:
        sys.exit(1)


if __name__ == "__main__":
    main()
