# TechBIT — діагностика коліс, гальм і підшипників

Система для фур і причепів: датчики міряють вібрацію й температуру коліс, модуль порівнює ліве й праве колесо осі, а прилад у кабіні попереджає водія. У цьому репозиторії лежить усе: плати, прошивка, стенд і сайт.

## Що де лежить

| Тека | Призначення | Стан |
|---|---|---|
| [`hardware/v1/`](hardware/v1/README.md) | Плати першого MVP, корпуси, PDF для друку | Зібрано, їздить на Hyundai Santa Fe |
| [`hardware/v2/`](hardware/v2/README.md) | Плати v2: `main_module_v2` і `cab_screen_v2`, генератори, документація, BOM | `rev A`, не зібрано |
| [`firmware/`](firmware/README.md) | Одна прошивка PlatformIO для v1 і v2, кожен пристрій — окреме оточення | v1 працює, v2 на платі не перевірено |
| [`workbench/`](workbench/README.md) | Стенд для інженерів: графіки, чорна скринька, збір датасету, навчання ML | Робочий |
| [`website/`](website/README.md) | Сайт продукту на Next.js, українська й англійська | Статична збірка |
| [`admin/`](admin/README.md) | Демо-верстка майбутньої панелі, без справжніх даних | Демо |
| [`tools/`](tools/) | [`drive_logger`](tools/drive_logger/README.md) записує поїздки, [`replay`](tools/replay/README.md) проганяє їх через правила прошивки | Робочі |
| [`.plans/`](.plans/) | Спільні специфікації й контекст продукту | — |

## Яку прошивку на яку плату

| Плата | Оточення |
|---|---|
| `Wheel_Sensor_Amplifier` (v1) | `c3_node` |
| `S3_Master_Hub` (v1) | `s3_master` |
| `main_module_v2` (v2) | `main_module_v2` |
| `cab_screen_v2` (v2) | Ще немає: `cab_unit_v2` написано під круглий екран `GC9A01` |

## Швидкий старт

```bash
# Прошивка
cd firmware
pio run -e s3_master
pio test -e native_test

# Стенд: http://localhost:5050
cd workbench
npm ci && npm run build && npm start

# Сайт: http://localhost:3000
cd website
npm ci && npm run dev
```

Плати відкривати в KiCad 10.

## Як працюємо з гілками

У всіх гілках та сама структура тек, що й у `main`. Кожен змінює лише свою теку, тому звичайний merge request у `main` сам лягає на місце.

| Гілка | Своя тека |
|---|---|
| `scheme` | `hardware/v2/` (плати MVP — `hardware/v1/`) |
| `esp-code` | `firmware/` |
| `test-web-interface` | `workbench/` |
| `web-development` | `website/` |

1. Перед роботою підтягнути `main` у свою гілку: `git pull origin main`.
2. Працювати у своїй теці. Не переносити проєкт у корінь репозиторію: тоді файли підуть не туди.
3. Запушити гілку й відкрити merge request у `main`. Зливати через **Create a merge commit**, а не Squash: після Squash наступний merge request із тієї самої гілки може конфліктувати.

- `main` завжди збирається. Неперевірена плата може тут бути, якщо її стан написано в таблиці вище.
- Те, що замовили або прошили, позначаємо тегом: `hw-main-module-v2-revA`, `fw-2.4.0`. Тег `mvp-v1` — стан `main` до об'єднання 17 грудня 2026 року.
- Важкі рендери й відео в git не кладемо: тека `/renders/` ігнорується, файли тримаємо на Drive.
