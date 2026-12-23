# Осьовий вузол v2: проєкт KiCad

> **Архів.** Плата попередньої архітектури `2 + 2`, її не розвиваємо. Чинна — [`main_module_v2`](../../main_module_v2/README.md). Команди нижче запускають із теки `hardware/v2/`. Генератори досі пишуть у `kicad/axle_node_v2/`, а не в `kicad/archive/axle_node_v2/`: повторний запуск створить нову теку й файлів в архіві не змінить.

Схема і плата тестового осьового вузла TechBIT v2. Плата 74 × 74 мм, 4 шари, односторонній монтаж SMD на `F.Cu` (JLCPCB Economic PCBA), розведена.

## Як відкрити

1. Відкрити `axle_node_v2.kicad_pro` у KiCad 10.
2. Кореневий аркуш містить п'ять підаркушів:

| Аркуш | Що на ньому |
|---|---|
| `power` | вхід 9–36 В, захист, LMR16006X → 5V_MOD, AP2112K → 3V3_P, AVDD, VREF, суцільна земля GND |
| `bus_can` | роз'єми BUS_IN і BUS_OUT, TCAN1042HV, захист від статики, термінатор JP1 + JP2 |
| `afe` | роз'єми датчиків детонації, підсилювачі заряду MCP6022, АЦП PCM1808 |
| `temp` | роз'єми термопар, два MCP9600, підтяжки I2C |
| `mcu` | ESP32-C3 Super Mini, перемички живлення J7 і JP3, тест-пади, монтажні отвори |

Без KiCad можна переглянути файли в `output/`: схему (`axle_node_v2_schematic.pdf`), перелік деталей (`axle_node_v2_bom.csv`), вигляд плати (`axle_node_v2_pcb_iso.png`, `axle_node_v2_pcb_top.png`, `axle_node_v2_pcb_bottom.png`) і шари (`axle_node_v2_pcb_layers.pdf`).

## Як змінювати

Схему створює генератор `scripts/gen_axle_node_v2.py`. Файли `.kicad_sch` руками не правимо: наступний запуск генератора їх перезапише.

```bash
python3 scripts/gen_axle_node_v2.py
```

Генератор перевіряє себе: експортує нетлист через `kicad-cli` і порівнює кожен вивід із таблицею `EXPECTED` у скрипті. Якщо хоч одне коло не збігається, він завершується з помилкою.

Перевірка правил і експорт:

```bash
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli sch erc kicad/archive/axle_node_v2/axle_node_v2.kicad_sch
```

```bash
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli sch export pdf -o kicad/archive/axle_node_v2/output/axle_node_v2_schematic.pdf kicad/archive/axle_node_v2/axle_node_v2.kicad_sch
```

## Плата

Плату створює `scripts/gen_axle_node_v2_pcb.py`. Його запускають інтерпретатором Python із KiCad, бо потрібен модуль `pcbnew`:

```bash
/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9 scripts/gen_axle_node_v2_pcb.py route
```

Що робить скрипт:

1. бере нетлист зі схеми;
2. розставляє всі 129 компонентів на `F.Cu` за таблицею координат у скрипті (режим `place` зупиняється на цьому кроці);
3. створює суцільний полігон землі `GND` на `In1.Cu` (без перерізання на `GNDA`), 5 теплових переходів під кожним EP `U6`/`U8` (`MCP9600`) і зшивальні переходи;
4. жорстко пре-трасує і блокує критичні траси (`/power/SW`, `/power/CB`, `/power/FB`, `/power/+5V3`, `+24V_BUS`, диференційну пару `CANH/CANL`, `SHIELD`);
5. віддає плату автотрасувальнику Freerouting 2.6 і забирає результат, розширюючи вузькі сегменти до `>= 0,2 мм`;
6. додає полігони `GND` на `F.Cu`, `In2.Cu` і `B.Cu`, виконує автоперевірку геометрії `verify_layout()` і зберігає плату.

Для трасування потрібні Java і `freerouting-2.6.0.jar`. Шляхи до них задають змінні `JAVA` і `FREEROUTING_JAR`.

Freerouting щоразу веде доріжки трохи інакше, тому повторний запуск замінить розводку на іншу. Перезапускати його варто лише після зміни схеми або розміщення, і щоразу перевіряти результат:

```bash
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --schematic-parity --severity-all kicad/archive/axle_node_v2/axle_node_v2.kicad_pcb
```

Якщо плату правити руками в KiCad, генератор більше не запускати: він перезапише правки.

## Файли для JLCPCB

```bash
python3 scripts/make_jlc_files.py
```

Скрипт кладе в `output/`:

| Файл | Куди в замовленні |
|---|---|
| `axle_node_v2_revB_gerbers.zip` | Gerber і свердління: завантажити на першому кроці (4 шари, 74 × 74 мм) |
| `jlcpcb/axle_node_v2_bom_jlc.csv` | BOM для PCB Assembly: 39 рядків, 99 деталей, кожна з номером LCSC |
| `jlcpcb/axle_node_v2_cpl_jlc.csv` | CPL (файл розміщення) для PCB Assembly |

Завод монтує лише SMD на верхньому боці. Клемники `J1–J6`, перемичку `J7` і модуль `U7` паяємо самі, `L2` не встановлюється.

Номери LCSC і типи деталей задає таблиця `PARTS` у `scripts/gen_axle_node_v2.py`. Наявність на складі перевірено 2026-12-09; перед замовленням JLCPCB покаже актуальну. Кути в CPL виправлено типовими поправками під бібліотеку JLCPCB (SOT-23, SOIC, TSSOP, QFN), тому розміщення мікросхем і діодів треба перевірити в переглядачі JLCPCB перед оплатою.

## Власні бібліотеки

- `TechBIT_v2.kicad_sym` — символи PCM1808, MCP9600, TCAN1042HV, BAV199, ESP32-C3 Super Mini й шини живлення.
- `TechBIT_v2.pretty` — посадкове місце ESP32-C3 Super Mini. Контур модуля приблизний: перед розводкою звірити з модулем.

Специфікація вузла: `docs/axle-node-v2-spec.md`.
