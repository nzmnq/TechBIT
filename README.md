# TechBIT Hardware (`scheme`) — Апаратна частина

Апаратна частина системи моніторингу вібрації, підшипників і температури гальм вантажних автомобілів та причепів **TechBIT**.  
Гілка [`scheme`](v2/kicad/axle_node_v2/) містить **KiCad 10 проєкти, 4-шарові заводські плати, переліки елементів (BOM), рендери, специфікації та архів першого прототипу** — прошивка й вебплатформа знаходяться у гілці `main`.

> **Поточний реліз у виробництво:** [**осьовий вузол `v2` (`rev B`)**](v2/kicad/axle_node_v2/README.md) — заводська 4-шарова плата `74 × 74 мм` із **100% одностороннім SMD-монтажем на `F.Cu`** під **JLCPCB Economic PCBA**, розведена з **`0` порушень ERC і DRC**.

![3D ізометрія плати осьового вузла TechBIT v2 rev B](v2/kicad/axle_node_v2/output/axle_node_v2_pcb_iso.png)

| Верх (`F.Cu` — усі 129 компонентів і роз'єми) | Низ (`B.Cu` — без жодної SMD-деталі, Economic PCBA) |
|---|---|
| ![Плата v2 зверху](v2/kicad/axle_node_v2/output/axle_node_v2_pcb_top.png) | ![Плата v2 знизу](v2/kicad/axle_node_v2/output/axle_node_v2_pcb_bottom.png) |

---

## Швидкий перегляд без KiCad (`v2` осьовий вузол)

- **Принципова схема (6 аркушів, PDF):** [`axle_node_v2_schematic.pdf`](v2/kicad/axle_node_v2/output/axle_node_v2_schematic.pdf)
- **Перелік компонентів (BOM, CSV):** [`axle_node_v2_bom.csv`](v2/kicad/axle_node_v2/output/axle_node_v2_bom.csv) (`129` компонентів, `99` монтованих SMD на `F.Cu`, `49` рядків включно з `L2` DNP)
- **Шари міді, маски та свердління (PDF):** [`axle_node_v2_pcb_layers.pdf`](v2/kicad/axle_node_v2/output/axle_node_v2_pcb_layers.pdf)
- **Довідник проєкту KiCad 10:** [`v2/kicad/axle_node_v2/README.md`](v2/kicad/axle_node_v2/README.md)

### Архітектура та специфікації `v2`

| Документ | Опис |
|---|---|
| [`v2-architecture.md`](v2/docs/v2-architecture.md) | Загальна архітектура системи, шина CAN 500 кбіт/с, типові схемні блоки, розподіл живлення та GPIO |
| [`axle-node-v2-spec.md`](v2/docs/axle-node-v2-spec.md) | Специфікація осьового вузла `v2` (2 канали вібрації + 2 канали термопар K, діагностика обриву, плата rev B) |
| [`cab-unit-v2-spec.md`](v2/docs/cab-unit-v2-spec.md) | Схований блок `S3` (LTE/GNSS, microSD, ключ `PROFET+24V`) і дисплейна голова `v2.1` |
| [`trailer-bridge-v2-spec.md`](v2/docs/trailer-bridge-v2-spec.md) | Міст причепа (`ESP-NOW` ↔ `CAN`, фаза `v2.1`) |
| [`v2-hardware-log-and-bom.md`](v2/docs/v2-hardware-log-and-bom.md) | Журнал інженерних рішень, детальний BOM та розрахунок вартості (JLCPCB Economic PCBA vs самостійна пайка) |

---

## Структура репозиторію

```text
.
├── v2/                                         # Актуальне покоління (заводські плати JLCPCB)
│   ├── kicad/axle_node_v2/                     # Проєкт KiCad 10 осьового вузла rev B
│   │   ├── axle_node_v2.kicad_{pro,sch,pcb}    # Схема, налаштування DRC/класів та розведена 4L-плата
│   │   ├── {power,bus_can,afe,temp,mcu}.kicad_sch
│   │   ├── TechBIT_v2.{kicad_sym,pretty}       # Власні символи та футпринт Super Mini
│   │   ├── output/                             # PDF схеми й шарів, BOM CSV, 3D-рендери (iso/top/bottom)
│   │   └── README.md                           # Інструкція по роботі з KiCad та генераторами
│   ├── scripts/
│   │   ├── gen_axle_node_v2.py                 # Генератор 6-аркушевої схеми + автоперевірка нетлиста
│   │   └── gen_axle_node_v2_pcb.py             # Генератор 4-шарової плати + Freerouting + verify_layout()
│   └── docs/                                   # Специфікації, архітектура та BOM/калькуляція v2
├── v1/                                         # Архів першого прототипу (одношарова плата під ЛУТ)
│   ├── kicad/                                  # Wheel_Sensor_Amplifier (.kicad_pro/.sch/.pcb)
│   ├── 3dmodels/                               # Локальні 3D-моделі модулів (.wrl)
│   ├── renders/                                # Рендери прототипу v1 (.png)
│   ├── print/                                  # PDF 1:1 для домашнього травлення ЛУТ / УФ-маски
│   ├── scripts/                                # Генератори проєкту й листів для друку v1
│   └── README.md                               # Повна документація v1
├── .gitignore
├── LICENSE
└── README.md
```

---

## Ключові характеристики осьового вузла `v2` (`rev B`)

- **Плата:** `74 × 74 мм`, 4 шари, FR-4 `1,6 мм`, 4 отвори `M3`, 6 роз'ємних фланцевих клемників по чотирьох краях (`BUS_IN`, `BUS_OUT`, `KNOCK_L/R`, `TC_L/R`).
- **Стек шарів:**
  - `F.Cu` — усі 129 компонентів (100% односторонній SMD-монтаж), критичні траси понижувача (`SW`, `CB`, `FB = 5,37 мм` поза дроселем `L1`), захисний ряд переходів `GND` перед лівим входом AFE;
  - `In1.Cu` — **суцільний нерозрізаний полігон `GND`** (`0` доріжок);
  - `In2.Cu` — транзит `+24V_BUS` (`1,0 мм`), диференційна пара `CANH/CANL`, `SHIELD`, живлення й `GND`;
  - `B.Cu` — сигнальні переходи й полігон `GND` (без жодного SMD-компонента).
- **Вібрація (2 канали, L/R):** датчики детонації ВАЗ 2112 під болт M8 → низькоємнісний TVS **`PESD15VL1BA`** (~16 пФ) → `1 кОм` → **`100 нФ C0G 0805`** (без мікрофонного ефекту під зміщенням `2,5 В`) → маловитокові **`BAV199`** → підсилювач заряду **`MCP6022`** → 24-біт стерео АЦП **`PCM1808`** (`I2S`, до `48 кГц`) + діагностичний квадрат 1 кГц із `GPIO3` для виявлення обриву й КЗ.
- **Температура (2 канали, L/R):** два **`MCP9600`** (`I2C`, адреси `0x60` і `0x67`) для термопар типу K, розміщених ≤ 5 мм від клемників, із **5 тепловими переходами** в кожному `EP` на `In1.Cu` `GND` та схемою зміщення з виявленням обриву.
- **Живлення `9–36 В` і сервіс:** PTC **`300 мА/60 В`** → діод **`SS210`** (100 В) → TVS `SMBJ36A` → **`LMR16006X`** (700 кГц, `5,27 В` на `30k/5.1k 1%`) → `SS14` → `5V_MOD` (`≈ 4,96 В`) → `AP2112K-3.3` (`3V3_P`). Паралельно перемичці **`J7`** (розв'язка ПК на столі) додано запаювану перемичку **`JP3`** (захист від вібрації на авто).
- **Шина CAN:** **`TCAN1042HV`** (`±58 В`, `CAN_TX` на тихому `GPIO10`), ESD `NUP2105L`, розділений термінатор `JP1 + JP2`, посадкове місце під синфазний дросель `L2` (DNP).
- **Якість та готовність до виробництва:** `ERC = 0 Errors / 0 Warnings`, `DRC (--schematic-parity --severity-all) = 0 порушень` і `0 нез'єднаних контактів`.

---

## Перегенерація та перевірка (`v2`)

```bash
# 1. Перегенерувати 6-аркушеву схему й перевірити нетлист
python3 v2/scripts/gen_axle_node_v2.py

# 2. Перевірити ERC схеми
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli sch erc --severity-all v2/kicad/axle_node_v2/axle_node_v2.kicad_sch

# 3. Перегенерувати й автотрасувати плату (KiCad Python + Freerouting)
/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9 v2/scripts/gen_axle_node_v2_pcb.py route

# 4. Повна перевірка DRC та відповідності схемі
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --schematic-parity --severity-all v2/kicad/axle_node_v2/axle_node_v2.kicad_pcb
```

---

## Порівняння поколінь `v1` та `v2`

| Параметр | `v1` (архів у [`v1/`](v1/README.md)) | `v2` осьовий вузол ([`v2/`](v2/kicad/axle_node_v2/README.md)) |
|---|---|---|
| Технологія | 1 шар (`B.Cu`), домашнє травлення ЛУТ | 4 шари з суцільним `GND`, завод JLCPCB (**Economic PCBA**) |
| Габарити | `66 × 50 мм`, 1 колесо | `74 × 74 мм`, 2 колеса (L + R) по центру балки |
| Вібрація та АЦП | П'єзодиск → `MCP6002` → внутрішній АЦП ESP32 | Датчик детонації ВАЗ M8 → `MCP6022` + `100n C0G` → **24-біт `PCM1808`** |
| Температура | 1 × `GY-SHT40` | **2 × термопара K + `MCP9600`** |
| Живлення й CAN | Модулі `Mini360` (12 В) + `SN65HVD230` | Інтегрований `LMR16006X` (`9–36 В`) + `TCAN1042HV` (`±58 В`) |
