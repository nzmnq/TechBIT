# Зв'язковий вузол v2: схема і плата (ревізія B)

> **Архів.** Плата попередньої архітектури `2 + 2`, її не розвиваємо. Чинна — [`main_module_v2`](../../main_module_v2/README.md). Команди нижче запускають із теки `hardware/v2/`. Генератори досі пишуть у `kicad/comm_node_v2/`, а не в `kicad/archive/comm_node_v2/`: повторний запуск створить нову теку й файлів в архіві не змінить.

Плата з ESP32-S3: усе, що вміє осьовий вузол, і додатково модем LTE із SIM та карта microSD. Радіо LoRa в ревізії B знято, слот карти перенесено на верхній бік у лівий нижній кут.

Специфікація: [`docs/comm-node-v2-spec.md`](../../../docs/comm-node-v2-spec.md). Ревізію B описано в її п. 18, ревізію A, з якої зроблено плату, — у п. 15 і 16.

Плата: 100 × 100 мм, 4 шари, розведена. DRC без помилок, плата збігається зі схемою. Що на платі не перевірено, зібрано в п. 16 і 18 специфікації.

## Файли

| Файл | Що в ньому |
|---|---|
| `comm_node_v2.kicad_sch` | головний аркуш |
| `power.kicad_sch` | вхід 9–36 В, два понижувачі, 3V3, AVDD, VREF, контроль живлення |
| `bus_can.kicad_sch` | роз'єм BUS_OUT, трансивер CAN, ключ живлення шини |
| `afe.kicad_sch`, `temp.kicad_sch` | датчики, без змін проти осьового вузла |
| `mcu.kicad_sch` | ESP32-S3, USB-C, розширювач виводів |
| `modem.kicad_sch` | A7670E-FASE, SIM, антена LTE |
| `sd.kicad_sch` | карта microSD |
| `comm_node_v2.kicad_pcb` | плата |
| `TechBIT_v2.pretty/` | посадкові місця модема і ключа шини |
| `output/comm_node_v2_pcb_top.png`, `_bottom.png`, `_iso.png` | вигляд плати |
| `output/comm_node_v2_pcb_layers.pdf` | чотири шари міді |
| `output/comm_node_v2_schematic.pdf` | схема для перегляду без KiCad |
| `output/comm_node_v2_bom.csv` | перелік деталей із номерами LCSC |

## Як змінювати схему

Файли `.kicad_sch` руками не правимо. Зміни вносимо в `scripts/gen_comm_node_v2.py` і запускаємо його з кореня репозиторію:

```bash
python3 scripts/gen_comm_node_v2.py
```

Генератор перевіряє себе: експортує нетлист через `kicad-cli` і порівнює кожен вивід із таблицею `EXPECTED` у скрипті. Якщо хоч одне коло не збігається, він завершується з помилкою.

Поза macOS шляхи до KiCad задають змінні середовища `KICAD_CLI` (шлях до `kicad-cli`), `KICAD_SYMBOL_DIR` і `KICAD_FOOTPRINT_DIR` (теки `symbols` і `footprints` з KiCad). У командах нижче `kicad-cli` — це той самий файл: на macOS `/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`, на Windows `C:\Program Files\KiCad\10.0\bin\kicad-cli.exe`.

Перевірка правил і експорт:

```bash
kicad-cli sch erc --severity-all kicad/archive/comm_node_v2/comm_node_v2.kicad_sch
```

```bash
kicad-cli sch export pdf -o kicad/archive/comm_node_v2/output/comm_node_v2_schematic.pdf kicad/archive/comm_node_v2/comm_node_v2.kicad_sch
```

ERC проходить без помилок і попереджень.

## Плата

Файл `.kicad_pcb` руками не правимо. Скрипти плати запускаємо інтерпретатором Python із KiCad, бо потрібен модуль `pcbnew`: на macOS це `python3` усередині `KiCad.app`, на Windows `C:\Program Files\KiCad\10.0\bin\python.exe`.

Плату ревізії B зроблено з готової плати ревізії A, без нової розводки:

```bash
python scripts/comm_node_v2_revb_patch.py
```

Скрипт бере плату ревізії A з git (коміт `0b711c0`), знімає LoRa, переносить слот microSD нагору, веде три лінії карти до нового місця й перезаливає полігони. Решту доріжок він не чіпає, а нові веде за сталими правилами, тому повторний запуск дає ту саму розводку. Потрібен `numpy`, він є в Python із KiCad 10.

Посадкові місця створює `scripts/gen_comm_node_v2_footprints.py`. Скрипт `scripts/gen_comm_node_v2_pcb.py` будує плату з нуля: етап `place` розставляє деталі за таблицею (її оновлено під ревізію B) і прокладає ручні доріжки, етап `route` віддає плату Freerouting. Freerouting щоразу веде доріжки інакше, тому `route` замінить усю розводку; для ревізії B його не запускали.

Після кожної зміни плати перевіряємо:

```bash
kicad-cli pcb drc --schematic-parity --severity-all kicad/archive/comm_node_v2/comm_node_v2.kicad_pcb
```

У KiCad 10.0.9 DRC показує два попередження `lib_footprint_mismatch` для U5 і U15: копія TSSOP-14 на платі відрізняється від бібліотеки цієї версії. Інших зауважень немає.
