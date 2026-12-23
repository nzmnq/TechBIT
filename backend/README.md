# Бекенд TechBIT

База даних, бізнес-логіка, вебхуки й Telegram-бот. Зараз бекенд уміє одне: приймати статті для сайту WheelGuard. Наступні частини, наприклад панель диспетчера, додаються поруч у `app/`.

```text
Telegram ──► bot ─┐                        ┌─► website/src/content/articles/<slug>.md
                  ├─► чернетка в базі ─► ви натискаєте «Опублікувати»
вебхук ────► api ─┘                        └─► website/public/media/articles/<slug>/
```

## Запуск на Mac

Потрібен лише Docker Desktop. Команди виконуються в папці `backend/`.

1. Створіть бота: у Telegram відкрийте [@BotFather](https://t.me/BotFather), надішліть `/newbot` і скопіюйте токен.
2. Скопіюйте `.env.example` у `.env`, впишіть `POSTGRES_PASSWORD` (будь-який довгий рядок) і `TELEGRAM_BOT_TOKEN`. Файл `.env` не потрапляє в git.
3. Запустіть усе:

   ```bash
   docker compose up -d --build
   ```

4. Напишіть боту `/start`. Він відповість вашим Telegram ID і командою, яка робить вас адміністратором:

   ```bash
   docker compose exec bot python -m app.cli admin ВАШ_ID --author nazarii
   ```

Сайт: <http://localhost:3000/statti/>. Перевірка API: <http://localhost:8000/health>.

## Як написати статтю в Telegram

- Перший рядок стає заголовком, перший абзац після нього – вступом.
- Текст, фото й відео надсилайте в тому порядку, у якому вони мають стояти. Альбом показується сіткою.
- Окремий жирний рядок стає підзаголовком.
- Щоб виправити текст, відредагуйте своє повідомлення в Telegram.
- Файл боту може мати до 20 МБ: це обмеження Telegram.

Коли все на місці, натисніть «Опублікувати» під карткою. «Зняти з сайту» прибирає сторінку й повертає чернетку.

Інші люди теж можуть пропонувати статті: бот спитає вас, чи дати доступ, а готовий матеріал прийде вам на перевірку.

## Вебхуки

Працюють як у Discord: хто знає адресу, той може надіслати статтю від імені бота. Вона завжди йде на перевірку.

Адресу дає бот на команду `/webhook Назва` або термінал:

```bash
docker compose exec api python -m app.cli webhook create "Назва"
```

```bash
curl "$ADDRESS" -H 'Content-Type: application/json' \
  -d '{"username": "Бот новин", "content": "Заголовок\n\nТекст статті в **Markdown**."}'
```

З фото:

```bash
curl "$ADDRESS" -F 'title=Заголовок' -F 'file=@photo.jpg' \
  -F 'content=Перший абзац.

![Підпис під фото](attachment://photo.jpg)

Другий абзац.'
```

Адреса таємна. Якщо вона потрапила до чужих, відкличте її: `/webhooks` у боті або `webhook revoke`.

## Контейнери

| Контейнер | Що робить |
|---|---|
| `db` | PostgreSQL 17 |
| `migrate` | оновлює таблиці й завершується |
| `api` | вебхуки, порт 8000 |
| `bot` | Telegram, обробка фото й відео, публікація. Лише один екземпляр на токен |
| `site` | сайт із `website/`, порт 3000, лише на Mac |

`compose.yaml` спільний для всіх машин, `compose.override.yaml` додає потрібне лише на Mac: збірку з коду, порти й сайт.

## Код

| Папка | Вміст |
|---|---|
| `app/articles/service.py` | правила: хто й що може зробити з чернеткою |
| `app/articles/compose.py` | повідомлення → текст статті |
| `app/articles/media.py` | фото → WebP, відео → MP4, без геоміток |
| `app/articles/publishing.py` | викладання на сайт |
| `app/hooks/` | вебхуки |
| `app/telegram/` | бот і фонові задачі |
| `app/users/` | люди та ролі |
| `migrations/` | зміни таблиць |

Нова частина бекенда – це нова папка в `app/`, її моделі в `app/models.py` і нова міграція:

```bash
docker compose run --rm -v ./migrations:/app/migrations migrate alembic revision --autogenerate -m "що змінилося"
```

## Перевірки

```bash
docker compose run --rm test
```

```bash
docker compose run --rm test ruff check --no-cache .
```

## Копія бази

```bash
docker compose exec -T db pg_dump -U techbit -Fc techbit > techbit.dump
```

Фото й відео чернеток лежать окремо, у томі `techbit_media`.
