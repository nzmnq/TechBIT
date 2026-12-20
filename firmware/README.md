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
- `c3_node` (`ESP32-C3`): Уніфікований осьовий вузол (однаковий бінарник для передньої/задньої осі тягача й осей причепа; DMA ADC1 лише по розведених каналах, 256-pt Hann FFT, Extended CAN ID з MAC-адреси, `REQUEST_RAW_BURST`, Heartbeat).
- `c3_trailer_bridge` (`ESP32-C3`): Бездротовий шлюз причепа (CAN → ESP-NOW LR AES-128 із CRC16, авто-виявлення при підчепленні).
- `s3_master` (`ESP32-S3-DevKitC-1 N16R8`): Мозок у кабіні (**16 MB QIO Flash + 8 MB OPI PSRAM**, `qio_opi`, `default_16MB.csv`, **без прямих аналогових датчиків!**), оцінка правил, Black Box, круглий 1.28" 240×240 GC9A01 SPI TFT HUD (буфер кадру в PSRAM із fallback на 20-рядковий band-буфер), microSD-логер (HSPI), LTE + офлайн-черга LittleFS, UTC, OTA з rollback і кнопковий Web BLE для СТО на 15 хв.
- `main_module_v2` (`ESP32-S3-WROOM-1U-N16R8`): основний модуль v2 на 4 колеса під плату [`hardware/v2/kicad/main_module_v2`](../hardware/v2/kicad/main_module_v2/README.md) — 2 × `PCM1808`, 4 термопари K на 2 × `ADS1118`, microSD (SDMMC 1-bit + MOSFET), двобічний Bluetooth 5.0 Long Range (протокол v3, AES-128-CCM: шле `ModulePacketV3` 90 Б з `alarmId` і геометрією осей, приймає `CabPacketV3` 46 Б із часом UTC, швидкістю GNSS і підтвердженнями). На платі rev A ще не перевірено.
- `cab_screen_v2` (`ESP32-S3-WROOM-1-N8R2`, 8 МБ QIO Flash / 2 МБ QSPI PSRAM, два OTA-розділи по 3 МБ): кабінний прилад під нову плату [`hardware/v2/kicad/cab_screen_v2`](../hardware/v2/kicad/cab_screen_v2/README.md) — екран 3,5" IPS SPI `ST7796` 480×320, **LVGL 9** з українськими шрифтами IBM Plex Sans, поворотна ручка-енкодер і кнопка, активний базер, двобічний BLE 5 LR (AES-128-CCM), модем LTE+GNSS `A7670E` (лише LTE `AT+CNMP=38`) і двокільцева черга у LittleFS (`alarm.bin` + `state.bin`). Логіка (`TechBitCabLogic`) і UI (`TechBitCabUi`) також збираються у ПК-симуляторі [`sim/cab_screen/`](sim/cab_screen/README.md). На платі rev A ще не перевірено.
- `cab_unit_v2` (`ESP32-S3`): попередня кабінна роль під круглий екран `GC9A01` (лишається як запас, доки не прийдуть плати `cab_screen_v2`).
- `native_test`: Нативні Unity-тести для перевірки на ПК без підключених плат (DSP, CAN, Type-K, AES-128-CCM RFC 3610, BLE v2/v3, `RuleEngine`, `TechBitCabLogic`).

## Перемикачі заліза (перший MVP)
Плати першого MVP мають менше заліза, ніж закладено в прошивці, тому відсутні вузли вимикаються прапорцями `-D` у `platformio.ini` (значення за замовчуванням у `include/techbit_config.h` — `1`):

| Прапорець | Оточення | MVP | Що вимикає |
|---|---|---|---|
| `TECHBIT_ENABLE_TEMP` | `c3_node`, `s3_master`, `c3_trailer_bridge` | `0` | Усю температурну логіку v1 (правила ΔT/°C, NVS-пороги температури та блок `TEMP` / `NO TEMP SENSOR` на круглому дисплеї); v1 працює суто по вібрації |
| `ENABLE_SHT40` | `c3_node` | `0` | I2C-опитування `SHT40` і бібліотеку `Wire` (не блокує DMA, звільняє синій LED на `GPIO8`) |
| `TECHBIT_ENABLE_LTE` | `s3_master` | `0` | LTE-модем на UART1 і чергу `LittleFS`; час у логах тоді рахується від увімкнення (`1970-01-01…`) |
| `TECHBIT_ENABLE_STATUS_LEDS` | `s3_master` | `0` | Світлодіоди на `GPIO1/2/42` |
| `TECHBIT_ENABLE_BUZZER` | `s3_master` | `0` | Зумер на `GPIO8` |
| `TECHBIT_NODE_HAS_RIGHT_VIB` | `c3_node` | `0` | Другий п'єзоканал (`GPIO3`), його буфери й дублювання DSP; права сторона дзеркалиться лише під час відправки з прапорцем `FLAG_RIGHT_OPEN` |
| `TECHBIT_NODE_HAS_NTC` | `c3_node` | `0` | Аналогові NTC (`GPIO0/4`) |

При `0` відповідні піни в `include/board_pins.h` не оголошуються взагалі, тож прошивка не може їх випадково смикати. `Serial` на `s3_master` іде через вбудований USB (`ARDUINO_USB_CDC_ON_BOOT=1`), тим самим портом, яким плата шиється.

## Апаратна розпіновка `s3_master` (`ESP32-S3-DevKitC-1 N16R8`)
Уникає пінів Octal Flash/PSRAM (`GPIO26..37`), USB (`GPIO19..20`), UART0 (`GPIO43..44`), RGB LED (`GPIO38/48`) та strapping (`GPIO3/45/46`).

| Підсистема | Сигнал | GPIO | Примітка |
|---|---|---|---|
| **CAN (TWAI 500 kbps)** | TX / RX | `GPIO4` / `GPIO5` | Шина тягача (передні/задні осі C3) |
| **LTE-модем (UART1)** | TX / RX / PWRKEY / RESET | `GPIO41` / `GPIO40` / `GPIO39` / `GPIO21` | SIMCom / Quectel + LittleFS черга. **На платі `S3_Master_Hub` rev 1.0 не розведено**, `TECHBIT_ENABLE_LTE=0` |
| **Mini LED + Зумер** | GREEN / YELLOW / RED / BUZZER | `GPIO1` / `GPIO2` / `GPIO42` / `GPIO8` | Індикація стану в кабіні. **На платі rev 1.0 не розведено**, `TECHBIT_ENABLE_STATUS_LEDS=0`, `TECHBIT_ENABLE_BUZZER=0` |
| **Сервісна кнопка BLE** | BTN_SERVICE | `GPIO0` | Вмикає Web Bluetooth для СТО на 15 хв |
| **1.28" GC9A01 TFT (SPI2 / FSPI)** | CS / RES / DC(A0) / MOSI(SDA) / SCK / LED | `GPIO6` / `GPIO7` / `GPIO15` / `GPIO16` / `GPIO17` / `GPIO18` | Роз'єми `J2A` (3V3, GND, CS, RES) + `J2B` (DC, MOSI, SCK, LED), 40 MHz |
| **microSD на дисплеї (SPI3 / HSPI)** | CS / MOSI / MISO / SCK | `GPIO9` / `GPIO10` / `GPIO11` / `GPIO12` | Роз'єм `J3` (JST-XH 4P поруч із `J2A/J2B`), окрема шина SPI3 |

## Логування microSD та Serial CLI (`s3_master`, 115200 baud)
- **Шляхи на microSD:**
  - `/techbit/log_<boot/100>/telemetry_b<boot>.csv` — щосекундні знімки активних вузлів, окремий файл на кожне ввімкнення, по 100 ввімкнень на теку (`<boot>` — лічильник увімкнень із NVS, бо годинника реального часу в блоці немає) (`utc_iso, uptime_ms, severity, wheel_code, node_id, slot, from_trailer, temp_l_c, temp_r_c, vib_l_mms, vib_r_mms, freq_l_hz, freq_r_hz, flags`).
  - `/techbit/system.log` — рядок `boot,uptime_ms,повідомлення` на кожне ввімкнення та перемонтування картки.
  - `/techbit/events/evt_b<boot>_<seq>_<wheel>.json` — миттєве збереження `ANOMALY_BURST` JSON-пакетів при переході в `SHADOW` / `YELLOW` / `RED`.
- **Команди CLI:**
  - `status` / `dump` — загальний стан вузлів, LTE, BLE, TFT (PSRAM/Band) та SD-карти.
  - `map <nodeId> <1..5> [L|R]` — прив'язати вузол до осі й зберегти в NVS (`1` = T1 передня, `2` = T2 задня, `3..5` = P1..P3 причеп), напр. `map C3_A1B2C3 1`. Без прив'язки перший вузол, що вийшов на зв'язок, стає T1.
    - `L` / `R` — модуль з одним датчиком (один п'єзо + один `SHT40`), що стоїть на лівому чи правому колесі. Два такі модулі на одній осі (`map C3_AAAAAA 1 L` і `map C3_BBBBBB 1 R`) головний блок оцінює як одну вісь: працюють різниця температур ліво/право, порівняння вібрації та код колеса `T1-L` / `T1-R`. Поки напарник не на зв'язку, модуль оцінюється сам за абсолютними порогами.
  - `sd` — показати статистику microSD або повторно змонтувати (`remount()`) карту; якщо картка відпала, блок сам пробує змонтувати її кожні 30 с.
  - `disp` — запустити 3-секундний RGB-тест дисплея та світлодіодів.
  - `ble on` / `ble off`, `cfg <json>`, `tractor <id>`, `trailer <id>`, `sim`, `json` / `human`.

*(Попередня версія v1 збережена в гілці `legacy-v1-archive` → `legacy_v1_code/`.)*
