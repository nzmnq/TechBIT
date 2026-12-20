#!/usr/bin/env python3
"""Зводить повний перелік деталей (BOM) TechBIT v2: осьовий вузол і основний модуль (зв'язковий вузол).

  python scripts/make_full_bom.py

Читає:
  kicad/axle_node_v2/output/jlcpcb/axle_node_v2_bom_jlc.csv   BOM, який готували для монтажу в JLCPCB
  kicad/axle_node_v2/output/axle_node_v2_bom.csv              перелік зі схеми
  kicad/comm_node_v2/output/comm_node_v2_bom.csv              перелік зі схеми з номерами LCSC
  kicad/comm_node_v2/output/jlcpcb/comm_node_v2_bom_jlc.csv   якщо з'явиться, береться замість переліку зі схеми

Пише:
  docs/v2-bom.md    BOM для читання

Той самий склад одним файлом Excel із вкладками й посиланнями на магазини робить make_bom_xlsx.py.

Монтаж у JLCPCB з доставкою в Україну недоступний, тому всі деталі купуємо самі. SMD-деталі з файлів
JLCPCB паяємо пастою через трафарет, решту — паяльником. Номери LCSC лишаються тільки ключем, за яким
скрипт зводить однакові деталі; у документ вони не йдуть.

Деталі, яких немає у файлах JLCPCB (клемники, модуль, DNP і все поза платою), задано таблицями
BOARD_EXTRA і OFFBOARD у цьому файлі. Якщо в схемі з'явиться деталь, якої немає ні у файлі JLCPCB,
ні в BOARD_EXTRA, скрипт зупиниться з помилкою. Потрібен лише Python 3, без сторонніх модулів.
"""
import csv
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
EDITION = "15 грудня 2026 року"

MODULES = [
    {"key": "axle", "prj": "axle_node_v2", "title": "Осьовий вузол", "rev": "rev B",
     "board": "74 × 74 мм, 4 шари, усі SMD на верхньому боці"},
    {"key": "comm", "prj": "comm_node_v2", "title": "Основний модуль (зв'язковий вузол)", "rev": "rev B",
     "board": "100 × 100 мм, 4 шари, SMD згори, лоток SIM J13 знизу"},
]

# Що це за деталь: за номіналом зі схеми, інакше за літерою позначення.
WHAT = {
    "LMR16006X": "понижувач 9–36 В → 5 В",
    "AP2112K-3.3": "LDO 3,3 В",
    "TCAN1042HV": "трансивер CAN",
    "MCP6022": "ОП підсилювачів заряду",
    "PCM1808": "АЦП вібрації, I2S",
    "MCP9600": "перетворювач термопари K",
    "TPS54360B": "понижувач (5V_MOD і 3,8 В модема)",
    "TLV1117LV33": "LDO 3,3 В, 1 А",
    "ESP32-S3-WROOM-1U-N16R8": "модуль контролера",
    "TLV6700": "компаратор PFAIL",
    "BTT6050-1ERA": "ключ живлення шини",
    "USBLC6-2SC6": "захист USB",
    "TCA9534": "розширювач виводів I2C",
    "A7670E-FASE": "модем LTE",
    "TXU0204": "перетворювач рівнів UART модема",
    "ESDA6V1-5SC6": "захист ліній SIM",
    "USB-C": "роз'єм USB-C",
    "47219-2001": "слот microSD з кришкою",
    "NSIM-2-C": "лоток nano-SIM (нижній бік плати)",
    "U.FL": "роз'єм антени LTE",
    "MMBT3904": "транзистор NPN",
    "AO3400A": "N-MOSFET",
    "2N7002": "N-MOSFET",
    "SS210": "діод Шотткі 100 В, 2 А",
    "SS310": "діод Шотткі 100 В, 3 А",
    "SS14": "діод Шотткі 40 В, 1 А",
    "SMBJ36A": "TVS 36 В",
    "SMCJ36A": "TVS 36 В",
    "SMF5.0A": "TVS 5 В на живленні модема",
    "NUP2105L": "захист ліній CAN",
    "PESD15VL1BA": "низькоємнісний TVS на вході датчика детонації",
    "BAV199": "здвоєний маловитоковий діод",
    "LED green": "світлодіод",
    "LED red": "світлодіод",
    "LED yellow-green": "світлодіод",
    "RESET": "кнопка",
    "BOOT": "кнопка",
}
WHAT_BY_PREFIX = {
    "C": "конденсатор", "R": "резистор", "FB": "феритова бусина", "L": "дросель",
    "F": "самовідновлюваний запобіжник", "D": "діод", "Q": "транзистор", "U": "мікросхема",
    "J": "роз'єм", "SW": "кнопка",
}

PACKAGE = {
    "L_Changjiang_FXL0530": "FXL0530",
    "L_Changjiang_FXL0630": "FXL0630",
    "L_Changjiang_FXL1040": "FXL1040",
    "CP_Elec_10x10": "SMD 10 × 10 мм",
    "CP_EIA-7343-31_Kemet-D": "тантал D (7343)",
    "TI_SO-PowerPAD-8_ThermalVias": "SO-8 PowerPAD",
    "SOT-223-3_TabPin2": "SOT-223",
    "USB_C_Receptacle_HRO_TYPE-C-31-M-12": "SMD, 16 конт.",
    "USB_C_Receptacle_G-Switch_GT-USB-7051x": "SMD, 16 конт., вертикальний",
    "microSD_HC_Molex_47219-2001": "SMD",
    "nanoSIM_Hinged_CUI_NSIM-2-C": "SMD",
    "U.FL_Hirose_U.FL-R-SMT-1_Vertical": "SMD",
    "SW_Push_1P1T_XKB_TS-1187A": "SMD",
    "ESP32-S3-WROOM-1U": "модуль SMD",
    "Infineon_PG-TDSO-14_EP": "PG-TDSO-14",
    "SIMCom_A7670_LCC-124": "LCC-124, 24 × 24 мм",
    "QFN-20-1EP_5x5mm_P0.65mm_EP3.35x3.35mm": "QFN-20, 5 × 5 мм",
}

HEADER_3 = ("Клемник на плату, 3 конт., крок 3,5 мм, з фланцем", "Phoenix MC 1,5/3-GF-3,5 (1843800)")
HEADER_2 = ("Клемник на плату, 2 конт., крок 3,5 мм, з фланцем", "Phoenix MC 1,5/2-GF-3,5 (1843790)")
HEADER_5 = ("Клемник на плату, 5 конт., крок 3,5 мм, з фланцем", "Phoenix MC 1,5/5-GF-3,5 (1843826)")
PLUG_3 = ("Клемник, кабельна вилка пружинна, 3 конт., з фланцем", "Phoenix FMC 1,5/3-STF-3,5 (1966101)")
PLUG_2 = ("Клемник, кабельна вилка пружинна, 2 конт., з фланцем", "Phoenix FMC 1,5/2-STF-3,5 (1966091)")
PLUG_5 = ("Клемник, кабельна вилка пружинна, 5 конт., з фланцем", "Phoenix FMC 1,5/5-STF-3,5 (1966127)")
CHOKE = ("Синфазний дросель 51 мкГн, корпус 4532", "TDK ACT45B-510-2P або аналог")
STENCIL, HAND, DNP = "паста й трафарет", "паяльником", "DNP"
TRAIN = 2  # машин в автопоїзді: тягач і причіп, на кожній 1 основний модуль + 1 осьовий вузол

# Деталі на платі, яких немає у файлах JLCPCB: (позиції, деталь, тип, монтаж, примітка).
BOARD_EXTRA = {
    "axle": [
        (["U7"], "Модуль ESP32-C3 Super Mini", "ESP32-C3 Super Mini", HAND,
         "Паяється на гребінках 2 × 8 конт., крок 2,54 мм (зазвичай у комплекті модуля). "
         "Контур посадкового місця приблизний: звірити з партією модулів."),
        (["J1", "J3"], *HEADER_3, HAND, "KNOCK_L, KNOCK_R"),
        (["J2", "J4"], *HEADER_2, HAND, "TC_L, TC_R"),
        (["J5", "J6"], *HEADER_5, HAND, "BUS_IN, BUS_OUT"),
        (["J7"], "Штирі 1 × 2, крок 2,54 мм", "PLS-2 або аналог", HAND,
         "Перемичка живлення модуля 5V_ESP."),
        (["L2"], *CHOKE, DNP, "Не встановлюється: замість нього стоять перемички R7, R8 (0 Ом)."),
    ],
    "comm": [
        (["J1", "J3", "J10"], *HEADER_3, HAND, "KNOCK_L, KNOCK_R, PWR_IN"),
        (["J2", "J4"], *HEADER_2, HAND, "TC_L, TC_R"),
        (["J6"], *HEADER_5, HAND, "BUS_OUT"),
        (["C58"], "Іоністор 1 Ф, 5,5 В, радіальний Ø13 мм, крок 5 мм", "—", DNP,
         "Запасний варіант утримання 3V3, нижній бік плати."),
        (["R53"], "Резистор 47 Ом, 0603", "—", DNP, "Коло заряду іоністора: ставити лише разом із C58."),
        (["D12"], "Діод Шотткі SS14, SMA", "SS14", DNP,
         "Коло заряду іоністора: ставити лише разом із C58."),
        (["C81", "C82"], "Конденсатор 0402, номінал підбирається", "—", DNP,
         "Місця під узгодження антени LTE: заповнюють після вимірювання."),
        (["L2"], *CHOKE, DNP, "Не встановлюється: замість нього стоять перемички R7, R8 (0 Ом)."),
    ],
}

SENSORS = [
    ("Датчик детонації ВАЗ 2112-3855020", "з болтом M8 і колодкою з проводами", 2, "шт.",
     "По одному на колесо."),
    ("Термопара K шайбова під болт M8", "ізольований спай, > 10 МОм між дротом і шайбою", 2, "шт.",
     "По одній на колесо. Де купити — відкрите питання; ізоляцію перевірити."),
    ("Кабель 2 жили в екрані", "≈ 1,5 м на колесо", 3, "м", "Датчик детонації → клемник KNOCK."),
    ("Подовжувальний провід термопари типу K", "≈ 1,5 м на колесо", 3, "м", "Термопара → клемник TC."),
    ("Гофра на два кабелі", "≈ 1,5 м на колесо", 3, "м", ""),
]
GLANDS = [
    ("Гермоввід M16 зі вставкою на 2 кабелі", "", 2, "шт.", "Лівий і правий боки, кабелі до коліс."),
    ("Гермоввід M12", "", 2, "шт.", "Верхній і нижній боки."),
]
CLAMP = ("Хомут з нержавійки з гумовою прокладкою", "на балку осі 120/150 мм або Ø146 мм", 2, "шт.")
SCREW_M3 = ("Гвинт M3 зі стійкою", "", 4, "шт.", "Отвори H1–H4, кріплення плати в корпусі.")
STENCIL_NAME, PASTE_NAME, RESISTOR_BOOK = ("Трафарет для паяльної пасти", "Паяльна паста Sn63Pb37",
                                           "Книга SMD-резисторів 0603, 1 %")
SMD_KIT = ("Монтаж SMD-деталей", [
    (STENCIL_NAME, "нержавійка, без рамки, верхній бік плати", 1, "шт.",
     "Замовити в JLCPCB разом із платами, окремий на кожен вид плати."),
    (PASTE_NAME, "банка або шприц, зерно типу 3 або 4", None, "",
     "Однієї банки 35 г вистачає на всі плати обох видів."),
    (RESISTOR_BOOK, "170 номіналів ряду E24 по 25 шт", None, "",
     "Одна на всі плати: з неї беремо номінали, яких немає в наявності в магазині."),
])

# Усе поза платою: група -> [(деталь, тип / вимоги, кількість або None, одиниця, примітка)].
OFFBOARD = {
    "axle": [
        SMD_KIT,
        ("Відповідні частини роз'ємів і кріплення плати", [
            (*PLUG_3, 2, "шт.", "До J1, J3."),
            (*PLUG_2, 2, "шт.", "До J2, J4."),
            (*PLUG_5, 2, "шт.", "До J5, J6. Якщо шина далі не йде, J6 (BUS_OUT) лишається вільним."),
            ("Ковпачок-перемичка 2,54 мм", "", 1, "шт.",
             "На J7 для роботи на столі. На машині запаюють JP3, ковпачок знімають."),
            SCREW_M3,
        ]),
        ("Датчики й кабелі до коліс", SENSORS + [
            ("Наконечники НШВИ", "під переріз проводів", 20, "шт.", "На кожен провід у клемниках."),
        ]),
        ("Шина", [
            ("Кабель шини 2 × 2 в екрані", "+24 В, GND, CAN_H, CAN_L, екран", None, "м",
             "Від основного модуля до осьового вузла, довжина за місцем (у кошторисі ≈ 3 м)."),
        ]),
        ("Корпус і монтаж", [
            ("Корпус друкований, ASA або PC", "≈ 130 × 130 × 45 мм, «ванночка» з кришкою", 1, "шт.",
             "Розмір уточнюється в CAD."),
            ("Гель ізоляційний багаторазовий", "Raytech Magic Gel або аналог", 80, "мл",
             "Марка — відкрите питання."),
            *GLANDS,
            (*CLAMP, "Або 4 болти M6 на раму."),
        ]),
    ],
    "comm": [
        SMD_KIT,
        ("Відповідні частини роз'ємів і кріплення плати", [
            (*PLUG_3, 3, "шт.", "До J1, J3, J10. Третій контакт J10 (KL15) необов'язковий."),
            (*PLUG_2, 2, "шт.", "До J2, J4."),
            (*PLUG_5, 1, "шт.", "До J6."),
            SCREW_M3,
        ]),
        ("Радіо, карта, SIM", [
            ("Антена LTE зовнішня з роз'ємом SMA", "герметична, 700–2700 МГц", 1, "шт.",
             "Назовні, якнайдалі від рами й від антени 2,4 ГГц."),
            ("Перехідник U.FL → SMA на корпус", "10–15 см, SMA з ущільнювальним кільцем", 2, "шт.",
             "Один від J14 (LTE), другий від роз'єму на модулі S3 (2,4 ГГц)."),
            ("Антена 2,4 ГГц типу «шайба»",
             "3–5 дБі, герметична, кріплення гвинтом, випромінювач замкнений по постійному струму", 1, "шт.",
             "На тягачі — на рамі за кабіною, на причепі — на передній стінці."),
            ("Кабель RG58 з роз'ємами SMA", "≈ 5 м на тягач, ≈ 10 м на причіп", 1, "шт.",
             "Довжину міряти на машині. Хомут не далі 10 см від роз'єму корпусу."),
            ("Карта microSD промислова", "32 ГБ (обсяг із попереднього кошторису)", 1, "шт.", "У слот J12."),
            ("Картка nano-SIM", "тариф IoT", 1, "шт.", "У лоток J13 на нижньому боці плати."),
        ]),
        ("Датчики й кабелі до коліс", SENSORS + [
            ("Наконечники НШВИ", "під переріз проводів", 18, "шт.", "На кожен провід у клемниках."),
        ]),
        ("Живлення", [
            ("Запобіжник автомобільний 3 А", "ножовий, типорозмір під тримач", 1, "шт.",
             "У точці підключення до роз'єму фури."),
            ("Тримач запобіжника в джгут", "під ножовий запобіжник", 1, "шт.", ""),
            ("Кабель живлення від роз'єму фури", "+24 В, GND, за потреби KL15", None, "м",
             "Який роз'єм фури дає 24 В — відкрите питання."),
        ]),
        ("Корпус і монтаж", [
            ("Корпус друкований, ASA або PC", "≈ 160 × 160 × 50 мм, кришка з ущільнювачем", 1, "шт.",
             "Без гелю: потрібен доступ до карти й SIM."),
            ("Лак захисний для плати", "", None, "", "Замість гелю."),
            *GLANDS,
            (*CLAMP, "За аналогією з осьовим вузлом: у специфікації модуля кріплення не описано."),
            ("Силікон нейтральний, фіксатор різьби, термоусадка з клеєм", "", None, "",
             "Фіксація роз'ємів U.FL і карти, гайки SMA, з'єднання кабелю антени."),
        ]),
    ],
}


# ------------------------------------------------------------ читання файлів
def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def expand(text):
    """'C33-C35,C38' -> ['C33', 'C34', 'C35', 'C38']."""
    out = []
    for token in text.split(","):
        token = token.strip()
        m = re.match(r"^([A-Z]+)(\d+)-([A-Z]+)(\d+)$", token)
        if m:
            out += [f"{m.group(1)}{i}" for i in range(int(m.group(2)), int(m.group(4)) + 1)]
        elif token:
            out.append(token)
    return out


def ref_key(ref):
    m = re.match(r"^([A-Z]+)(\d+)$", ref)
    return (m.group(1), int(m.group(2)))


def compress(refs):
    """['C33', 'C34', 'C35', 'C38'] -> 'C33–C35, C38'."""
    refs = sorted(refs, key=ref_key)
    out, i = [], 0
    while i < len(refs):
        j = i
        while (j + 1 < len(refs) and ref_key(refs[j + 1])[0] == ref_key(refs[i])[0]
               and ref_key(refs[j + 1])[1] == ref_key(refs[j])[1] + 1):
            j += 1
        out.append(f"{refs[i]}–{refs[j]}" if j - i >= 2 else ", ".join(refs[i:j + 1]))
        i = j + 1
    return ", ".join(out)


def package(footprint):
    fp = footprint.split(":")[-1]
    if fp in PACKAGE:
        return PACKAGE[fp]
    m = re.search(r"_(\d{4})_\d{4}Metric", fp)
    if m:
        return m.group(1)
    return re.sub(r"^(D|L|C|R|CP|LED|Fuse)_", "", fp).split("_")[0]


def what(value, ref):
    return WHAT.get(value.split(" / ")[0]) or WHAT_BY_PREFIX[ref_key(ref)[0]]


def load_module(mod):
    """Повертає (заводські рядки, усі позиції зі схеми, звідки взято заводські рядки)."""
    out = os.path.join(ROOT, "kicad", "archive", mod["prj"], "output")     # плати ревізії B лежать в архіві
    sch_path = os.path.join(out, mod["prj"] + "_bom.csv")
    jlc_path = os.path.join(out, "jlcpcb", mod["prj"] + "_bom_jlc.csv")
    sch = {}
    for r in read_csv(sch_path):
        for ref in expand(r["Refs"]):
            sch[ref] = r
    factory = []
    if os.path.exists(jlc_path):
        source = jlc_path
        for r in read_csv(jlc_path):
            value, mpn = re.match(r"^(.*) \((.*)\)$", r["Comment"]).groups()
            factory.append({"refs": expand(r["Designator"]), "value": value, "mpn": mpn,
                            "package": package(r["Footprint"]), "lcsc": r["LCSC Part #"]})
    else:
        source = sch_path
        for r in read_csv(sch_path):                 # ті самі правила, що в make_jlc_files.py
            if not r["LCSC"] or r["DNP"]:
                continue
            same = next((x for x in factory if x["lcsc"] == r["LCSC"]), None)
            if same:                                  # та сама деталь під двома номіналами схеми
                same["refs"] += expand(r["Refs"])
                if not r["Value"].startswith(same["value"]):
                    same["value"] += " / " + r["Value"]
                continue
            factory.append({"refs": expand(r["Refs"]), "value": r["Value"], "mpn": r["MPN"],
                            "package": package(r["Footprint"]), "lcsc": r["LCSC"]})
    return factory, sch, os.path.relpath(source, ROOT).replace(os.sep, "/")


def check(mod, factory, sch):
    """Кожна позиція схеми має бути або у заводському переліку, або в BOARD_EXTRA, і лише там."""
    in_factory = [ref for row in factory for ref in row["refs"]]
    in_extra = [ref for row in BOARD_EXTRA[mod["key"]] for ref in row[0]]
    errors = []
    for ref in sorted(set(in_factory) | set(in_extra) | set(sch), key=ref_key):
        n = in_factory.count(ref) + in_extra.count(ref)
        if ref not in sch:
            errors.append(f"{ref}: немає в схемі")
        elif n != 1:
            errors.append(f"{ref}: згадано {n} разів (має бути 1)")
        elif ref in in_factory and sch[ref]["DNP"]:
            errors.append(f"{ref}: у схемі DNP, але є у файлі JLCPCB")
    for refs, _name, _part, mount, _note in BOARD_EXTRA[mod["key"]]:
        for ref in refs:
            if ref in sch and bool(sch[ref]["DNP"]) != (mount == DNP):
                errors.append(f"{ref}: позначка DNP не збігається зі схемою")
    if errors:
        raise SystemExit(f"{mod['title']}: BOM не збігається зі схемою:\n  " + "\n  ".join(errors))


# ------------------------------------------------------------ вивід
def qty_text(qty, unit):
    if qty is None:
        return "за місцем"
    return f"{qty} {unit}".strip()


def md_table(head, rows):
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def code(text):
    return f"`{text}`" if text and text != "—" else text


def summary():
    """Усе, крім SMD-деталей і DNP: (деталь, тип) -> кількість на кожен модуль."""
    items = {}

    def add(key, name, part, qty, unit):
        item = items.setdefault((name, part), {"unit": unit, "axle": 0, "comm": 0, "open": set()})
        if qty is None:
            item["open"].add(key)
        else:
            item[key] += qty

    for mod in MODULES:
        key = mod["key"]
        for refs, name, part, mount, _note in BOARD_EXTRA[key]:
            if mount == HAND:
                add(key, name, part, len(refs), "шт.")
        for _group, rows in OFFBOARD[key]:
            for name, part, qty, unit, _note in rows:
                add(key, name, part, qty, unit)
    return items


def main():
    data = {}
    for mod in MODULES:
        factory, sch, source = load_module(mod)
        check(mod, factory, sch)
        data[mod["key"]] = (factory, sch, source)

    md = [
        "# TechBIT v2: повний перелік деталей (BOM)",
        "",
        "> **Це BOM попередньої схеми 2 + 2.** Нова архітектура — один модуль на 4 колеса, LTE лише в кабіні: "
        "[специфікація основного модуля, п. 19](comm-node-v2-spec.md#19-нова-архітектура-один-модуль-на-4-колеса-"
        "lte-лише-в-кабіні), деталі для закупівлі — у [`v2-bom-clean.xlsx`](v2-bom-clean.xlsx). "
        "Цей перелік відповідає нинішнім платам `axle_node_v2` і `comm_node_v2` ревізії B.",
        "",
        f"Редакція від {EDITION}. Файл створює `scripts/make_full_bom.py`, руками його не правимо: "
        "зміни вносимо в скрипт або в схему й запускаємо скрипт знову. "
        "Той самий склад одним файлом із вкладками й посиланнями, де купити, лежить у "
        "[`v2-bom.xlsx`](v2-bom.xlsx) (його створює `scripts/make_bom_xlsx.py`).",
        "",
        "Перелік охоплює дві плати: осьовий вузол і основний модуль (зв'язковий вузол). "
        "Для кожної є три частини: SMD-деталі, які паяємо пастою через трафарет; решта деталей на платі; "
        "і те, що потрібно поза платою. Розділ 3 зводить усе, крім SMD-деталей.",
        "",
        "**Монтаж.** Монтаж плат у JLCPCB з доставкою в Україну недоступний. Тому в JLCPCB замовляємо "
        "лише плати й трафарети, а всі деталі купуємо самі й паяємо вручну. «Паста й трафарет» — "
        "SMD-деталь: паста через трафарет, потім фен або плитка. «Паяльником» — вивідна деталь або модуль. "
        "«DNP» — посадкове місце є, деталь не встановлюється.",
        "",
        "**Комплект.** Рахуємо на автопоїзд: тягач і причіп, на кожному один основний модуль і один "
        "осьовий вузол — разом 2 + 2. JLCPCB виготовляє щонайменше 5 плат кожного виду.",
        "",
    ]

    for n, mod in enumerate(MODULES, 1):
        key, title = mod["key"], mod["title"]
        factory, sch, source = data[key]
        sch_source = f"kicad/{mod['prj']}/output/{mod['prj']}_bom.csv"
        extra = BOARD_EXTRA[key]
        n_factory = sum(len(r["refs"]) for r in factory)
        n_hand = sum(len(r[0]) for r in extra if r[3] == HAND)
        n_dnp = sum(len(r[0]) for r in extra if r[3] == DNP)
        from_jlc = "jlcpcb" in source

        md += [f"## {n}. {title}", "",
               f"Плата `{mod['prj']}`, {mod['rev']}: {mod['board']}.", "",
               f"Позицій у переліку схеми: {len(sch)}. Із них через трафарет — {n_factory} "
               f"({len(factory)} рядків BOM), паяльником — {n_hand}, не встановлюється (DNP) — {n_dnp}.",
               ""]

        md += [f"### {n}.1 SMD-деталі: паста й трафарет", ""]
        if from_jlc:
            md += [f"Джерело: файл `{source}`, який готували для монтажу в JLCPCB. Скрипт звіряє його "
                   f"з переліком схеми `{sch_source}`: розбіжностей немає.", ""]
        else:
            md += [f"Джерело: `{source}`. Перелік зібрано зі схеми за тими самими правилами, за якими "
                   "`make_jlc_files.py` робить BOM осьового вузла: без DNP, однакові деталі зведено "
                   "в один рядок. Лоток SIM J13 стоїть на нижньому боці: його паяємо окремо, після "
                   "верхнього боку.", ""]
        rows = []
        for i, r in enumerate(factory, 1):
            desc = what(r["value"], r["refs"][0])
            rows.append([i, compress(r["refs"]), len(r["refs"]), r["value"], desc, code(r["mpn"]),
                         r["package"]])
        md += [md_table(["№", "Позиції", "К-сть", "Номінал", "Що це", "Тип виробника", "Корпус"], rows), ""]

        md += [f"### {n}.2 Решта деталей на платі", ""]
        rows = []
        for refs, name, part, mount, note in extra:
            rows.append([compress(refs), len(refs), name, part, mount, note])
        md += [md_table(["Позиції", "К-сть", "Деталь", "Тип", "Монтаж", "Примітка"], rows), ""]
        if key == "axle":
            md += ["Деталями не є й у BOM не входять: перемички під пайку JP1, JP2 (термінатор CAN, "
                   "запаюють на останньому вузлі шини) і JP3 (паралельно J7), тест-пади TP1–TP14, "
                   "монтажні отвори H1–H4.", ""]
        else:
            md += ["Деталями не є й у BOM не входять: перемички під пайку JP1, JP2 (термінатор CAN), "
                   "тест-пади TP1–TP27, монтажні отвори H1–H4.", ""]

        md += [f"### {n}.3 Поза платою", ""]
        for group, items in OFFBOARD[key]:
            rows = []
            for name, part, qty, unit, note in items:
                rows.append([name, part or "—", qty_text(qty, unit), note or "—"])
            md += [f"**{group}**", "", md_table(["Деталь", "Тип / вимоги", "К-сть на вузол", "Примітка"], rows),
                   ""]

    md += ["## 3. Що докупити, крім SMD-деталей (зведено)", "",
           "Усе з пунктів 1.2, 1.3, 2.2 і 2.3, крім DNP. Кількість на одну плату кожного виду й на автопоїзд: "
           "тягач і причіп, на кожному 1 основний модуль + 1 осьовий вузол. Кабель RG58 на автопоїзд — "
           "один на ≈ 5 м (тягач) і один на ≈ 10 м (причіп).", ""]
    rows = []
    for (name, part), item in summary().items():
        cells = []
        for key in ("axle", "comm"):
            if item[key]:
                cells.append(f"{item[key]} {item['unit']}".strip())
            else:
                cells.append("за місцем" if key in item["open"] else "—")
        total = TRAIN * (item["axle"] + item["comm"])
        cells.append(f"{total:g} {item['unit']}".strip() if total else "за місцем")
        rows.append([name, part or "—", *cells])
    md += [md_table(["Деталь", "Тип / вимоги", "Осьовий вузол", "Основний модуль", "На автопоїзд (2 + 2)"], rows), ""]

    md += ["## 4. Що перевірити перед закупівлею", "",
           "- **JLCPCB:** замовляємо плати (від 5 шт кожного виду) і трафарет на верхній бік кожної плати. "
           "Файли основного модуля — `kicad/main_module_v2/output/main_module_v2_revA_gerbers.zip`, "
           "параметри замовлення — у README плати.",
           "- **Наявність і ціни деталей у магазинах** — у файлі `v2-bom.xlsx`. П'ять SMD-деталей "
           "у РадіоМазі, на Prom і AliExpress не знайдено: їх там позначено.",
           "- **Корпуси, які паяльником не запаяти:** MCP9600 (QFN-20), модем A7670E (контакти під "
           "корпусом), модуль ESP32-S3-WROOM (площадка під модулем), TPS54360B і BTT6050 (тепловідвідна "
           "площадка знизу). Потрібен фен або плитка.",
           "- **Клемники:** у схемі стоять посадкові місця Phoenix MC 1,5/…-GF-3,5. Номери Phoenix подано "
           "для оригіналу; китайський аналог серії 15EDG із кроком 3,5 мм і фланцем дешевший, але його "
           "сумісність із посадковим місцем і вилкою треба звірити на зразку.",
           "- **Позиції з позначкою «відкрите питання»** (термопара, гель, розмір корпусу, роз'єм живлення "
           "на фурі) у специфікаціях ще не закриті.",
           ""]

    with open(os.path.join(ROOT, "docs", "v2-bom.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md))

    for mod in MODULES:
        factory, sch, source = data[mod["key"]]
        print(f"{mod['prj']}: {len(sch)} positions, factory {sum(len(r['refs']) for r in factory)} parts "
              f"in {len(factory)} rows <- {source}")
    print("wrote docs/v2-bom.md")


if __name__ == "__main__":
    main()
