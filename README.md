# Осьовик — сайт системи контролю гальм і коліс від TechBIT

Статичний двомовний сайт продукту на **Next.js (App Router)** із повною генерацією HTML під час збірки (`output: 'export'`), без серверних функцій, без бази даних, без форм і без cookie.

## Стек та ключові характеристики

- **Фреймворк:** Next.js 15 (App Router), TypeScript, Tailwind CSS v4.
- **Статті:** MDX-файли у `src/content/articles/` із метаданими у frontmatter (5 стартових матеріалів).
- **Мови:** українська в корені (`/` — `<html lang="uk">`) та англійська у `/en/` (`<html lang="en">`) із взаємними `hreflang` лише для двомовних пар.
- **SEO та ШІ-пошук:** унікальні `title`, `description`, `canonical`, Open Graph (`public/og/`), серверний JSON-LD (`Organization`, `WebSite`, `Product`, `BreadcrumbList`, `FAQPage`, `Article`, `Person`), `sitemap.xml`, `robots.txt` (дозволено пошукові та ШІ-пошукові боти, заборонено навчальні) та `llms.txt`.
- **Візуал:** семантична схема архітектури з двома чотириколісними рамними модулями (по 1 на тягач і причіп = 8 коліс) і кабінним приладом 3,5" у форматі inline SVG із текстовими підписами (`src/components/TruckSchematicSvg.tsx`), без стоків і рендерів.
- **Аналітика:** без cookie (опціональний Cloudflare Web Analytics через `NEXT_PUBLIC_CF_BEACON_TOKEN` + події кліків по `tel:`, Viber і Telegram).

## Структура сторінок

| Українська версія | Англійська версія | Призначення |
|---|---|---|
| `/` | `/en/` | Головна (`Product` JSON-LD) |
| `/yak-pratsiuie/` | `/en/how-it-works/` | Принцип роботи + SVG-схема фури (`Product` JSON-LD) |
| `/porivniannia/` | — | Таблиця порівняння чотирьох способів контролю |
| `/pytannia/` | — | 8 питань і відповідей, включно з обмеженнями (`FAQPage` JSON-LD) |
| `/pro-nas/` | `/en/team/` | Команда TechBIT зі Львова (`Person` JSON-LD) |
| `/kontakty/` | `/en/contact/` | Прямі контакти (`tel:`, Viber, Telegram, email) |
| `/statti/` та `/statti/<slug>/` | — | База статей у MDX (`Article` JSON-LD) |
| `/polityka-konfidentsiinosti/` | — | Політика конфіденційності (без cookie і без форм) |
| — | `/en/market/` | Проблема, статистика та ринок для менторів, грантів, інвесторів |

## Команди запуску та перевірки

```bash
npm install         # встановлення залежностей
npm run dev         # локальна розробка на http://localhost:3000
npm run typecheck   # перевірка типів TypeScript
npm run build       # повна статична збірка у папку out/
npm run verify      # автоперевірка всіх 18 сторінок, HTML, JSON-LD, hreflang, robots.txt, sitemap.xml
```

Для локальної перевірки готової статики (`out/`):

```bash
npm run preview     # локальний статичний сервер на http://127.0.0.1:4173/
```

## Налаштування перед бойовим запуском

Усі змінні бренду, домену та контактів зібрано в одному файлі — [`src/lib/site-config.ts`](src/lib/site-config.ts) (підтримується перевизначення через змінні середовища):

- `NEXT_PUBLIC_SITE_URL` — бойовий домен у зоні `.com.ua` (за замовчуванням `https://osovyk.com.ua`)
- `NEXT_PUBLIC_CONTACT_PHONE_DISPLAY` та `NEXT_PUBLIC_CONTACT_PHONE_HREF` — окремий номер телефону для сайту
- `NEXT_PUBLIC_CONTACT_VIBER`, `NEXT_PUBLIC_CONTACT_TELEGRAM`, `NEXT_PUBLIC_CONTACT_EMAIL`
- `NEXT_PUBLIC_YOUTUBE_URL`, `NEXT_PUBLIC_LINKEDIN_URL`, `NEXT_PUBLIC_LINKEDIN_NAZARII`, `NEXT_PUBLIC_LINKEDIN_TARAS`, `NEXT_PUBLIC_LINKEDIN_MATVII` — автоматично потрапляють у JSON-LD `sameAs`
- `NEXT_PUBLIC_CF_BEACON_TOKEN` — токен Cloudflare Web Analytics (без cookie)
- Фото команди: додайте WebP/AVIF у `public/images/team/` і вкажіть `photoSrc` у `TEAM_MEMBERS` (`src/lib/site-config.ts`)

## Деплой

- **Cloudflare Pages (безкоштовно для комерційного сайту):** команда збірки `npm run build`, директорія виводу `out`.
- **Vercel:** вкажіть кореневу папку проєкту (`website` у монорепозиторії `main` або корінь гілки `web-development`), команда збірки `npm run build`, директорія виводу `out`.
