# TechBIT Firmware v2.0 (PlatformIO — MVP Вантажівка + Причеп 10 коліс)

Прошивка розроблена під нову B2B IoT-архітектуру (**Software & Hardware Spec MVP**):

```text
[Причеп: Осі 1..3] ──► C3 Node x3 (L+R Вібрація + Температура)
                             │  CAN Bus (29-bit Node-ID @ 500 kbps)
                             ▼
                    [C3 Trailer Bridge] ──(ESP-NOW LR + AES-128)──┐
                                                                  ▼
[Тягач: Передня/Задня осі] ──► C3 Node x2 ──(CAN)──────► [ESP32-S3 Master]
                                                           ├─ Rule Engine (ΔT, Вибрація, >60s, Shadow Mode)
                                                           ├─ Black Box Ring Buffer (3-5 хв -> LTE ANOMALY_BURST)
                                                           ├─ Mini LED + Код колеса (P2-L, без BLE для водія)
                                                           └─ Сервісна кнопка -> Web BLE на 15 хв (інсталятор)
```

## Ролі PlatformIO (`platformio.ini`)
- `c3_node` (`ESP32-C3`): Уніфікований осьовий вузол (однаковий бінарник для передньої/задньої осі тягача й осей причепа; 4-канальний DMA ADC1, 256-pt Hann FFT, Extended CAN ID з MAC-адреси, `REQUEST_RAW_BURST`, Heartbeat).
- `c3_trailer_bridge` (`ESP32-C3`): Бездротовий шлюз причепа (CAN → ESP-NOW LR AES-128 із CRC16, авто-виявлення при підчепленні).
- `s3_master` (`ESP32-S3-DevKitC-1 N16R8`): Мозок у кабіні (**16 MB QIO Flash + 8 MB OPI PSRAM**, `qio_opi`, `default_16MB.csv`, **без прямих аналогових датчиків!**), оцінка правил, Black Box, круглий 1.28" 240×240 GC9A01 SPI TFT HUD (буфер кадру в PSRAM із fallback на 20-рядковий band-буфер), microSD-логер (HSPI), LTE + офлайн-черга LittleFS, UTC, OTA з rollback і кнопковий Web BLE для СТО на 15 хв.
- `native_test`: Нативні Unity-тести для перевірки на ПК без підключених плат.

## Апаратна розпіновка `s3_master` (`ESP32-S3-DevKitC-1 N16R8`)
Уникає пінів Octal Flash/PSRAM (`GPIO26..37`), USB (`GPIO19..20`), UART0 (`GPIO43..44`), RGB LED (`GPIO38/48`) та strapping (`GPIO3/45/46`).

| Підсистема | Сигнал | GPIO | Примітка |
|---|---|---|---|
| **CAN (TWAI 500 kbps)** | TX / RX | `GPIO4` / `GPIO5` | Шина тягача (передні/задні осі C3) |
| **LTE-модем (UART1)** | TX / RX / PWRKEY / RESET | `GPIO41` / `GPIO40` / `GPIO39` / `GPIO21` | SIMCom / Quectel + LittleFS черга |
| **Mini LED + Зумер** | GREEN / YELLOW / RED / BUZZER | `GPIO1` / `GPIO2` / `GPIO42` / `GPIO8` | Індикація стану в кабіні |
| **Сервісна кнопка BLE** | BTN_SERVICE | `GPIO0` | Вмикає Web Bluetooth для СТО на 15 хв |
| **1.28" GC9A01 TFT (SPI2 / FSPI)** | CS / RES / DC(A0) / MOSI(SDA) / SCK / LED | `GPIO6` / `GPIO7` / `GPIO15` / `GPIO16` / `GPIO17` / `GPIO18` | Роз'єми `J2A` (3V3, GND, CS, RES) + `J2B` (DC, MOSI, SCK, LED), 40 MHz |
| **microSD на дисплеї (SPI3 / HSPI)** | CS / MOSI / MISO / SCK | `GPIO9` / `GPIO10` / `GPIO11` / `GPIO12` | Роз'єм `J3` (JST-XH 4P поруч із `J2A/J2B`), окрема шина SPI3 |

## Логування microSD, ML-ознаки та Serial CLI (`s3_master` & `c3_node`, 115200 baud)
- **Панель порогів і множників для тестування:** усі константи спрацювання гальм (`ΔT`, `°C`), множники перекосу вібрації (`1.45x / 1.50x / 1.55x / 1.65x / 2.20x`), пороги `Kurtosis / HF% / Z-score`, фільтри ям і таймери винесені з українськими коментарями на самий верх файлу [`include/techbit_config.h`](include/techbit_config.h).
- **Доменно-інваріантний ML та Auto-Baseline:** `c3_node` передає 3-й CAN-кадр `MSG_AXLE_ML_FEATURES (0x05)` (`kurtosis`, `hfEnergy`, `bandLow`, `tonality`), а `s3_master` автоматично вивчає норму авто (**Hyundai Santa Fe / Кросовер** або **Фура 40 т**) і заморожує її при аномалії.
- **Шляхи на microSD:**
  - `/techbit/telemetry.csv` — щосекундні знімки активних вузлів (температура, вібрація, частоти + `kurt_l/r`, `hf_l/r`, `z_l/r`).
  - `/techbit/events/evt_<seq>_<wheel>.json` — миттєве збереження `ANOMALY_BURST` JSON-пакетів при переході в `SHADOW` / `YELLOW` / `RED`.
- **Команди CLI:**
  - `relearn` — скинути вивчену норму (Auto-Baseline) після ремонту або перестановки на інше авто.
  - `vehicle crossover` / `vehicle truck` — перемкнути клас авто (`Hyundai Santa Fe` / `Фура 40 т`, зберігається в NVS).
  - `log features` / `log fft` / `log raw` (`c3_node`) — перемикання USB-логів між легкими ознаками, 32-смуговим FFT та сирими 12-бітними кадрами АЦП (`rawB64`, 9 кГц).
  - `status` / `dump` — загальний стан вузлів, LTE, BLE, TFT (PSRAM/Band) та SD-карти.
  - `sd` — показати статистику microSD або повторно змонтувати (`remount()`) карту.
  - `disp` — запустити 3-секундний RGB-тест дисплея та світлодіодів.
  - `ble on` / `ble off`, `cfg <json>`, `tractor <id>`, `trailer <id>`, `sim`, `json` / `human`.

*(Попередня версія v1 збережена локально в гілці `legacy-v1-archive` → `legacy_v1_code/`.)*
