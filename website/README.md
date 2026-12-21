# WheelGuard — офіційний сайт TechBIT

Статичний маркетингово-технічний сайт продукту **WheelGuard** (система безперервного контролю гальм, коліс і підшипників вантажних автомобілів та напівпричепів від команди **TechBIT**, Львів, Україна).

## Стек

- Next.js 15 App Router (`output: 'export'`, `trailingSlash: true`)
- React 19 + TypeScript (strict)
- Tailwind CSS v4
- MDX-статті (`next-mdx-remote/rsc` + `gray-matter` + `remark-gfm`)
- Нуль cookies, нуль серверного стану, повний статичний HTML без JavaScript

## Команди

```bash
npm ci
npm run typecheck
npm run build
npm run verify
npm run preview
```

Після запуску `npm run preview` сайт доступний на `http://127.0.0.1:4173/`.

## Налаштування домену

Перед релізом на бойовому домені встановіть змінну середовища:

```bash
NEXT_PUBLIC_SITE_URL=https://wheelguard.pp.ua
```

## Cloudflare (безкоштовний план)

Сайт публікується як статичні файли з `out/` (`wrangler.jsonc`), без Worker-скрипта. [Запити до статичних файлів безкоштовні й без ліміту](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/), тож не додавайте `main` чи `run_worker_first`: вони витрачають денний ліміт запитів.

- Команда збірки: `npm run build`.
- Кешування й заголовки: `public/_headers`. Якщо замінюєте рендер у `public/media/`, старий може лишатися в кеші відвідувачів до доби, а далі ще раз показатися під час оновлення.
- `npm run verify` перевіряє ліміти плану: до 20 000 файлів, до 25 МіБ кожен.

## Медіа та фото команди

- 3D-рендери та WebP-постери розміщені у `public/media/`.
- За потреби реальні фото команди можна додати у `public/images/team/` (`nazarii.webp`, `taras.webp`, `matvii.webp`).
