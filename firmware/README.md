# Прошивка TechBIT

PlatformIO, C++17. Один проєкт збирає прошивку для всіх плат, на кожну плату є своє оточення. Версію задає `kFirmwareVersion` у [`include/techbit_config.h`](include/techbit_config.h), а для `cab_screen_v2` окремо `kCabFwVersion` у [`main_cab_screen_v2.cpp`](src/cab_screen_v2/main_cab_screen_v2.cpp). Поточну показує команда `status`.

> **Стан:** усі оточення збираються, тести на комп'ютері проходять. `c3_node` і `s3_master` їздили на Hyundai Santa Fe. `main_module_v2`, `cab_screen_v2` і `c3_node_v1_1` на своїх платах ще не перевірено: плат немає.

## Як усе влаштовано

**v2, фура.** По одному модулю на тягач і причіп, один прилад у кабіні. Правила тривог рахує модуль на рамі, кабіна показує результат і передає його далі.

```text
[Тягач: main_module_v2]  ──┐  BLE 5 Long Range, AES-128-CCM
                           ├──────────────► [cab_screen_v2] ──LTE──► tools/cab_ingest
[Причіп: main_module_v2] ──┘  час і швидкість назад
```

**v1, легковик.** Вузол біля колеса рахує ознаки вібрації, головний блок у кабіні оцінює правила.

```text
[c3_node] × N ──CAN 500 кбіт/с──► [s3_master] ──► екран GC9A01, microSD, USB
```

Причіп у v1 мав під'єднуватися через `c3_trailer_bridge` (CAN → ESP-NOW LR). У v2 міст не потрібен.

## Оточення

| Оточення | Плата | Що робить |
|---|---|---|
| `main_module_v2` | [`main_module_v2`](../hardware/v2/kicad/main_module_v2/README.md), ESP32-S3-WROOM-1U-N16R8 | 4 колеса: вібрація через 2 × `PCM1808`, 4 термопари K через 2 × `ADS1118`, правила тривог, запис на microSD, BLE Long Range (шле `ModulePacketV3`, приймає `CabPacketV3`) |
| `cab_screen_v2` | [`cab_screen_v2`](../hardware/v2/kicad/cab_screen_v2/README.md), ESP32-S3-WROOM-1-N8R2 | Екран 3,5" `ST7796` на LVGL 9, ручка, кнопка, базер, BLE, модем LTE і GNSS `A7670E`, черга у флешпам'яті, OTA у два розділи |
| `c3_node_v1_1` | [модуль осі v1.1](../hardware/v1.1/README.md), ESP32-C3 SuperMini | Те саме, що `c3_node`, але для двох коліс: ліве на `GPIO2`, праве на `GPIO3` |
| `c3_node` | [`Wheel_Sensor_Amplifier`](../hardware/archive/v1/README.md), ESP32-C3 SuperMini | Одне колесо, лише вібрація: FFT на 256 точок, раз на секунду ознаки в CAN |
| `s3_master` | [`S3_Master_Hub`](../hardware/archive/v1/README.md), ESP32-S3-DevKitC-1 N16R8 | Правила, чорна скринька, круглий екран `GC9A01`, microSD, налаштування через Web Bluetooth на 15 хвилин |
| `cab_unit_v2` | макет на ESP32-S3-DevKitC-1 | Попередній прилад у кабіні з круглим екраном. Лишається запасним, доки немає плат `cab_screen_v2` |
| `c3_trailer_bridge` | ESP32-C3 | Шлюз причепа для v1 |
| `native_test` | комп'ютер | Тести без плати: DSP, CAN, термопари, шифрування, пакети BLE, правила, логіка кабіни |

## Зібрати, прошити, перевірити

Команди запускати з `firmware/`. Якщо термінал не знає команди `pio`, вона лежить у `~/.platformio/penv/bin/pio`.

```bash
pio test -e native_test
```

```bash
pio run
```

`pio run` збирає всі плати, перший раз це довго. Одну плату прошиває така команда:

```bash
pio run -e main_module_v2 -t upload
```

```bash
pio device monitor
```

Плата шиється й відповідає через один роз'єм USB, 115200 бод. До USB-C на `main_module_v2` дістаються лише зі знятою кришкою корпусу.

Без плат прошивку можна запустити двома способами:

- [`tools/device_sim`](../tools/device_sim/README.md): уся система разом, з фурою й несправностями;
- [`sim/cab_screen`](sim/cab_screen/README.md): лише екран кабіни.

## Перше налаштування v2

Усе вводять у монітор порту. Налаштування лишаються в пам'яті плати після вимкнення.

1. **Ключ парку.** Однаковий ключ на обох модулях і в кабіні: 32 шістнадцяткові символи. Без нього модуль нічого не передає, а кабіна нічого не приймає.

   ```text
   set fleetkey <32 hex>
   ```

   Команда відповідає коротким відбитком ключа (`fp=…`). Він має збігтися на всіх трьох платах. Сам ключ у репозиторій, чат чи скриншот не кладіть.

2. **Модуль тягача.** Номер машини має до 7 символів: латиниця, цифри, `_`, `.`, `-`.

   ```text
   role tractor
   asset TR_001
   ```

3. **Модуль причепа.** `role trailer` сам ставить три осі з датчиками на другій і третій, бо перша, з боку тягача, підйомна. Для іншої машини задайте осі вручну: скільки всього, яка на клемниках `1L/1R`, яка на `2L/2R`.

   ```text
   role trailer
   asset TL_042
   set axles 3 2 3
   ```

   Модуль, налаштований старою прошивкою, пам'ятає осі 1 і 3. Йому теж потрібна команда `set axles 3 2 3`.

4. **Кабіна.** Кабіні вказують, які модулі свої. ID модуля стоїть у першому рядку його `status`: з `M2_A1B2C3` сюди йде `A1B2C3`.

   ```text
   set tractor A1B2C3
   set trailer D4E5F6
   ```

5. **Сервер.** Ключ плати видає [`cab_ingest`](../tools/cab_ingest/README.md) у розділі «Борти і OTA». Після `cert load` вставте кореневий сертифікат у форматі PEM: доки його немає, на адресу `https://` кабіна нічого не надсилає.

   ```text
   set url https://<ваш-сервер>/api/ingest
   set devkey <ключ плати>
   cert load
   ```

   APN модем бере сам. Якщо не виходить, його задає `set apn <назва>`.

6. **Перевірка.** `status` на кожній платі. `diag` на модулі подає тестовий сигнал у датчики вібрації й показує обірваний кабель, але працює лише від бортової мережі: з одного USB аналогова частина вимкнена.

Після заміни підшипника, маточини чи датчика надішліть `relearn`. Норма колеса вчиться першу годину руху, далі не змінюється, і без цієї команди модуль порівнюватиме нову деталь зі старою. `s3_master` норми не зберігає й вчить її після кожного ввімкнення.

## Команди

Однакові для `main_module_v2` і `s3_master`:

| Команда | Що робить |
|---|---|
| `status` | Стан плати |
| `json` / `human` | Формат виводу: рядки JSON або текст |
| `ack` | Зняти тривогу, яка вже минула, але ще тримається на екрані |
| `relearn` | Забути норму коліс і вчити заново |
| `vehicle crossover` / `vehicle truck` | Клас машини; норму теж скидає |
| `shadow on` / `shadow off` | Тихий запис ранніх відхилень, водій їх не бачить |
| `pilot silent on` / `pilot silent off` | Пробний режим: події пишуться, екран лишається зеленим |
| `cfg <json>` | Змінити пороги |
| `time <секунди Unix>` | Виставити час |
| `sd` | Стан картки. Якщо її не видно, підключити ще раз |

Решта залежить від плати:

| Плата | Команди |
|---|---|
| `main_module_v2` | `role tractor\|trailer`, `asset <ID>`, `set axles <усього> <вісь 1> <вісь 2>`, `set fleetkey <32 hex>`, `clear fleetkey`, `diag`, `selftest crypto` |
| `cab_screen_v2` | `status`, `json`, `human`, `set fleetkey`, `set tractor <hex>`, `set trailer <hex\|none>`, `set url`, `set devkey`, `set apn`, `cert load`, `ota status`, `selftest`, `selftest crypto`, `demo on\|off`, `factory` (стирає налаштування й чергу) |
| `s3_master` | `map`, `tractor <ID>`, `trailer <ID\|none>`, `ble on\|off`, `disp` (перевірка екрана, 3 с), `sim` (тестова подія), `dump` |
| `c3_node`, `c3_node_v1_1` | `status`, `json`, `human`, `slot <0..5>`, `rate <60..2000>` (період виводу, мс), `log features\|fft\|raw` |
| `cab_unit_v2` | `status`, `json`, `human`, `ack`, `disp`, `set fleetkey`, `clear fleetkey`, `trailer <ID\|auto>`, `selftest crypto` |

`log …` на `s3_master` команду лише підтверджує. Режим запису перемикають на самому вузлі `c3_node`.

Прив'язка вузлів на `s3_master`:

- `map <nodeId> <1..5> [L|R]` — прив'язати вузол до осі й зберегти в NVS (`1` = T1 передня, `2` = T2 задня, `3..5` = P1..P3 причеп), напр. `map C3_A1B2C3 1`. Прив'язати треба кожен вузол: сам він осі не отримує, у `status` стоїть `UNMAPPED`. Прив'язати можна лише вузол, який уже видно на шині.
  - `L` / `R` — модуль з одним датчиком (один п'єзо + один `SHT40`), що стоїть на лівому чи правому колесі. Два такі модулі на одній осі (`map C3_AAAAAA 1 L` і `map C3_BBBBBB 1 R`) головний блок оцінює як одну вісь: працюють різниця температур ліво/право, порівняння вібрації та код колеса `T1-L` / `T1-R`. Поки напарник не на зв'язку, модуль оцінюється сам за абсолютними порогами.

## Пороги (`cfg <json>`)

Надсилати можна лише ті поля, які змінюються, наприклад `cfg {"temp_warn_c":75,"yellow_confirm_sec":30}`. Значення поза межами плата мовчки пропускає.

| Ключ | Заводське | Межі | Що означає |
|---|---|---|---|
| `temp_warn_c` | 70 | 40–140 | Жовтий, коли колесо немає з чим порівняти, °C |
| `temp_crit_c` | 95 | 60–160 | Червоний, якщо колесо таке гаряче й помітно гарячіше за інші, °C |
| `axle_temp_delta_warn_c` / `axle_temp_delta_crit_c` | 18 / 35 | 8–60 / 15–80 | Різниця лівого й правого колеса, °C |
| `cross_axle_delta_warn_c` / `cross_axle_delta_crit_c` | 30 / 50 | 10–80 / 20–120 | Вісь гарячіша за іншу вісь, °C |
| `even_heat_warn_c` / `even_heat_crit_c` | 120 / 140 | 80–180 / 90–220 | Рівно гарячі всі колеса, °C |
| `vib_warn_rms` / `vib_crit_rms` | 3,5 / 6,5 | 0,5–20 / 1–30 | Вібрація, мм/с |
| `vib_warn_ratio` | 2,2 | 1,3–6 | У скільки разів колесо гучніше за пару |
| `shadow_vib_ratio` | 1,65 | 1,2–5 | Те саме для тихого запису |
| `kurtosis_warn` | 5,5 | 3,5–15 | Різкість ударів, ознака підшипника |
| `hf_energy_warn` | 0,80 | 0,3–0,95 | Частка високих частот |
| `z_score_warn` / `z_score_crit` | 3,5 / 6 | 2–10 / 3–15 | Відхилення від власної норми колеса, σ |
| `baseline_min_samples` | 120 | 10–600 | Скільки секунд руху вчити норму, перш ніж порівнювати з нею |
| `yellow_confirm_sec` | 60 | 5–300 | Скільки триває відхилення до жовтого, с |

Ще є перемикачі `true` / `false`: `temp_rules_enabled`, `auto_baseline_enabled`, `shadow_mode`, `silent_pilot`. Клас машини: `"vehicle_class":"truck"` або `"crossover"`. Час підтвердження червоного (5 с) командою не змінити, він заданий у коді.

Що гарячіші колеса, то більшу різницю правила вважають нормальною: на кожен градус холоднішого колеса чи осі понад 40 °C до порогу різниці додається 0,35 °C.

**Межі температури оціночні, на фурі їх не міряли.** Правила лежать у [`lib/TechBitRules`](lib/TechBitRules), усі сталі з поясненнями в [`techbit_config.h`](include/techbit_config.h). Нові значення спершу варто прогнати через [`tools/replay`](../tools/replay/README.md).

У `c3_node` і `s3_master` температуру вимкнено прапорцем `TECHBIT_ENABLE_TEMP=0`, тому на v1 працюють лише пороги вібрації.

## Записи на microSD

`main_module_v2` пише в `/techbit/log_<boot/100>/telemetry_v2_b<boot>.csv`, події в `/techbit/events/evt_v2_b<boot>_<номер>_<колесо>.json`, запуски й збої в `/techbit/system.log`. `<boot>` — лічильник увімкнень: власного годинника плати не мають.

`s3_master`:

- `/techbit/log_<boot/100>/telemetry_b<boot>.csv` — щосекундні знімки активних вузлів, окремий файл на кожне ввімкнення, по 100 ввімкнень на теку (`utc_iso, uptime_ms, severity, wheel_code, node_id, slot, from_trailer, temp_l_c, temp_r_c, vib_l_mms, vib_r_mms, freq_l_hz, freq_r_hz, flags`).
- `/techbit/system.log` — рядок `boot,uptime_ms,повідомлення` на кожне ввімкнення та перемонтування картки.
- `/techbit/events/evt_b<boot>_<seq>_<wheel>.json` — миттєве збереження `ANOMALY_BURST` JSON-пакетів при переході в `SHADOW` / `YELLOW` / `RED`.

Якщо картка відпала, обидві плати самі пробують підключити її кожні 30 секунд.

## Перемикачі заліза v1

Плати першого MVP мають менше заліза, ніж закладено в прошивці, тому відсутні вузли вимикаються прапорцями `-D` у `platformio.ini` (значення за замовчуванням у `include/techbit_config.h` — `1`):

| Прапорець | Оточення | MVP | Що вимикає |
|---|---|---|---|
| `TECHBIT_ENABLE_TEMP` | `c3_node`, `s3_master`, `c3_trailer_bridge` | `0` | Усю температурну логіку v1 (правила ΔT/°C, NVS-пороги температури та блок `TEMP` / `NO TEMP SENSOR` на круглому дисплеї); v1 працює суто по вібрації |
| `ENABLE_SHT40` | `c3_node` | `0` | I2C-опитування `SHT40` і бібліотеку `Wire` (не блокує DMA, звільняє синій LED на `GPIO8`) |
| `TECHBIT_ENABLE_LTE` | `s3_master` | `0` | LTE-модем на UART1 і чергу `LittleFS` (щоб увімкнути, треба ще прибрати `LteOfflineQueue.cpp` з `build_src_filter` і `LittleFS` з `lib_ignore`); час у логах тоді рахується від увімкнення (`1970-01-01…`) |
| `TECHBIT_ENABLE_STATUS_LEDS` | `s3_master` | `0` | Світлодіоди на `GPIO1/2/42` |
| `TECHBIT_ENABLE_BUZZER` | `s3_master` | `0` | Зумер на `GPIO8` |
| `TECHBIT_NODE_HAS_RIGHT_VIB` | `c3_node` (у `c3_node_v1_1` тут `1`) | `0` | Другий п'єзоканал (`GPIO3`), його буфери й дублювання DSP; права сторона дзеркалиться лише під час відправки з прапорцями `FLAG_RIGHT_OPEN` і `FLAG_RIGHT_MIRROR`. Другий позначає копію, щоб фільтр бруківки не приховав дефект |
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

Виводи плат v2 описано в [`board_pins_v2.h`](include/board_pins_v2.h) (`main_module_v2`) і [`board_pins_cab_screen_v2.h`](include/board_pins_cab_screen_v2.h).

## Де що лежить

| Шлях | Що там |
|---|---|
| `src/<оточення>/` | Головний файл і драйвери кожної плати |
| `lib/TechBitRules`, `lib/TechBitDSP` | Правила тривог і обробка вібрації |
| `lib/TechBitCabLogic`, `lib/TechBitCabUi` | Логіка й екран кабіни, без Arduino: їх збирають і симулятори |
| `lib/TechBitBleLr`, `lib/TechBitCrypto`, `lib/TechBitCAN`, `lib/TechBitSensors` | Радіо, AES-CCM, CAN, термопари |
| `include/` | Виводи, протоколи, сталі |
| `test/test_native/` | Тести для комп'ютера |
| [`.plans/cab-screen-firmware-spec.md`](.plans/cab-screen-firmware-spec.md) | Специфікація прошивки кабіни |

Попередня версія v1 збережена в гілці `legacy-v1-archive`.
