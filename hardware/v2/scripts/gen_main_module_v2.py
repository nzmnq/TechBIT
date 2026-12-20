#!/usr/bin/env python3
"""Генератор схеми основного модуля TechBIT v2 на 4 колеса (KiCad 10).

Основний модуль = ESP32-S3 + два вузли вібрації + 4 термопари + microSD. Без LTE, без CAN, без LoRa:
дані йдуть по Bluetooth Long Range у пристрій у кабіні.
Специфікація: docs/comm-node-v2-spec.md, п. 19.

Скрипт лише читає генератори осьового вузла (gen_axle_node_v2.py) і зв'язкового вузла
(gen_comm_node_v2.py): бере з них клас аркуша, символи, понижувач, аркуш карти й аркуш вібрації.
Пише тільки в kicad/main_module_v2; файли kicad/comm_node_v2 (ревізія B) не змінює.

Позначення: деталі, які є і в зв'язковому вузлі, мають ті самі номери; нові деталі - від 101.

Після генерації скрипт перевіряє себе: експортує нетлист через kicad-cli
і порівнює його з таблицею EXPECTED (кожен вивід -> очікуване коло).

Запуск:  python scripts/gen_main_module_v2.py
Поза macOS шляхи до KiCad задають змінні KICAD_CLI і KICAD_SYMBOL_DIR.
"""
import json
import os
import re
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_comm_node_v2 as c  # noqa: E402

g = c.g
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "kicad", "main_module_v2"))
PROJECT = "main_module_v2"
LIB = g.LIB
mm = g.mm

# --- переналаштовуємо обидва модулі під цей проєкт (інакше вони писали б у свої теки)
for m in (g, c):
    m.OUT = OUT
    m.PROJECT = PROJECT
g.DATE = "2026-12-15"
g.REV = "A"
g.NS = uuid.UUID("a1c7e0d4-52b6-4b0e-8f7a-90d3c6e4f218")
g.ROOT_UUID = g.uid("root")
g._pwr_n[0] = 0
g._flg_n[0] = 0
g.ALL_SHEETS.clear()

RAILS = {"5V_MOD", "AVDD", "3V3", "VIN_PROT"}
c.RAILS = RAILS
g.RAILS.clear()
g.RAILS.update(RAILS)
c.TITLE_NOTE = "Основний модуль v2: 4 колеса, ESP32-S3, microSD, Bluetooth Long Range"

Sheet = c.Sheet
R, C, L, FB = c.R, c.C, c.L, c.FB
CP, SCH, TVS, LED, NPN = c.CP, c.SCH, c.TVS, c.LED, c.NPN
R0603, C0603, C0805, C1206, C1210 = c.R0603, c.C0603, c.C0805, c.C1206, c.C1210
SMA, SMC, SOT23, SOT23_6, SOT223 = c.SMA, c.SMC, c.SOT23, c.SOT23_6, c.SOT223
FB0603, FB0805, LED0603, ELEC10 = c.FB0603, c.FB0805, c.LED0603, c.ELEC10
PHX = c.PHX
# VSSOP-10 (TI DGS) = корпус 3 x 3 мм, крок 0,5 мм: те саме місце, що й MSOP-10
MSOP10 = "Package_SO:MSOP-10_3x3mm_P0.5mm"

g.PARTS.update({
    "ADS1118": ("C55347", "ADS1118IDGSR"),
    "SMCJ36CA": ("C438213", "SMCJ36CA"),               # двонапрямлений: стоїть до D1
    "100u/63V": ("C72481", "RVT1J101M1010"),
    "100k/200V": ("C17900", "1206W4F1003T5E"),
    "27k 1%": ("C22967", "0603WAF2702T5E"),
    "AO3401A": ("C15127", "AO3401A"),
    "150R (DNP)": ("C17917", "1206W4F1500T5E"),
    "2A T/125V": ("C142852", "0452002.MRL"),           # повільний Nano2, I²t 8,2 А²с: не перегоряє від заряду C40 + C42
    "USB-C": ("C2843970", "GT-USB-7051A"),             # вертикальний: штекер вставляють згори, висота 10,5 мм
})
R1206, FUSE_NANO2 = c.R1206, "Fuse:Fuse_Littelfuse-NANO2-451_453"
TVS_BI, PMOS = "Device:D_TVS", "Transistor_FET:AO3401A"
# Своє посадкове місце модуля: те саме, що в бібліотеці KiCad, але теплові отвори 0,3 мм замість 0,2 мм
FP_LIB = "TechBIT_main"
FP_S3 = f"{FP_LIB}:ESP32-S3-WROOM-1U"


def clamp(s, ref, at, up=True):
    """BAV199 на лінії `at`: надлишок струму йде в GND або 3V3, а не у вхід мікросхеми.

    up=True - символ над лінією, False - під нею.
    """
    x, y = at
    yc = y - 4 if up else y + 4
    s.sym(f"{LIB}:BAV199", ref, "BAV199", (x, yc), mirror=None if up else "x", fp=SOT23,
          ref_at=(0, -4.4 if up else 3.6), hide_value=True)
    assert s.P(ref, 3) == (x, y), (ref, s.P(ref, 3), (x, y))
    s.pwr("GND", s.P(ref, 1))
    s.pwr("3V3", s.P(ref, 2), 0 if up else 180)


def build_custom():
    c.build_custom()
    # символи, яких на цій платі немає
    for name in ("+24V_BUS", "A7670E", "BTT6050-1ERA", "TXU0204", "TCAN1042HV", "MCP9600"):
        g.CUSTOM.pop(name, None)


# =================================================================== POWER
def sheet_power():
    """Як у зв'язковому вузлі, але без понижувача модема (U9) і без ключа шини."""
    s = Sheet("power", "Живлення: 5V_MOD, 3V3, AVDD, VREF", 2)
    # ------------------------------------------------ вхід
    s.text("ВХІД 9-36 В: ЗАХИСТ І ФІЛЬТР", (20, 30), 2.2, True)
    s.text("Запобіжник F1 (2 А / 125 В, повільний, Nano2) на платі + 3 А у джгуті біля роз'єму фури.\n"
           "Повільний, бо заряд C40 + C42 під час підключення до 28-36 В дає до 0,43 А²с: швидкий на 0,23 А²с міг перегоріти.\n"
           "D2 двонапрямлений і стоїть одразу за F1, до D1: обмежує кидки обох полярностей до ~58 В.\n"
           "D1 - від переполюсовки; на ньому не більше 58 + 28 = 86 В зі 100 В. C40, C42 - на 63 В.", (20, 42))
    s.sym("Connector_Generic:Conn_01x03", "J10", "PWR_IN", (24, 60), mirror="y", fp=PHX(3))
    s.wire((28, 60), (32, 60), (32, 64))
    s.pwr("GND", (32, 64))
    s.wire((28, 58), (35, 58))
    s.lab("+24V_RAW", (29, 58))
    p = s.ser("Device:Fuse", "F1", "2A T/125V", FUSE_NANO2, (35, 58))
    s.wire(p, (58, 58))
    s.lab("+24V_IN", (p[0] + 1, 58))
    s.hang(TVS_BI, "D2", "SMCJ36CA", SMC, (50, 58))
    p = s.ser(SCH, "D1", "SS310", SMA, (58, 58), pin="2")                 # анод зліва
    s.wire(p, (108, 58))
    s.hang(CP, "C40", "100u/63V", ELEC10, (68, 58))
    s.hang(CP, "C42", "100u/63V", ELEC10, (79, 58))
    s.hang(C, "C41", "100n/100V", C0805, (89, 58))
    s.pwr("VIN_PROT", (97, 58))
    s.pwr("PWR_FLAG", (104, 58))
    # вхід запалення
    s.wire((28, 62), (36, 62), (36, 84), (40, 84))
    s.lab("KL15", (36.5, 84))
    p = s.ser(R, "R59", "100k/200V", R1206, (40, 84))
    s.sym(NPN, "Q4", "MMBT3904", (96, 84), fp=SOT23)
    s.wire(p, s.P("Q4", 1))
    s.lab("KL15_B", (66, 84))
    s.hang(R, "R67", "10k", R0603, (50, 84))
    s.hang(C, "C86", "100n", C0603, (58, 84))
    clamp(s, "D110", (80, 84))
    s.pwr("GND", s.P("Q4", 2))
    s.wire(s.P("Q4", 3), (98, 76))
    s.pull_up("R84", "10k", (98, 76))
    s.wire((98, 78), (104, 78))
    s.glab("KL15_N", (104, 78), 0, "output")
    s.text("KL15 - запалення (необов'язковий вхід). Поріг ~6,5 В.\n"
           "KL15_N = 0, коли запалення ввімкнене. R59 (1206) і D110 тримають\n"
           "від'ємні кидки: база Q4 не опускається нижче -0,7 В.\n"
           "На платі R67, C86, D110 і Q4 стоять біля J10.", (20, 102))

    # ------------------------------------------------ понижувач
    s.text("ПОНИЖУВАЧ: 5V_MOD (датчики, контролер, карта)", (120, 30), 2.2, True)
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
    out = c.buck(s, 164, 62, "U1", (156, 58),
                 dict(RT="R40", CB="C46", D="D3", L="L1", Lval="15u/3A",
                      Lfp="Inductor_SMD:L_Changjiang_FXL0630", RC="R43", CC="C47", CP="C48",
                      SW="SW_5V", COMP="COMP_5V", FB="FB_5V"))
    s.ncp("U1", 3)                                                         # EN: внутрішня підтяжка
    s.wire(out, (274, 62))
    c.fb_divider(s, 210, 62, "FB_5V", "R41", "51k 1%", "R42", "10k 1%")
    s.hang(C, "C4", "22u/10V", C1206, (222, 62))
    s.hang(C, "C5", "22u/10V", C1206, (232, 62))
    s.hang(C, "C49", "22u/10V", C1206, (242, 62))
    s.pwr("5V_MOD", (254, 62))
    s.pwr("PWR_FLAG", (264, 62))
    s.tp("TP1", "5V_MOD", (274, 62))

    # ------------------------------------------------ контроль живлення
    s.text("КОНТРОЛЬ ЖИВЛЕННЯ", (20, 110), 2.2, True)
    s.pwr("VIN_PROT", (24, 122))
    b = s.two(R, "R54", "1M", R0603, (24, 122), "1", "D")
    s.wire(b, (24, 134))
    s.hang(R, "R55", "27k 1%", R0603, (24, 134))
    s.sym(f"{LIB}:TLV6700", "U10", "TLV6700", (52, 134))
    assert s.P("U10", 3) == (44, 132)
    s.wire((24, 132), (44, 132))
    s.lab("PF_DIV", (25, 132))
    s.hang(C, "C59", "1n", C0603, (35, 132))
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
    s.pwr("VIN_PROT", (104, 122))
    b = s.two(R, "R57", "100k", R0603, (104, 122), "1", "D")
    s.wire(b, (104, 134))
    s.hang(R, "R58", "6.8k", R0603, (104, 134))
    s.wire((104, 132), (120, 132))
    s.hang(C, "C61", "100n", C0603, (113, 132))
    s.glab("VIN_SENSE", (120, 132), 0, "output")
    s.text("PFAIL_N = 0, коли вхід нижче ~15,2 В (поріг TLV6700 0,4 В): вище, ніж треба понижувачу, щоб у C40, C42\n"
           "лишився запас ~20 мДж. Живлення від 12 В на столі теж дає PFAIL_N = 0: прошивка звіряє з VIN_SENSE.\n"
           "VIN_SENSE = Vin * 0,064 (36 В -> 2,3 В).", (20, 154))

    # ------------------------------------------------ V_SYS і 3V3
    s.text("V_SYS І 3V3", (162, 110), 2.2, True)
    s.text("V_SYS = 5V_MOD або USB VBUS (через діоди). Від самого USB\n"
           "працюють контролер, карта, ADS1118; підсилювачі й АЦП вібрації - ні.\n"
           "C58, R53, D12 - місце під іоністор на V_SYS, до стабілізатора U2. Не запаюємо; якщо знадобиться -\n"
           "брати з ESR до 1 Ом (звичайний 5,5 В має до 30 Ом і не втримає контролер).\n"
           "R53 - саме 150 Ом 1206: поки іоністор порожній, на ньому ~0,15 Вт. Запас з'являється через ~5 хв.", (162, 124))
    s.pwr("5V_MOD", (162, 136))
    s.wire((162, 136), (168, 136))
    p = s.ser(SCH, "D4", "SS14", SMA, (168, 136), pin="2")
    s.wire(p, (212, 136))
    s.wire((164, 148), (168, 148))
    s.glab("VBUS", (164, 148), 180, "input")
    p = s.ser(SCH, "D11", "SS14", SMA, (168, 148), pin="2")
    s.wire(p, (178, 148), (178, 136))
    s.lab("V_SYS", (179, 136))
    s.hang(C, "C55", "22u/10V", C1206, (186, 136))
    s.hang(C, "C56", "100n", C0603, (196, 136))
    s.pwr("PWR_FLAG", (204, 136))
    s.sym("Regulator_Linear:TLV1117-33", "U2", "TLV1117LV33", (218, 136), fp=SOT223)
    assert s.P("U2", 3) == (212, 136)
    s.pwr("GND", s.P("U2", 1))
    s.wire(s.P("U2", 2), (254, 136))
    s.hang(C, "C9", "10u/10V", C0805, (230, 136))
    s.hang(C, "C57", "10u/10V", C0805, (239, 136))
    s.pwr("3V3", (248, 136))
    s.tp("TP4", "3V3", (254, 136))
    # місце під іоністор
    s.wire((280, 130), (292, 130))
    s.lab("V_SYS", (281, 130))
    b = s.two(R, "R53", "150R (DNP)", R1206, (280, 130), "1", "D", dnp=True,
              ref_at=(-4.2, -1.27), val_at=(-7.9, 1.27))
    b2 = s.two(SCH, "D12", "SS14", SMA, (292, 130), "1", "D", dnp=True)
    s.wire(b, b2)
    s.hang(CP, "C58", "1F/5.5V (DNP)", "Capacitor_THT:CP_Radial_D13.0mm_P5.00mm", (286, 136), dnp=True,
           ref_at=(-4.2, 2.0), val_at=(-9.5, 4.4))

    # ------------------------------------------------ AVDD і VREF
    y = 186
    s.text("АНАЛОГОВЕ ЖИВЛЕННЯ AVDD І ОПОРНА НАПРУГА VREF (спільні для обох вузлів вібрації)", (20, 170), 2.2, True)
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
    s.wire((146, 194), (152, 194), (152, 188))
    s.pwr("GND", (152, 194))
    s.pwr("PWR_FLAG", (152, 188))
    s.tp("TP5", "GND", (146, 194))
    return s


# ================================================================== WHEELS
# порядок на аркуші такий самий, як на платі
WHEELS = (("J2", "2L", "ВІСЬ 2, ЛІВЕ КОЛЕСО"), ("J4", "2R", "ВІСЬ 2, ПРАВЕ КОЛЕСО"),
          ("J1", "1L", "ВІСЬ 1, ЛІВЕ КОЛЕСО"), ("J3", "1R", "ВІСЬ 1, ПРАВЕ КОЛЕСО"))


def sheet_wheels():
    """Один клемник на колесо: датчик детонації і термопара разом."""
    s = Sheet("wheels", "Клемники коліс: по одному на колесо", 3)
    s.text("ОДИН КЛЕМНИК НА КОЛЕСО: ДАТЧИК ДЕТОНАЦІЇ І ТЕРМОПАРА", (20, 30), 2.2, True)
    for i, (ref, name, title) in enumerate(WHEELS):
        x, y = 40 + 110 * (i % 2), 66 + 56 * (i // 2)
        s.text(title, (x - 14, y - 14), 2, True)
        s.sym("Connector_Generic:Conn_01x05", ref, f"WHEEL_{name}", (x, y), mirror="y", fp=PHX(5))
        s.wire((x + 4, y - 4), (x + 26, y - 4))
        s.glab(f"KNOCK_{name}", (x + 26, y - 4), 0, "output")
        s.wire((x + 4, y - 2), (x + 18, y - 2), (x + 18, y))
        s.wire((x + 4, y), (x + 18, y), (x + 18, y + 12))
        s.pwr("GND", (x + 18, y + 12))
        s.wire((x + 4, y + 2), (x + 26, y + 2))
        s.glab(f"TC{name}_P", (x + 26, y + 2), 0, "output")
        s.wire((x + 4, y + 4), (x + 26, y + 4))
        s.glab(f"TC{name}_N", (x + 26, y + 4), 0, "output")
    s.text("Контакти однакові в усіх чотирьох клемниках:\n"
           "1 - датчик детонації, сигнал;  2 - датчик детонації, зворотний провід;  3 - екран кабелю датчика;\n"
           "4 - термопара K, плюс (хромель);  5 - термопара K, мінус (алюмель).", (20, 168), 1.6)
    s.text("На платі вони стоять так само, як тут: J2 і J1 ліворуч, J4 і J3 праворуч, по два з кожного боку.\n"
           "Усі чотири роз'єми однакові, тому кабелі треба підписати: 1L, 2L, 1R, 2R.\n"
           "Екран і зворотний провід датчика з'єднано із землею лише на платі.\n"
           "Провід термопари доводимо до клемника компенсаційним кабелем типу K: мідна вставка дасть похибку.",
           (20, 190), 1.6)
    return s


# ===================================================================== AFE
class AfeSheet(Sheet):
    """Аркуш вібрації осьового вузла, перейменований під вісь `axle`.

    Схему й номінали малює g.sheet_afe(), тут міняються лише імена: кола L/R -> 1L/1R або 2L/2R,
    позначення деталей другої осі -> +100, дані АЦП другої осі -> I2S2_DIN.
    """
    axle = 1

    def __init__(self, _key, _title, _page):
        a = self.axle
        super().__init__(f"afe{a}", f"Вібрація, вісь {a}: MCP6022 і АЦП PCM1808", 3 + a)

    def _ref(self, ref):
        if self.axle == 1 or ref.startswith("#"):
            return ref
        head, num = re.fullmatch(r"([A-Z]+)(\d+)", ref).groups()
        return f"{head}{int(num) + 100}"

    def _net(self, name):
        m = re.fullmatch(r"(KNOCK_|INN_|INP_|AMP_|ADC_IN)([LR])", name)
        return f"{m.group(1)}{self.axle}{m.group(2)}" if m else name

    # Клемник датчика в осьовому вузлі стоїть на аркуші вібрації. Тут клемники спільні для колеса
    # (аркуш wheels), тому сам клемник і його земляні виводи пропускаємо, а сигнал беремо з мітки.
    NO_WIRE = {((28, y), (36, y)) for y in (62, 148)} | {((28, y), (31, y)) for y in (64, 150)}
    NO_GND = {(36, 62), (36, 148), (31, 64), (31, 150)}

    def wire(self, *pts):
        if pts not in self.NO_WIRE:
            super().wire(*pts)

    def pwr(self, name, at, rot=0):
        if name != "GND" or tuple(at) not in self.NO_GND:
            super().pwr(name, at, rot)

    def sym(self, lib_id, ref, value, *args, **kw):
        if ref in ("J1", "J3"):
            x, y = args[0]
            super().glab(self._net(value), (x + 4, y - 2), 180, "input")
            return
        super().sym(lib_id, self._ref(ref), self._net(value), *args, **kw)

    def P(self, ref, num):
        return super().P(self._ref(ref), num)

    def lab(self, name, at, ang=0):
        if not name.startswith("KNOCK_"):
            super().lab(self._net(name), at, ang)

    def glab(self, name, at, ang=0, shape="passive"):
        if self.axle == 2 and name == "I2S_DIN":
            name = "I2S2_DIN"
        super().glab(name, at, ang, shape)

    def text(self, s, at, size=1.27, bold=False):
        for old, new in (("ЛІВИЙ КАНАЛ", f"ВІСЬ {self.axle}, ЛІВЕ КОЛЕСО"),
                         ("ПРАВИЙ КАНАЛ", f"ВІСЬ {self.axle}, ПРАВЕ КОЛЕСО"),
                         ("GPIO3 (DIAG_1K)", "GPIO6 (DIAG_1K)"), ("ESP32-C3", "ESP32-S3"),
                         ("R22-R24 на платі ставимо біля Super Mini, R25 - біля PCM1808.",
                          "R22-R25 на платі стоять біля PCM1808: такти спільні для двох АЦП.")):
            s = s.replace(old, new)
        s = re.sub(r"\b[RCDU]\d+\b", lambda m: self._ref(m.group(0)), s)
        super().text(s, at, size, bold)


def sheet_afe(axle):
    AfeSheet.axle = axle
    keep = g.Sheet
    g.Sheet = AfeSheet
    try:
        s = g.sheet_afe()
    finally:
        g.Sheet = keep
    s.axle = axle
    if axle == 1:
        # VREF приходить здалека, з аркуша power: ще один конденсатор біля цього підсилювача
        s.wire((204, 180), (214, 180))
        s.glab("VREF", (204, 180), 180, "input")
        s.hang(C, "C148", "1u", C0603, (214, 180))
        s.text("C148 ставимо біля R13 і R19.", (200, 196))
    else:
        s.text("Такти MCLK, BCK і LRCK спільні з АЦП першої осі: обидва АЦП міряють синхронно.\n"
               "Дані йдуть окремою лінією I2S2_DIN у другий контролер I2S.", (200, 150))
    return s


# ==================================================================== TEMP
def tc_channel(s, Y, name, r):
    """Одна термопара: мітки з аркуша wheels -> бусини -> зміщення -> RC-фільтр. Повертає точки P і N."""
    yp, yn = Y - 6, Y + 6
    s.wire((36, yp), (42, yp))
    s.glab(f"TC{name}_P", (36, yp), 180, "input")
    s.wire((36, yn), (42, yn))
    s.glab(f"TC{name}_N", (36, yn), 180, "input")
    p = s.ser(FB, r["FBp"], "600R", FB0603, (42, yp))
    s.wire(p, (72, yp))
    p = s.ser(FB, r["FBn"], "600R", FB0603, (42, yn))
    s.wire(p, (72, yn))
    t = s.two(R, r["Rup"], "1M", R0603, (54, yp), "2", "U")
    s.pwr("3V3", t)
    s.hang(R, r["Rdp"], "2M", R0603, (62, yp))
    s.hang(R, r["Rdn"], "2M", R0603, (66, yn))
    p = s.ser(R, r["Rp"], "1k", R0603, (72, yp))
    s.wire(p, (128, yp))
    p = s.ser(R, r["Rn"], "1k", R0603, (72, yn))
    s.wire(p, (128, yn))
    # диференційний конденсатор і два синфазні на землю
    s.wire((88, yp), (88, Y - 3))
    b = s.two(C, r["Cd"], "1u", C0603, (88, Y - 3), "1", "D")
    s.wire(b, (88, yn))
    s.hang(C, r["Ccp"], "100n", C0603, (101, yp))
    s.hang(C, r["Ccn"], "100n", C0603, (101, yn))
    s.lab(f"TC{name}_PB", (79, yp))
    s.lab(f"TC{name}_NB", (79, yn))
    clamp(s, r["Dp"], (120, yp))
    clamp(s, r["Dn"], (120, yn), up=False)
    return (128, yp), (128, yn)


def ads1118(s, Y, side, u, cap, first, second):
    """АЦП двох термопар одного боку плати. first/second: точки P і N двох каналів."""
    s.sym("Analog_ADC:ADS1118IDGS", u, "ADS1118", (160, Y), fp=MSOP10)
    (p1, n1), (p2, n2) = first, second
    for (x, y), pin, bend in ((p1, 4, 144), (n1, 5, 138), (p2, 6, 138), (n2, 7, 144)):
        px, py = s.P(u, pin)
        s.wire((x, y), (bend, y), (bend, py), (px, py))
    x, y = s.P(u, 8)
    s.wire((x, y), (x, y - 12))
    s.pwr("3V3", (x, y - 12))
    s.wire((x, y - 10), (x + 14, y - 10))
    s.hang(C, cap, "100n", C0603, (x + 14, y - 10))
    s.pwr("GND", s.P(u, 3))
    s.stub(u, 1, "R", "SCK_T", n=14)
    s.stub(u, 10, "R", "MOSI_T", n=14)
    s.stub(u, 9, "R", f"DOUT_{side}", n=14)
    s.stub(u, 2, "R", n=6, glob=f"SPI_CS_{side}", shape="input")


def sheet_temp():
    s = Sheet("temp", "Температура: 4 термопари K і два ADS1118", 6)
    s.text("ЛІВИЙ БІК: U106. AIN0/1 = колесо 2L, AIN2/3 = колесо 1L", (20, 30), 2.2, True)
    # верхня пара входів - верхній клемник свого боку, нижня - нижній: так доріжки на платі не перехрещуються
    a = tc_channel(s, 52, "2L", dict(FBp="FB103", FBn="FB104", Rup="R132", Rdp="R133", Rdn="R134",
                                     Rp="R126", Rn="R127", Cd="C138", Ccp="C142", Ccn="C143",
                                     Dp="D111", Dn="D112"))
    b = tc_channel(s, 88, "1L", dict(FBp="FB3", FBn="FB4", Rup="R32", Rdp="R33", Rdn="R34",
                                     Rp="R26", Rn="R27", Cd="C38", Ccp="C140", Ccn="C141",
                                     Dp="D113", Dn="D114"))
    ads1118(s, 70, "L", "U106", "C34", a, b)
    s.text("ПРАВИЙ БІК: U108. AIN0/1 = колесо 1R, AIN2/3 = колесо 2R", (20, 116), 2.2, True)
    a = tc_channel(s, 138, "1R", dict(FBp="FB5", FBn="FB6", Rup="R35", Rdp="R36", Rdn="R37",
                                      Rp="R28", Rn="R29", Cd="C39", Ccp="C144", Ccn="C145",
                                     Dp="D115", Dn="D116"))
    b = tc_channel(s, 174, "2R", dict(FBp="FB105", FBn="FB106", Rup="R135", Rdp="R136", Rdn="R137",
                                      Rp="R128", Rn="R129", Cd="C139", Ccp="C146", Ccn="C147",
                                     Dp="D117", Dn="D118"))
    ads1118(s, 156, "R", "U108", "C35", a, b)

    s.text("SPI: ДЕМПФУВАННЯ", (214, 30), 2.2, True)
    for i, (ref, left, right, out) in enumerate((("R140", "SPI_SCK", "SCK_T", False),
                                                 ("R141", "SPI_MOSI", "MOSI_T", False),
                                                 ("R142", "DOUT_L", "SPI_MISO", True),
                                                 ("R143", "DOUT_R", "SPI_MISO", True))):
        y = 42 + 12 * i
        s.wire((230, y), (242, y))
        if out:
            s.lab(left, (230, y))
        else:
            s.glab(left, (230, y), 180, "input")
        p = s.ser(R, ref, "33R", R0603, (242, y))
        s.wire(p, (262, y))
        if out:
            s.glab(right, (262, y), 0, "output")
        else:
            s.lab(right, (262, y), 180)
    s.text("ПІДТЯЖКИ CS", (214, 94), 2.2, True)
    for ref, x, net in (("R144", 226, "SPI_CS_L"), ("R145", 246, "SPI_CS_R")):
        s.pull_up(ref, "10k", (x, 112))
        s.wire((x, 112), (x, 118))
        s.glab(net, (x, 118), 270, "input")
    s.tp("TP111", "SCK_T", (290, 42))
    s.wire((290, 42), (290, 46))
    s.lab("SCK_T", (290, 46))
    s.text("ADS1118: 16 біт, шкала +-0,256 В, 7,8125 мкВ на одиницю (~0,2 °C для термопари K).\n"
           "SPI режим 1 (CPOL = 0, CPHA = 1). Обидва АЦП на одній шині, у кожного свій CS.\n"
           "R144/R145 тримають обидва АЦП вимкненими, поки контролер стартує.\n"
           "R140/R141 ставимо біля контролера, R142/R143 - біля своїх АЦП.", (200, 144))
    s.text("Холодний спай АЦП міряє власною температурою (+-0,5 °C при 0...70 °C, +-1 °C при -40...125 °C).\n"
           "Тому кожен ADS1118 стоїть посередині між двома клемниками свого боку плати, подалі від понижувача.\n"
           "Лінеаризацію термопари K і поправку на холодний спай рахує прошивка.", (200, 160))
    s.text("Вхідне коло за даташитом ADS1118 (рис. 50): 1 мкФ між входами і по 100 нФ на землю.\n"
           "Послідовно 2 x 1 кОм (верхня межа, яку радить TI) і феритові бусини. Похибка шкали -0,28 %: поправка в прошивці.\n"
           "D111-D118 (BAV199) і 1 кОм захищають входи: +24 В на дроті термопари дає ~20 мА замість 200 мА.\n"
           "Зміщення 1 МОм / 2 МОм / 2 МОм задає ~1,65 В на обох входах. Струм через термопару ~0,8 мкА.\n"
           "Обрив термопари: різниця входів ~0,46 В, АЦП показує повну шкалу.\n"
           "Спай термопари обов'язково ізольований від шайби (> 10 МОм).", (200, 180))
    return s


# ===================================================================== MCU
S3 = c.S3
# ім'я виводу модуля -> (коло, форма глобальної мітки); None = не підключено
S3_NETS = {
    "IO1": ("VIN_SENSE", "input"), "IO2": None, "IO3": None,
    "IO4": ("I2S2_BCK", "input"), "IO5": ("I2S2_LRCK", "input"), "IO6": ("DIAG_1K", "output"),
    "IO7": ("PFAIL_N", "input"), "IO8": ("I2S2_DIN", "input"), "IO9": None,
    "IO10": ("SPI_CS_L", "output"), "IO11": ("SPI_MOSI", "output"), "IO12": ("SPI_SCK", "output"),
    "IO13": ("SPI_MISO", "input"), "IO14": ("SPI_CS_R", "output"),
    "IO15": ("I2S_MCLK", "output"), "IO16": ("I2S_BCK", "output"), "IO17": ("I2S_LRCK", "output"),
    "IO18": ("I2S_DIN", "input"), "IO21": ("KL15_N", "input"),
    "IO35": None, "IO36": None, "IO37": None,
    "IO38": ("SD_CLK", "output"), "IO39": ("SD_CMD", "bidirectional"), "IO40": ("SD_D0", "bidirectional"),
    "IO41": None, "IO42": None, "IO45": None, "IO46": None, "IO47": ("SD_PWR_N", "output"),
    "IO48": ("LED_STAT", "output"),
    "RXD0": None,
}


def sheet_mcu():
    s = Sheet("mcu", "Контролер ESP32-S3 і USB", 7)
    s.text("КОНТРОЛЕР ESP32-S3-WROOM-1U-N16R8", (112, 30), 2.2, True)
    s.text("Антена 2,4 ГГц (Long Range до пристрою в кабіні) - через роз'єм u.FL на самому модулі.", (112, 36))
    s.sym(S3, "U7", "ESP32-S3-WROOM-1U-N16R8", (160, 100), fp=FP_S3)
    num = c.pin_by_name(S3)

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
    e = s.stub("U7", num["TXD0"], side("TXD0"), "CONSOLE_TX", n=16)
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
           "GPIO21 - вхід запалення KL15_N (може будити зі сну). GPIO43 (TXD0) - консоль на тест-паді TP15.\n"
           "GPIO47 - живлення карти: 0 = увімкнено. Без команди контролера карта знеструмлена.\n"
           "GPIO10-14 - SPI двох ADS1118. VIN_SENSE сидить на АЦП1 (АЦП2 не працює, поки ввімкнене радіо).\n"
           "Вільні: GPIO2, 9, 41, 42, 44.", (112, 152))

    # ---------------- EN і BOOT
    s.text("СКИДАННЯ І РЕЖИМ ПРОШИВКИ", (20, 30), 2.2, True)
    for ref_r, ref_sw, ref_c, name, y in (("R61", "SW1", "C64", "EN", 56), ("R62", "SW2", None, "BOOT", 86)):
        s.pull_up(ref_r, "10k", (36, y))
        s.wire((36, y), (56, y))
        s.lab(name, (42, y))
        s.sym("Switch:SW_Push", ref_sw, "RESET" if name == "EN" else "BOOT", (60, y), fp=c.SW_FP)
        s.wire((64, y), (70, y), (70, y + 4))
        s.pwr("GND", (70, y + 4))
        if ref_c:
            s.hang(C, ref_c, "1u", C0603, (48, y))

    # ---------------- USB-C
    s.text("USB-C: ПРОШИВКА І КОНСОЛЬ", (20, 110), 2.2, True)
    s.sym("Connector:USB_C_Receptacle_USB2.0_16P", "J11", "USB-C", (40, 146),
          fp="Connector_USB:USB_C_Receptacle_G-Switch_GT-USB-7051x")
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

    # ---------------- такти для другого контролера I2S
    s.text("ТАКТИ ДРУГОГО КОНТРОЛЕРА I2S", (224, 30), 2.2, True)
    for ref, y, a, b in (("R146", 44, "I2S_BCK", "I2S2_BCK"), ("R147", 56, "I2S_LRCK", "I2S2_LRCK")):
        s.wire((244, y), (250, y))
        s.glab(a, (244, y), 180, "input")
        p = s.ser(R, ref, "0R", R0603, (250, y))
        s.wire(p, (262, y))
        s.glab(b, (262, y), 0, "output")
    s.text("PCM1808 віддає лише два канали, тому другий АЦП читає другий контролер I2S.\n"
           "Перший контролер (ведучий) дає такти обом АЦП, другий працює веденим\n"
           "і бере ті самі такти через R146, R147 на GPIO4 і GPIO5.\n"
           "GPIO4 і GPIO5 - лише входи. Якщо прошивка з'єднає такти всередині S3\n"
           "(матриця GPIO), R146 і R147 можна не запаювати.", (224, 82))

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
    s.text("D13 - стан (керує контролер), D14 - живлення 3V3.", (224, 146))

    # ---------------- тест-пади й кріплення
    s.text("ТЕСТ-ПАДИ: I2S, SPI, PFAIL", (224, 160), 2.2, True)
    for i, (ref, net) in enumerate((("TP8", "I2S_BCK"), ("TP9", "I2S_LRCK"), ("TP10", "I2S_DIN"),
                                    ("TP110", "I2S2_DIN"), ("TP112", "SPI_MISO"),
                                    ("TP24", "PFAIL_N"))):
        x, y = 230 + 24 * (i % 4), 174 + 14 * (i // 4)
        s.tp(ref, net, (x, y))
        s.wire((x, y), (x + 4, y))
        s.glab(net, (x + 4, y), 0, "passive")
    s.text("КРІПЛЕННЯ ПЛАТИ: 4 отвори M3", (120, 176), 2.2, True)
    for i in range(4):
        s.sym("Mechanical:MountingHole", f"H{i + 1}", "M3", (126 + 12 * i, 190),
              fp="MountingHole:MountingHole_3.2mm_M3")
    return s


# ====================================================================== SD
def sheet_sd():
    """Як у зв'язковому вузлі, але карта й підтяжки живляться через ключ Q101."""
    s = Sheet("sd", "Карта microSD", 8)
    s.text("КАРТА microSD: SDMMC, 1 біт", (170, 30), 2.2, True)
    s.sym("Connector:Micro_SD_Card", "J12", "47219-2001", (250, 80), fp=c.FP_SD)
    for pin, net in ((1, "SD_D2"), (2, "SD_D3"), (5, "SD_CLK_R"), (8, "SD_D1")):
        s.stub("J12", pin, "L", net, n=10)
    s.stub("J12", 3, "L", n=10, glob="SD_CMD", shape="bidirectional")
    s.stub("J12", 7, "L", n=10, glob="SD_D0", shape="bidirectional")
    x, y = s.P("J12", 4)
    s.wire((x, y), (x - 30, y), (x - 30, 66), (x - 58, 66))
    s.lab("SD_VDD", (x - 58, 66))
    s.hang(C, "C68", "10u/10V", C0805, (x - 38, 66))
    s.hang(C, "C69", "100n", C0603, (x - 46, 66))
    x, y = s.P("J12", 6)
    s.wire((x, y), (x - 26, y), (x - 26, 100))
    s.pwr("GND", (x - 26, 100))
    x, y = s.P("J12", "SH")
    s.wire((x, y), (x + 4, y), (x + 4, y + 4))
    s.pwr("GND", (x + 4, y + 4))
    # підтяжки
    s.lab("SD_VDD", (180, 128))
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
           "Режим SDMMC 1 біт: CLK = GPIO38, CMD = GPIO39, D0 = GPIO40. R68 ставимо біля контролера.\n"
           "Слот стоїть на верхньому боці плати, C68 і C69 - поруч із ним.", (170, 166))
    # ключ живлення карти
    s.text("КЛЮЧ ЖИВЛЕННЯ КАРТИ", (30, 30), 2.2, True)
    s.sym(PMOS, "Q101", "AO3401A", (90, 70), mirror="x", fp=SOT23)           # витік угорі
    x, y = s.P("Q101", 2)
    s.wire((x, y), (x, y - 12))
    s.pwr("3V3", (x, y - 12))
    gx, gy = s.P("Q101", 1)
    s.wire((gx, gy), (60, gy))
    s.wire((x, y - 8), (66, y - 8))
    b = s.two(R, "R148", "100k", R0603, (66, y - 8), "1", "D")
    s.wire(b, (66, gy))
    b = s.two(C, "C149", "1u", C0603, (76, y - 8), "1", "D")
    s.wire(b, (76, gy))
    s.lab("SD_GATE", (77, gy))
    p = s.two(R, "R149", "10k", R0603, (60, gy), "2", "L")
    s.wire(p, (48, gy))
    s.glab("SD_PWR_N", (48, gy), 180, "input")
    x, y = s.P("Q101", 3)
    s.wire((x, y), (x, y + 6), (x + 20, y + 6))
    s.lab("SD_VDD", (x + 20, y + 6), 180)
    s.pwr("PWR_FLAG", (x + 13, y + 6))
    s.hang(R, "R150", "10k", R0603, (x + 6, y + 6))
    s.text("SD_PWR_N = 0 вмикає карту. Без команди контролера ключ закритий (R148).\n"
           "R149 і C149 вмикають карту плавно, щоб заряд C68 не просадив 3V3: фронт ~0,5 мс, до ~0,15 А\n"
           "(розрахунок; зі 100 нФ було б ~0,08 мс і ~0,7 А). На першій платі глянути 3V3 осцилографом.\n"
           "Якщо карта зависла: CLK, CMD, D0 у низький рівень, SD_PWR_N = 1 на 1 с (R150 розряджає C68),\n"
           "тоді SD_PWR_N = 0. Після вмикання чекати 10 мс, потім ініціалізація: ключ відкривається за 2-6 мс.", (30, 99))
    return s


# ==================================================================== ROOT
def write_root(sheets):
    root = Sheet("root", "TechBIT - основний модуль v2 (4 колеса)", 1)
    g.ALL_SHEETS.remove(root)
    root.text("TechBIT - ОСНОВНИЙ МОДУЛЬ v2, 4 КОЛЕСА (плата з ESP32-S3)", (20, 28), 4, True)
    root.text("Один модуль на машину: стоїть на рамі між двома осями, сам міряє вібрацію і температуру\n"
              "чотирьох коліс, рахує тривоги й пише все на карту microSD.\n"
              "Дані йдуть по Bluetooth Long Range у пристрій у кабіні; LTE є лише там.", (20, 46), 1.8)
    pos = [(20, 60), (96, 60), (172, 60), (248, 60), (20, 116), (96, 116), (172, 116)]
    descr = {
        "power": "Вхід 9-36 В, захист,\nTPS54360B -> 5V_MOD,\n3V3, AVDD, VREF,\nPFAIL_N, VIN_SENSE, KL15",
        "wheels": "4 клемники по 5 контактів:\nколеса 1L, 2L, 1R, 2R;\nдатчик детонації + термопара",
        "afe1": "KNOCK_1L / KNOCK_1R,\nMCP6022 (заряд),\nPCM1808 (I2S),\nдіагностика обриву",
        "afe2": "KNOCK_2L / KNOCK_2R,\nMCP6022 (заряд),\nPCM1808 (I2S2),\nдіагностика обриву",
        "temp": "TC1L / TC2L -> ADS1118,\nTC1R / TC2R -> ADS1118,\nфільтр і зміщення (SPI)",
        "mcu": "ESP32-S3-WROOM-1U,\nUSB-C, кнопки,\nсвітлодіоди",
        "sd": "карта microSD (SDMMC, 1 біт),\nслот із кришкою,\nключ живлення карти",
    }
    boxes = []
    for sh, (x, y) in zip(sheets, pos):
        w, h = 62, 40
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
    root.text("Клемники: один на колесо. Перша цифра - вісь, літера - бік машини: WHEEL_1L - вісь 1, ліве колесо.\n"
              "Позначення деталей: до 100 - ті самі номери, що у зв'язковому вузлі ревізії B; від 101 - нові.", (20, 176), 1.6)
    root.text("Кола між аркушами (глобальні мітки):\n"
              "живлення: VIN_PROT, 5V_MOD, 3V3, AVDD, VREF, VBUS, GND; контроль: PFAIL_N, VIN_SENSE, KL15_N\n"
              "АЦП вібрації: I2S_MCLK, I2S_BCK, I2S_LRCK (спільні), I2S_DIN (вісь 1), I2S2_DIN (вісь 2), DIAG_1K\n"
              "датчики: KNOCK_1L...KNOCK_2R, TC1L_P/N...TC2R_P/N\n"
              "термопари: SPI_SCK, SPI_MOSI, SPI_MISO, SPI_CS_L, SPI_CS_R; карта: SD_CLK, SD_CMD, SD_D0, SD_PWR_N",
              (20, 196), 1.6)
    root.text("Специфікація: docs/comm-node-v2-spec.md, п. 19. Генератор: scripts/gen_main_module_v2.py.\n"
              "Схему не правити руками: зміни вносити в генератор і запускати його знову.", (20, 212), 1.6)
    root.write(extra_items=boxes, root=True)


# ====================================================== очікуваний нетлист
# Таблицю складено від руки за задумом схеми, а не з виводу генератора: це незалежна перевірка.
# Виводи ESP32-S3-WROOM-1U: GPIO4 = 4, 5 = 5, 6 = 6, 7 = 7, 15...18 = 8...11, 8 = 12, 10...14 = 18...22.
# ADS1118 (VSSOP-10, даташит SBAS457F, розділ 6): 1 SCLK, 2 CS, 3 GND, 4...7 AIN0...AIN3, 8 VDD, 9 DOUT, 10 DIN.
EXPECTED = """
+24V_RAW: J10.1 F1.1
+24V_IN: F1.2 D1.2 D2.1
VIN_PROT: D1.1 C40.1 C42.1 C41.1 FB1.1 R54.1 R57.1
VIN_F: FB1.2 C1.1 C2.1 TP14.1 U1.2
RT_5V: U1.4 R40.1
BOOT_5V: U1.1 C46.1
SW_5V: U1.8 C46.2 D3.1 L1.1
COMP_5V: U1.6 R43.1 C48.1
COMP_5V_Z: R43.2 C47.1
FB_5V: U1.5 R41.2 R42.1
5V_MOD: L1.2 R41.1 C4.1 C5.1 C49.1 TP1.1 D4.2 FB2.1
V_SYS: D4.1 D11.1 C55.1 C56.1 U2.3 R53.1 D12.1
3V3: U2.2 C9.1 C57.1 TP4.1 U10.5 C60.1 R56.1 R84.1 U5.4 C30.1 C31.1 U105.4 C130.1 C131.1 U106.8 C34.1 U108.8 C35.1 R32.1 R132.1 R35.1 R135.1 R144.1 R145.1 U7.2 C62.1 C63.1 R61.1 R62.1 R66.1 D110.2 D111.2 D112.2 D113.2 D114.2 D115.2 D116.2 D117.2 D118.2 Q101.2 R148.1 C149.1
SD_VDD: Q101.3 R150.1 J12.4 C68.1 C69.1 R69.1 R70.1 R71.1 R72.1 R73.1
SD_GATE: Q101.1 R148.2 C149.2 R149.2
SD_PWR_N: R149.1 U7.24
SCAP: R53.2 D12.2 C58.1
AVDD: FB2.2 C13.1 C14.1 R9.1 TP2.1 D8.2 D9.2 U4.8 C17.1 C18.1 U5.3 C28.1 C29.1 D108.2 D109.2 U104.8 C117.1 C118.1 U105.3 C128.1 C129.1
VREF: R9.2 R10.1 C15.1 C16.1 TP3.1 R13.2 R19.2 R113.2 R119.2 C148.1
PF_DIV: R54.2 R55.1 C59.1 U10.3
PFAIL_N: U10.1 R56.2 U7.7 TP24.1
VIN_SENSE: R57.2 R58.1 C61.1 U7.39
KL15: J10.3 R59.1
KL15_B: R59.2 R67.1 C86.1 Q4.1 D110.3
KL15_N: Q4.3 R84.2 U7.23
GND: J10.2 D2.2 C40.2 C42.2 C41.2 C1.2 C2.2 R40.2 U1.7 U1.9 D3.2 C47.2 C48.2 R42.2 C4.2 C5.2 C49.2 C55.2 C56.2 U2.1 C9.2 C57.2 C58.2 C13.2 C14.2 R10.2 C15.2 C16.2 TP5.1 R55.2 C59.2 U10.2 U10.4 C60.2 R58.2 C61.2 R67.2 C86.2 Q4.2 J1.2 J1.3 J2.2 J2.3 J3.2 J3.3 J4.2 J4.3 D6.2 D7.2 D8.1 D9.1 U4.4 C17.2 C18.2 C21.2 C26.2 U5.2 U5.5 U5.10 U5.11 U5.12 C28.2 C29.2 C30.2 C31.2 C32.2 C33.2 D106.2 D107.2 D108.1 D109.1 U104.4 C117.2 C118.2 C121.2 C126.2 U105.2 U105.5 U105.10 U105.11 U105.12 C128.2 C129.2 C130.2 C131.2 C132.2 C133.2 C148.2 R33.2 R34.2 C140.2 C141.2 R133.2 R134.2 C142.2 C143.2 U106.3 C34.2 R36.2 R37.2 C144.2 C145.2 R136.2 R137.2 C146.2 C147.2 U108.3 C35.2 U7.1 U7.40 U7.41 C62.2 C63.2 SW1.2 SW2.2 C64.2 J11.A1 J11.A12 J11.B1 J11.B12 J11.SH R63.2 R64.2 U12.2 D13.1 D14.1 J12.6 J12.SH C68.2 C69.2 R150.2 D110.1 D111.1 D112.1 D113.1 D114.1 D115.1 D116.1 D117.1 D118.1
KNOCK_1L: J1.1 D6.1 R11.1
K1L_A: R11.2 C19.1
INN_1L: C19.2 D8.3 U4.2 R12.1 C20.1
INP_1L: U4.3 R13.1 R14.1
AMP_1L: U4.1 R12.2 C20.2 R15.1 TP6.1
FLT_1L: R15.2 C21.1 C22.1
ADC_IN1L: C22.2 U5.13
KNOCK_1R: J3.1 D7.1 R17.1
K1R_A: R17.2 C24.1
INN_1R: C24.2 D9.3 U4.6 R18.1 C25.1
INP_1R: U4.5 R19.1 R20.1
AMP_1R: U4.7 R18.2 C25.2 R21.1 TP7.1
FLT_1R: R21.2 C26.1 C27.1
ADC_IN1R: C27.2 U5.14
KNOCK_2L: J2.1 D106.1 R111.1
K2L_A: R111.2 C119.1
INN_2L: C119.2 D108.3 U104.2 R112.1 C120.1
INP_2L: U104.3 R113.1 R114.1
AMP_2L: U104.1 R112.2 C120.2 R115.1 TP106.1
FLT_2L: R115.2 C121.1 C122.1
ADC_IN2L: C122.2 U105.13
KNOCK_2R: J4.1 D107.1 R117.1
K2R_A: R117.2 C124.1
INN_2R: C124.2 D109.3 U104.6 R118.1 C125.1
INP_2R: U104.5 R119.1 R120.1
AMP_2R: U104.7 R118.2 C125.2 R121.1 TP107.1
FLT_2R: R121.2 C126.1 C127.1
ADC_IN2R: C127.2 U105.14
DIAG_1K: R14.2 R20.2 R114.2 R120.2 U7.6
ADC_VREF1: U5.1 C32.1 C33.1
ADC_VREF2: U105.1 C132.1 C133.1
SCKI_1: U5.6 R22.1
BCK_1: U5.8 R23.1
LRCK_1: U5.7 R24.1
DOUT_1: U5.9 R25.1
SCKI_2: U105.6 R122.1
BCK_2: U105.8 R123.1
LRCK_2: U105.7 R124.1
DOUT_2: U105.9 R125.1
I2S_MCLK: R22.2 R122.2 U7.8
I2S_BCK: R23.2 R123.2 R146.1 U7.9 TP8.1
I2S_LRCK: R24.2 R124.2 R147.1 U7.10 TP9.1
I2S_DIN: R25.2 U7.11 TP10.1
I2S2_DIN: R125.2 U7.12 TP110.1
I2S2_BCK: R146.2 U7.4
I2S2_LRCK: R147.2 U7.5
TC1L_P: J1.4 FB3.1
TC1L_N: J1.5 FB4.1
TC1L_PA: FB3.2 R32.2 R33.1 R26.1
TC1L_NA: FB4.2 R34.1 R27.1
TC1L_PB: R26.2 C38.1 C140.1 U106.6 D113.3
TC1L_NB: R27.2 C38.2 C141.1 U106.7 D114.3
TC2L_P: J2.4 FB103.1
TC2L_N: J2.5 FB104.1
TC2L_PA: FB103.2 R132.2 R133.1 R126.1
TC2L_NA: FB104.2 R134.1 R127.1
TC2L_PB: R126.2 C138.1 C142.1 U106.4 D111.3
TC2L_NB: R127.2 C138.2 C143.1 U106.5 D112.3
TC1R_P: J3.4 FB5.1
TC1R_N: J3.5 FB6.1
TC1R_PA: FB5.2 R35.2 R36.1 R28.1
TC1R_NA: FB6.2 R37.1 R29.1
TC1R_PB: R28.2 C39.1 C144.1 U108.4 D115.3
TC1R_NB: R29.2 C39.2 C145.1 U108.5 D116.3
TC2R_P: J4.4 FB105.1
TC2R_N: J4.5 FB106.1
TC2R_PA: FB105.2 R135.2 R136.1 R128.1
TC2R_NA: FB106.2 R137.1 R129.1
TC2R_PB: R128.2 C139.1 C146.1 U108.6 D117.3
TC2R_NB: R129.2 C139.2 C147.1 U108.7 D118.3
SPI_SCK: U7.20 R140.1
SPI_MOSI: U7.19 R141.1
SPI_MISO: U7.21 R142.2 R143.2 TP112.1
SPI_CS_L: U7.18 R144.2 U106.2
SPI_CS_R: U7.22 R145.2 U108.2
SCK_T: R140.2 U106.1 U108.1 TP111.1
MOSI_T: R141.2 U106.10 U108.10
DOUT_L: U106.9 R142.1
DOUT_R: U108.9 R143.1
EN: U7.3 R61.2 C64.1 SW1.1
BOOT: U7.27 R62.2 SW2.1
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
SD_CLK: U7.31 R68.1
SD_CLK_R: R68.2 J12.5
SD_CMD: U7.32 J12.3 R69.2
SD_D0: U7.33 J12.7 R70.2
SD_D1: J12.8 R71.2
SD_D2: J12.1 R72.2
SD_D3: J12.2 R73.2
"""
EXPECTED_NC = ("U1.3 U10.6 J11.A8 J11.B8 "
               "U7.15 U7.16 U7.26 U7.28 U7.29 U7.30 "            # GPIO3, 46, 45, 35...37
               "U7.17 U7.34 U7.35 U7.36 U7.38").split()          # вільні: GPIO9, 41, 42, 44, 2


def verify():
    g.EXPECTED = EXPECTED
    g.EXPECTED_NC = EXPECTED_NC
    return g.verify()


def write_footprints():
    """ESP32-S3-WROOM-1U з бібліотеки KiCad, 12 теплових отворів 0,2 -> 0,3 мм (площадка 0,6 мм та сама)."""
    base = os.environ.get("KICAD_FOOTPRINT_DIR",
                          "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")
    name = FP_S3.split(":")[1]
    with open(os.path.join(base, "RF_Module.pretty", name + ".kicad_mod"), encoding="utf-8") as f:
        text = f.read()
    if text.count("(drill 0.2)") != 12:
        raise SystemExit("ESP32-S3-WROOM-1U у бібліотеці KiCad змінився: перевірити теплові отвори")
    lib = os.path.join(OUT, FP_LIB + ".pretty")
    os.makedirs(lib, exist_ok=True)
    text = text.replace("(drill 0.2)", "(drill 0.3)")
    text = text.replace("${KICAD10_3DMODEL_DIR}/RF_Module.3dshapes/ESP32-S3-WROOM-1U.step",
                        "${KIPRJMOD}/3dmodels/ESP32-S3-WROOM-1U.step")
    with open(os.path.join(lib, name + ".kicad_mod"), "w", encoding="utf-8") as f:
        f.write(text)
    with open(os.path.join(OUT, "fp-lib-table"), "w", encoding="utf-8") as f:
        f.write(f'(fp_lib_table\n  (version 7)\n  (lib (name "{FP_LIB}")(type "KiCad")'
                f'(uri "${{KIPRJMOD}}/{FP_LIB}.pretty")(options "")(descr "TechBIT main module"))\n)\n')


def main():
    os.makedirs(os.path.join(OUT, "output"), exist_ok=True)
    build_custom()
    sheets = [sheet_power(), sheet_wheels(), sheet_afe(1), sheet_afe(2), sheet_temp(), sheet_mcu(), sheet_sd()]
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
    ok = c.check_parts(sheets)
    if "--no-verify" not in sys.argv:
        ok = verify() and ok
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
