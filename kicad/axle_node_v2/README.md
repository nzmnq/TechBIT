# Осьовий вузол v2: проєкт KiCad

Схема і плата тестового осьового вузла TechBIT v2. Плата 68 × 68 мм, 4 шари, розведена.

## Як відкрити

1. Відкрити `axle_node_v2.kicad_pro` у KiCad 10.
2. Кореневий аркуш містить п'ять підаркушів:

| Аркуш | Що на ньому |
|---|---|
| `power` | вхід 9–36 В, захист, LMR16006X → 5V_MOD, AP2112K → 3V3_P, AVDD, VREF, з'єднання AGND і GND |
| `bus_can` | роз'єми BUS_IN і BUS_OUT, TCAN1042HV, захист від статики, термінатор JP1 + JP2 |
| `afe` | роз'єми датчиків детонації, підсилювачі заряду MCP6022, АЦП PCM1808 |
| `temp` | роз'єми термопар, два MCP9600, підтяжки I2C |
| `mcu` | ESP32-C3 Super Mini, тест-пади, монтажні отвори |

Без KiCad можна переглянути файли в `output/`: схему (`axle_node_v2_schematic.pdf`), перелік деталей (`axle_node_v2_bom.csv`), вигляд плати (`axle_node_v2_pcb_top.png`, `axle_node_v2_pcb_bottom.png`) і шари (`axle_node_v2_pcb_layers.pdf`).

## Як змінювати

Схему створює генератор `scripts/gen_axle_node_v2.py`. Файли `.kicad_sch` руками не правимо: наступний запуск генератора їх перезапише.

```bash
python3 scripts/gen_axle_node_v2.py
```

Генератор перевіряє себе: експортує нетлист через `kicad-cli` і порівнює кожен вивід із таблицею `EXPECTED` у скрипті. Якщо хоч одне коло не збігається, він завершується з помилкою.

Перевірка правил і експорт:

```bash
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli sch erc kicad/axle_node_v2/axle_node_v2.kicad_sch
```

```bash
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli sch export pdf -o kicad/axle_node_v2/output/axle_node_v2_schematic.pdf kicad/axle_node_v2/axle_node_v2.kicad_sch
```

## Плата

Плату створює `scripts/gen_axle_node_v2_pcb.py`. Його запускають інтерпретатором Python із KiCad, бо потрібен модуль `pcbnew`:

```bash
/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9 scripts/gen_axle_node_v2_pcb.py route
```

Що робить скрипт:

1. бере нетлист зі схеми;
2. розставляє деталі за таблицею координат у скрипті (режим `place` зупиняється на цьому кроці);
3. створює шар землі In1 (GND і GNDA) і зшивальні переходи;
4. віддає плату автотрасувальнику Freerouting і забирає результат;
5. додає полігони землі на решті шарів і зберігає плату.

Для трасування потрібні Java і `freerouting-2.6.0.jar`. Шляхи до них задають змінні `JAVA` і `FREEROUTING_JAR`.

Freerouting щоразу веде доріжки трохи інакше, тому повторний запуск замінить розводку на іншу. Перезапускати його варто лише після зміни схеми або розміщення, і щоразу перевіряти результат:

```bash
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --schematic-parity kicad/axle_node_v2/axle_node_v2.kicad_pcb
```

Якщо плату правити руками в KiCad, генератор більше не запускати: він перезапише правки.

## Власні бібліотеки

- `TechBIT_v2.kicad_sym` — символи PCM1808, MCP9600, TCAN1042HV, BAV199, ESP32-C3 Super Mini й шини живлення.
- `TechBIT_v2.pretty` — посадкове місце ESP32-C3 Super Mini. Контур модуля приблизний: перед розводкою звірити з модулем.

Специфікація вузла: `docs/v2/axle-node-v2-spec.md`.
