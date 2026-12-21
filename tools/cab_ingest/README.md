# TechBIT `cab_ingest` — Пілотний приймач телеметрії, OTA та Кабінет диспетчера

Повноцінний сервер прийому пакетів від кабінного блока `cab_screen_v2` (згідно з розділами **9.3** і **9.4** специфікації [cab-screen-firmware-spec.md](../../firmware/.plans/cab-screen-firmware-spec.md)), веб-кабінет диспетчера з live-оновленням через SSE, інтерактивною картою парку, реєстром плат і OTA-роздачею прошивок, експортом датасету для ML, Telegram-ботом і готовим Docker-деплоєм.

Працює на **чистій стандартній бібліотеці Python 3.11+** — без `pip install`, без зовнішніх JS/CSS CDN, запускається однією командою на Windows, macOS і Linux.

---

## 1. Архітектура

```text
  cab_screen_v2 (SIMCom A7670E 4G)
        │  HTTPS POST /api/ingest         (Header: X-Device-Key)
        │  HTTPS GET  /api/ota/download/* (Headers: X-Device-Id + X-Device-Key)
        ▼
  ┌──────────────────────────────────────────────────────────┐
  │  Caddy (auto HTTPS / ISRG Root X1)  [на VPS у Docker]    │
  └─────────────────────────┬────────────────────────────────┘
                            ▼
  ┌──────────────────────────────────────────────────────────┐
  │  tools/cab_ingest/server.py  (HTTP/1.1 + SSE)            │
  │   ├─ auth.py          — HttpOnly сесії, PBKDF2, SHA-256  │
  │   ├─ validator.py     — схема Spec 9.3 + фізичні межі    │
  │   ├─ storage.py       — SQLite WAL (6 табл.) + JSONL     │
  │   ├─ telegram_bot.py  — алерти в чат + кнопки механіків  │
  │   └─ web/             — Світлофор, 8 коліс, Карта, OTA   │
  └──────────────────────────────────────────────────────────┘
```

### Що зберігається
- **`data/fleet.db` (SQLite WAL)** — 6 таблиць (`devices`, `telemetry_records`, `hitch_history`, `alerts`, `device_keys` з SHA-256 хешами ключів, `ota_releases`), ідемпотентний запис по `UNIQUE(dev_id, rec_id)`.
- **`data/ingest.jsonl` (JSON Lines)** — сирий незмінний архів усіх прийнятих пакетів (Spec 9.4) для експорту в ML-пайплайн або міграції в TimescaleDB (`schema_postgres.sql`).
- **`data/ota/`** — бінарники `.bin` для роздачі OTA-оновлень платам `cab_screen_v2`.

---

## 2. Швидкий локальний запуск (1 команда)

З кореня репозиторію `TechBIT`:

```powershell
# Відкритий локальний демо-режим:
python -m tools.cab_ingest.server --seed-demo

# Або з увімкненим екраном входу диспетчера (як на бойовому сервері):
python -m tools.cab_ingest.server --seed-demo --auth-pass pilot2026
```

Відкрийте у браузері: **`http://127.0.0.1:8787/`**

Що доступно одразу:
- **«Світлофор парку»** — 4 реалістичні українські фури з пріоритетним сортуванням (`РУХ ІЗ СТІЙ` → `СТІЙ` → `Увага` → `В нормі` → `Офлайн`).
- **Схема 8 коліс + інтерактивний графік** — клік по будь-якому колесу малює його лінію температури на фоні максимуму парку та `Δ` на осі, є перемикач періоду (`Усі / 1г / 24г / 7д`) і наведення курсора з точним часом і швидкістю.
- **Карта парку** — інтерактивна карта (OpenStreetMap із плавним офлайн-фолбеком), усі фури кольоровими маркерами, маршрут обраної фури за кольором тривог, зум і центрування.
- **Журнал тривог і ML-експорт** — розмітка механіками + завантаження готового датасету в **CSV (UTF-8 BOM для Excel)** або **JSONL (для Python/ML)**.
- **Борти і OTA** — реєстрація нових плат `CAB_...` із одноразовим показом згенерованого `X-Device-Key`, ротація/вимкнення ключів, завантаження `.bin` релізів і активація OTA-роздачі (автоматично передається у полі `"fw"` відповіді `POST /api/ingest`).
- **Telegram і стенд-тести** — прев’ю повідомлень у `DRY-RUN` (або живий бот) + симуляція збоїв Spec 9.4 (`normal` / `http_500` / `drop_ack` / `silent`).

---

## 3. Підключення реального Telegram-бота (5 хвилин)

```powershell
$env:TELEGRAM_BOT_TOKEN = "123456:ABC..."
$env:TELEGRAM_CHAT_ID = "-1001234567890"
python -m tools.cab_ingest.server --seed-demo
```

---

## 4. Деплой на VPS (Hetzner / Linux із Docker)

```bash
cd tools/cab_ingest
mkdir -p config data
cp .env.example .env
cp devices.json.example config/devices.json
# Задайте у .env:
#   TECHBIT_DOMAIN=fleet.your-domain.ua
#   TECHBIT_PUBLIC_URL=https://fleet.your-domain.ua
#   TECHBIT_DISPATCHER_PASS=<PBKDF2-хеш>
#   TECHBIT_SESSION_SECRET=<64-hex>
#   TECHBIT_ALLOW_DEMO_KEYS=0
#   TELEGRAM_BOT_TOKEN=... / TELEGRAM_CHAT_ID=...
docker compose up -d --build
```

- **Caddy** автоматично випустить TLS-сертифікат Let's Encrypt (`ISRG Root X1` — саме його зашивають у модем SIMCom A7670E через `AT+CCERTDOWN`).
- Для парку **100+ фур** готовий профіль `timescaledb` + [schema_postgres.sql](schema_postgres.sql) (`docker compose --profile scale up -d`).

---

## 5. Контракт API (Spec 9.3 / 9.4 + Пілот)

| Ендпоїнт | Призначення |
|---|---|
| `POST /api/ingest` | Прийом батчу від `cab_screen_v2` (`X-Device-Key`). Відповідь: `{"ack":[...],"cfg":1,"fw":null \| {"ver","url","sha256","size"}}` |
| `GET /api/ota/download/<ver>` | Завантаження `.bin` прошивки платою (`X-Device-Id` + `X-Device-Key`) або диспетчером |
| `GET /api/auth/me`, `POST /api/auth/login`, `POST /api/auth/logout` | Керування підписаною `HttpOnly` сесією диспетчера |
| `GET /api/fleet`, `GET /api/vehicles/<dev_id>?hours=24` | «Світлофор парку» та деталі/історія/маршрут фури |
| `GET /api/alerts`, `POST /api/alerts/<id>/label` | Журнал тривог і збереження ML-мітки механіка |
| `GET /api/export/ml?format=csv\|jsonl&labeled_only=1` | Експорт датасету для навчання ML або аудиту в Excel |
| `GET/POST /api/devices`, `PATCH/DELETE /api/devices/<id>`, `POST /api/devices/<id>/rotate-key` | Реєстр кабінних плат і керування ключами |
| `GET/POST /api/ota/releases`, `POST /api/ota/releases/<ver>/activate`, `POST /api/ota/deactivate` | Завантаження та керування OTA-роздачею |
| `GET/POST /api/admin/fault-mode` | Перемикач збоїв Spec 9.4 (`normal`, `http_500`, `drop_ack`, `silent`) |
| `GET /api/stream` | Server-Sent Events (SSE) для live-оновлення веб-кабінету |

---

## 6. Автотести

```powershell
python -m unittest discover -s tools/cab_ingest -p "test_*.py" -v
```
