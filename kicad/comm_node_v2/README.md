# Зв'язковий вузол v2: схема і плата (ревізія A)

Плата з ESP32-S3: усе, що вміє осьовий вузол, і додатково модем LTE із SIM, радіо LoRa 868 МГц, карта microSD.

Специфікація: [`v2/docs/comm-node-v2-spec.md`](../../docs/comm-node-v2-spec.md). Що в схемі вийшло не так, як у плані, зібрано в її п. 15.

Плата: 100 × 100 мм, 4 шари, розведена. DRC без порушень, плата збігається зі схемою. Що на платі не перевірено, зібрано в п. 16 специфікації.

## Файли

| Файл | Що в ньому |
|---|---|
| `comm_node_v2.kicad_sch` | головний аркуш |
| `power.kicad_sch` | вхід 9–36 В, два понижувачі, 3V3, AVDD, VREF, контроль живлення |
| `bus_can.kicad_sch` | роз'єм BUS_OUT, трансивер CAN, ключ живлення шини |
| `afe.kicad_sch`, `temp.kicad_sch` | датчики, без змін проти осьового вузла |
| `mcu.kicad_sch` | ESP32-S3, USB-C, розширювач виводів |
| `modem.kicad_sch` | A7670E-FASE, SIM, антена LTE |
| `lora_sd.kicad_sch` | Ra-01SH і microSD |
| `comm_node_v2.kicad_pcb` | плата |
| `TechBIT_v2.pretty/` | посадкові місця модема, Ra-01SH і ключа шини |
| `output/comm_node_v2_pcb_top.png`, `_bottom.png`, `_iso.png` | вигляд плати |
| `output/comm_node_v2_pcb_layers.pdf` | чотири шари міді |
| `output/comm_node_v2_schematic.pdf` | схема для перегляду без KiCad |
| `output/comm_node_v2_bom.csv` | перелік деталей із номерами LCSC |

## Як змінювати

Файли `.kicad_sch` руками не правимо. Зміни вносимо в `v2/scripts/gen_comm_node_v2.py` і запускаємо його:

```bash
python3 v2/scripts/gen_comm_node_v2.py
```

Генератор перевіряє себе: експортує нетлист через `kicad-cli` і порівнює кожен вивід із таблицею `EXPECTED` у скрипті. Якщо хоч одне коло не збігається, він завершується з помилкою.

Перевірка правил і експорт:

```bash
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli sch erc --severity-all v2/kicad/comm_node_v2/comm_node_v2.kicad_sch
```

```bash
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli sch export pdf -o v2/kicad/comm_node_v2/output/comm_node_v2_schematic.pdf v2/kicad/comm_node_v2/comm_node_v2.kicad_sch
```

ERC проходить без помилок і попереджень.

## Плата

Файл `.kicad_pcb` руками не правимо. Посадкові місця створює `v2/scripts/gen_comm_node_v2_footprints.py`, плату — `v2/scripts/gen_comm_node_v2_pcb.py`. Скрипт плати запускаємо інтерпретатором Python із KiCad, бо потрібен модуль `pcbnew`:

```bash
/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9 v2/scripts/gen_comm_node_v2_pcb.py route
```

Етап `place` лише розставляє деталі й прокладає ручні доріжки. Етап `route` після цього віддає плату Freerouting, додає земляні переходи й заливає полігони.

Freerouting щоразу веде доріжки трохи інакше, тому повторний запуск замінить розводку. Після кожного запуску перевіряємо:

```bash
/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli pcb drc --schematic-parity --severity-all v2/kicad/comm_node_v2/comm_node_v2.kicad_pcb
```
