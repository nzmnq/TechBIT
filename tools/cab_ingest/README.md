# TechBIT `cab_ingest` — Приймач телеметрії та Кабінет диспетчера

Легковаговий сервер прийому пакетів від кабінного блока `cab_screen_v2` (згідно з розділами **9.3** і **9.4** специфікації [cab-screen-firmware-spec.md](../../firmware/.plans/cab-screen-firmware-spec.md)), веб-кабінет диспетчера з live-оновленням через SSE, Telegram-бот зі зворотною розміткою механіків для навчання ML і готовий Docker-конфіг для перенесення на VPS (Hetzner).

Працює на **чистій стандартній бібліотеці Python 3.11+** — без `pip install`, без зовнішніх залежностей, запускається однією командою на Windows, macOS і Linux.

---

## 1. Архітектура

```text
  cab_screen_v2 (SIMCom A7670E 4G)
        │  HTTPS POST /api/ingest  (Header: X-Device-Key)
        ▼
  ┌──────────────────────────────────────────────────────────┐
  │  Caddy (auto HTTPS / ISRG Root X1)  [на VPS у Docker]    │
  └─────────────────────────┬────────────────────────────────┘
                            ▼
  ┌──────────────────────────────────────────────────────────┐
  │  tools/cab_ingest/server.py  (HTTP/1.1 + SSE)            │
  │   ├─ validator.py     — схема Spec 9.3 + фізичні межі    │
  │   ├─ config.py        — перевірка X-Device-Key (HMAC)    │
  │   ├─ storage.py       — SQLite WAL + сирий ingest.jsonl  │
  │   ├─ telegram_bot.py  — алерти в чат + кнопки механіків  │
  │   └─ web/             — «Світлофор парку» + 8 коліс + ML │
  └──────────────────────────────────────────────────────────┘
```

### Що зберігається
- **`data/fleet.db` (SQLite WAL)** — 4 таблиці (`devices`, `telemetry_records`, `hitch_history`, `alerts`), ідемпотентний запис по `UNIQUE(dev_id, rec_id)`: якщо модем не отримав `ack` і надіслав пакет повторно, сервер усе одно поверне `id` у `ack`, але **не продублює** запис і не заспамить Telegram.
- **`data/ingest.jsonl` (JSON Lines)** — сирий незмінний архів усіх прийнятих пакетів (Spec 9.4) для подальшого експорту в ML-пайплайн або міграції в TimescaleDB (`schema_postgres.sql`).

---

## 2. Швидкий локальний запуск (1 команда)

З кореня репозиторію `TechBIT`:

```powershell
python -m tools.cab_ingest.server --seed-demo
```

Відкрийте у браузері: **`http://127.0.0.1:8787/`**

Що одразу доступно:
- 4 реалістичні українські фури (`TR_001 · TL_042`, `TR_002 · TL_019` із жовтим попередженням по `P1-R`, `TR_003 · TL_055`, `TR_004 · TL_088`).
- Кнопка **«Сценарії демо»** у верхній панелі — інжектить реальні пакети Spec 9.3 (`yellow_bearing`, `red_brake_lock`, `moving_with_red`, `rehook_trailer`, `low_vbus`, `recover_all`).
- Інтерактивна схема **8 коліс** (повторює екран `cab_screen_v2` з пунктирною середньою віссю `P2`), графік максимальної температури та `Δ` на осі, перемикач **День / Ніч**.
- Журнал тривог із кнопками розмітки для ML (`Супорт / гальмо`, `Підшипник`, `Датчик / кабель`, `Хибна тривога`).
- Вкладка **«Telegram і стенд-тести»** — показує точний текст Telegram-сповіщень у режимі `DRY-RUN` і перемикач інжекції збоїв Spec 9.4 (`normal` / `http_500` / `drop_ack` / `silent`).

### Окремий генератор трафіку (CLI)
Можна слати живі пакети з іншого термінала (або навіть з іншого комп'ютера в локальній мережі):

```powershell
python -m tools.cab_ingest.demo_feed --url http://127.0.0.1:8787 --scenario red_brake_lock
python -m tools.cab_ingest.demo_feed --url http://127.0.0.1:8787 --scenario seed_fleet --loop 5
```

---

## 3. Підключення реального Telegram-бота (5 хвилин)

1. Напишіть `@BotFather` у Telegram → `/newbot` → отримайте `TELEGRAM_BOT_TOKEN`.
2. Додайте бота в груповий чат диспетчерів/механіків (або напишіть йому напряму) і дізнайтесь `TELEGRAM_CHAT_ID`.
3. Задайте змінні середовища перед запуском:

```powershell
$env:TELEGRAM_BOT_TOKEN = "123456:ABC..."
$env:TELEGRAM_CHAT_ID = "-1001234567890"
python -m tools.cab_ingest.server --seed-demo
```

Бот автоматично:
- Надсилає алерти українською з координатами Google Maps і 4 кнопками діагнозу.
- Слухає натискання кнопок через `getUpdates` і миттєво записує мітку механіка (`tg:<username>`) в SQLite та пушить оновлення у веб-кабінет по SSE.

---

## 4. Деплой на VPS (Hetzner / будь-який Linux із Docker)

Той самий код без змін переноситься на сервер за 3 кроки:

```bash
cd tools/cab_ingest
cp .env.example .env
cp devices.json.example devices.json
# Відредагуйте .env (TECHBIT_DOMAIN=fleet.your-domain.ua, TELEGRAM_*, TECHBIT_ALLOW_DEMO_KEYS=0)
# та devices.json (ключі реальних плат cab_screen_v2)
docker compose up -d --build
```

- **Caddy** автоматично випустить TLS-сертифікат Let's Encrypt (`ISRG Root X1` — саме його зашивають у модем SIMCom A7670E через `AT+CCERTDOWN`) і не буферизуватиме SSE (`/api/stream`).
- У `Caddyfile` є закоментований блок `basic_auth` — розкоментуйте його на публічному сервері, щоб закрити веб-інтерфейс паролем диспетчера (ендпоїнт `/api/ingest` лишається доступним для модемів за ключем `X-Device-Key`).
- Для парку **100+ фур** готовий профіль `timescaledb` + [schema_postgres.sql](schema_postgres.sql) (`docker compose --profile scale up -d`), де вже є гіпертаблиця `telemetry_records` і view `ml_training_samples`.

---

## 5. Контракт API (Spec 9.3 / 9.4)

| Ендпоїнт | Призначення |
|---|---|
| `POST /api/ingest` | Прийом батчу від `cab_screen_v2` (`X-Device-Key` або `Authorization: Bearer`). Відповідь: `{"ack":[...],"cfg":1,"fw":null}` |
| `GET /api/health` | Перевірка стану сервера (також підтримує `HEAD`) |
| `GET /api/fleet` | «Світлофор парку», лічильники, відсортовані фури, стан Telegram і fault-mode |
| `GET /api/vehicles/<dev_id>` | Деталі зчіпки, 8 коліс, історія температури (до 48 точок), історія зчіпок, тривоги |
| `GET /api/alerts?unreviewed=1` | Журнал тривог для диспетчера / ML |
| `POST /api/alerts/<id>/label` | Збереження мітки механіка (`brake_caliper`, `bearing`, `sensor_cable`, `false_alarm`) |
| `GET/POST /api/admin/fault-mode` | Перемикач збоїв Spec 9.4 (`normal`, `http_500`, `drop_ack`, `silent`) |
| `GET /api/stream` | Server-Sent Events (SSE) для live-оновлення веб-кабінету |

---

## 6. Автотести

```powershell
python -m unittest discover -s tools/cab_ingest -p "test_*.py" -v
```
