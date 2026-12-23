# TechBIT Hardware v2 — Апаратна частина

Апаратна частина системи моніторингу вібрації, підшипників і температури гальм вантажних автомобілів та причепів **TechBIT**.  
Тека `hardware/v2/` містить **KiCad 10 проєкти, 4-шарові плати, переліки елементів (BOM), рендери, 3D STEP, інтерактивну складальну карту (`iBOM`), файли для виробництва й монтажу та специфікації** — прошивка лежить у [`firmware/`](../../firmware/), плати першого MVP — у [`hardware/archive/v1/`](../archive/v1/).

> **Поточний фокус виробництва:** [**основний модуль `v2` на 4 колеса (`main_module_v2`, `rev A`)**](kicad/main_module_v2/README.md) — один модуль на машину (`100 × 100 мм`, 4 шари, `219` монтованих деталей: `214` SMD + `5` THT, `0` порушень ERC/DRC). Готові Gerber-файли для JLCPCB, 3D STEP для корпусу, `iBOM` для ручної пайки та пакет для монтажу в Україні (`main_module_v2_revA_assembly.zip`). Плату на макеті ще не перевірено.

![3D ізометрія основного модуля TechBIT v2 rev A](kicad/main_module_v2/output/main_module_v2_pcb_iso.png)

| Верх (`F.Cu` — компоненти, клемники, microSD, ESP32-S3) | Низ (`B.Cu` — зворотний бік плати) |
|---|---|
| ![Плата main_module_v2 зверху](kicad/main_module_v2/output/main_module_v2_pcb_top.png) | ![Плата main_module_v2 знизу](kicad/main_module_v2/output/main_module_v2_pcb_bottom.png) |

---

## Швидкий перегляд без KiCad (`main_module_v2`, `rev A`)

- **Принципова схема (8 аркушів, PDF):** [`main_module_v2_schematic.pdf`](kicad/main_module_v2/output/main_module_v2_schematic.pdf)
- **Перелік компонентів (BOM, CSV):** [`main_module_v2_bom.csv`](kicad/main_module_v2/output/main_module_v2_bom.csv)
- **Інтерактивна складальна карта (iBOM, HTML):** [`main_module_v2_ibom.html`](kicad/main_module_v2/output/main_module_v2_ibom.html)
- **Шари міді, маски та свердління (PDF):** [`main_module_v2_pcb_layers.pdf`](kicad/main_module_v2/output/main_module_v2_pcb_layers.pdf)
- **3D-збірка плати (STEP):** [`main_module_v2.step`](kicad/main_module_v2/output/main_module_v2.step)
- **Архів Gerber для JLCPCB (ZIP):** [`main_module_v2_revA_gerbers.zip`](kicad/main_module_v2/output/main_module_v2_revA_gerbers.zip)
- **Пакет для монтажу в Україні (ZIP):** [`main_module_v2_revA_assembly.zip`](kicad/main_module_v2/output/main_module_v2_revA_assembly.zip)
- **Довідник проєкту KiCad 10:** [`kicad/main_module_v2/README.md`](kicad/main_module_v2/README.md)

---

## Проєкти KiCad (`kicad/`)

| Плата | Ревізія / статус | Опис |
|---|---|---|
| [`main_module_v2`](kicad/main_module_v2/README.md) | `rev A` (актуальний) | `100 × 100 мм`, 4 шари, 1 модуль на машину (4 колеса: 2 × `MCP6022` + 2 × `PCM1808`, 4 термопари K на 2 × `ADS1118`, `ESP32-S3-WROOM-1U-N16R8`, `microSD`, BLE Long Range, без LTE/CAN/LoRa). Готові Gerber, STEP, iBOM і пакет для монтажу в Україні. |
| [`cab_screen_v2`](kicad/cab_screen_v2/README.md) | `rev A` (чекає тесту в кабіні) | Кабінний прилад: екран 3,5", ручка, кнопка. `90 × 57 мм`, 4 шари, `ESP32-S3-WROOM-1-N8R2`, LTE і GNSS на `A7670E-FASE`, базер, живлення 5 В USB-C. Не зібрано. |
| `cab_radio_v2` + `cab_power_v2` | `rev A` (відкладено) | Пристрій у прикурювачі: дві круглі плати `Ø 50 мм`, 4 шари, під екраном-модулем Waveshare `ESP32-S3-LCD-1.28`. LTE і GNSS на `A7670E-FASE`, базер, USB-C `5 В / 3 А`, іоністори. Не зібрано. Файлів плат у репозиторії немає, лише генератори `scripts/gen_cab_round_v2*.py`. |
| [`comm_node_v2`](kicad/archive/comm_node_v2/README.md) | `rev B` (попередня архітектура `2 + 2`) | `100 × 100 мм`, 4 шари, `ESP32-S3` + LTE `A7670E-FASE` + `CAN` + `microSD` + 2 колеса (LoRa знято). |
| [`axle_node_v2`](kicad/archive/axle_node_v2/README.md) | `rev B` (попередня архітектура `2 + 2`) | `74 × 74 мм`, 4 шари, `ESP32-C3 Super Mini` + `CAN` + 2 колеса (`MCP6022` + `PCM1808`, 2 × `MCP9600`). Готові Gerber і JLCPCB BOM/CPL. |

---

## Документація та BOM (`docs/`)

| Документ | Опис |
|---|---|
| [`comm-node-v2-spec.md`](docs/comm-node-v2-spec.md) | Специфікація зв'язкового вузла та нового основного модуля на 4 колеса. **Чинний п. 19** |
| [`cab-plug-device-spec.md`](.plans/cab-plug-device-spec.md) | Специфікація приладу в кабіні. **Чинний п. 16** |
| [`v2-bom.xlsx`](docs/v2-bom.xlsx) | Таблиця закупівлі (BOM) на комплект: 2 × `main_module_v2` + 1 × `cab_screen_v2`, ціни й магазини (Radiomag, Prom, AliExpress, JLCPCB), без друку корпусів. Створює `scripts/make_kit_bom.py` з переліків схем і `scripts/kit_bom_prices.json` |
| [`v2-carts-and-procurement.md`](docs/v2-carts-and-procurement.md) | Кошики й закупівля комплекту, знімок на 20.12.2026 |
| [`main-module-enclosure-spec.md`](.plans/main-module-enclosure-spec.md), [`cab-screen-enclosure-spec.md`](.plans/cab-screen-enclosure-spec.md) | Вимоги до корпусів. Самі моделі — у [`cad/main_module_enclosure/`](cad/main_module_enclosure/README.md) і [`cad/cab_screen_enclosure/`](cad/cab_screen_enclosure/README.md) |

Попередня архітектура `2 + 2`, лишаємо як історію рішень:

| Документ | Опис |
|---|---|
| [`v2-architecture.md`](docs/v2-architecture.md) | Загальна схема системи, типові блоки, живлення та GPIO |
| [`axle-node-v2-spec.md`](docs/axle-node-v2-spec.md) | Осьовий вузол (`rev B`) |
| [`cab-unit-v2-spec.md`](docs/cab-unit-v2-spec.md) | Схований блок у кабіні й дисплейна голова |
| [`trailer-bridge-v2-spec.md`](docs/trailer-bridge-v2-spec.md) | Міст причепа (`ESP-NOW` ↔ `CAN`) |
| [`cab-display-first-sample.md`](docs/cab-display-first-sample.md) | Прилад у кабіні з готових плат Waveshare, відхилено через ціну |
| [`v2-hardware-log-and-bom.md`](docs/v2-hardware-log-and-bom.md) | Журнал рішень і собівартість на 9 грудня |

---

## Структура теки

```text
hardware/v2/
├── kicad/
│   ├── main_module_v2/         # Основний модуль на 4 колеса (rev A, актуальний)
│   │   ├── *.kicad_{pro,sch,pcb}
│   │   ├── TechBIT_main.pretty/, 3dmodels/
│   │   ├── output/             # PDF схеми й шарів, BOM, iBOM, STEP, Gerber ZIP, Assembly ZIP, рендери
│   │   └── README.md
│   ├── cab_screen_v2/          # Кабінний прилад: екран 3,5", ручка, LTE, GNSS, 5 В USB-C
│   └── archive/                # Попередня архітектура 2 + 2: axle_node_v2 rev B, comm_node_v2 rev B
├── scripts/                    # Генератори схем, плат, 3D STEP, iBOM, BOM та виробничих пакетів
├── cad/                        # Корпуси: моделі FreeCAD, STEP, STL, перевірка зазорів
├── docs/                       # Специфікації, архітектура та таблиці BOM
├── .plans/                     # Чинні специфікації приладу в кабіні й корпусів
└── README.md
```

---

## Ключові характеристики основного модуля `main_module_v2` (`rev A`)

- **Плата:** `100 × 100 мм`, 4 шари, FR-4 `1,6 мм`, 5 фланцевих клемників Phoenix MC 3,5 мм (`PWR_IN` + 4 × `WHEEL_1L/1R/2L/2R`), реперні знаки `FID1–FID3`.
- **Контролер і пам'ять:** `ESP32-S3-WROOM-1U-N16R8` (зовнішня антена), Bluetooth Long Range до кабінного пристрою, `USB-C` із захистом `USBLC6-2SC6`, кнопки `RESET`/`BOOT`, світлодіоди, слот `microSD` (`Molex 47219-2001`).
- **Вібрація (4 канали, 2 осі):** датчики детонації → `PESD15VL1BA` + `100 нФ C0G` + `BAV199` → 2 × `MCP6022` → 2 × 24-біт стерео АЦП `PCM1808` (`I2S`).
- **Температура (4 канали, 2 осі):** 4 термопари типу K → 2 × 16-біт АЦП `ADS1118` (`SPI`).
- **Живлення `9–36 В`:** повільний запобіжник `2A T/125V` (Nano2), `SS310`, TVS `SMCJ36CA` → понижувач `TPS54360B` (`5V_MOD`) → `TLV1117LV33` (`3V3`), контроль напруги `TLV6700`, посадкове місце під іоністор (`C58`, `D12`, `R53` — DNP).
- **Виробництво та монтаж:** у JLCPCB замовляємо лише плати й трафарет (PCBA в Україну не доставляється); монтаж — ручна пайка за `iBOM` або контрактний монтаж в Україні за пакетом `main_module_v2_revA_assembly.zip`.

---

## Перегенерація та перевірка (`main_module_v2`)

Команди запускати з теки `hardware/v2/`.

```bash
# 1. Перегенерувати схему й перевірити нетлист
python scripts/gen_main_module_v2.py

# 2. Перевірити ERC схеми
kicad-cli sch erc --severity-all kicad/main_module_v2/main_module_v2.kicad_sch

# 3. Оновити готову плату під зміни схеми (через Python із KiCad)
python scripts/gen_main_module_v2_pcb.py update

# 4. Повна перевірка DRC та відповідності схемі
kicad-cli pcb drc --severity-all --schematic-parity --refill-zones kicad/main_module_v2/main_module_v2.kicad_pcb

# 5. Вивантажити Gerber, пакет для монтажу в Україні, iBOM та оновити BOM-таблицю
python scripts/make_jlc_files.py main_module_v2
python scripts/make_assembly_files.py
python scripts/make_ibom.py
python scripts/make_kit_bom.py
```

Детальні інструкції та команди для кожної окремої плати наведено у відповідних `README.md` (`kicad/main_module_v2/README.md`, `kicad/cab_screen_v2/README.md`, `kicad/archive/comm_node_v2/README.md`, `kicad/archive/axle_node_v2/README.md`).
