# WheelGuard — офіційний сайт TechBIT

Статичний маркетингово-технічний сайт продукту **WheelGuard** (система безперервного контролю гальм, коліс і підшипників вантажних автомобілів та напівпричепів від команди **TechBIT**, Львів, Україна).

## Стек

- Next.js 15 App Router (`output: 'export'`, `trailingSlash: true`)
- React 19 + TypeScript (strict)
- Tailwind CSS v4
- Статті в MDX і Markdown (`next-mdx-remote/rsc` + `gray-matter` + `remark-gfm`)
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

## Статті

Файли лежать у `src/content/articles/`, назва файлу стає адресою `/statti/<назва>/`.

- `.mdx` пише команда в репозиторії.
- `.md` створює бекенд (`backend/`), фото й відео до них лежать у `public/media/articles/<назва>/`. Це звичайний Markdown: код і HTML у ньому не виконуються, медіа дозволені лише з цієї папки (`src/lib/article-media.ts`).
- Якщо є обидва файли з однією назвою, сайт показує `.mdx`.
- Назва файлу містить лише латинські літери, цифри, `-` і `_`. Файли з крапкою в назві сайт пропускає як тимчасові.

`npm run verify` сам знаходить нові статті й перевіряє, що всі їхні медіафайли є в `out/`.

## Медіа та фото команди

- 3D-рендери та WebP-постери розміщені у `public/media/`.
- За потреби реальні фото команди можна додати у `public/images/team/` (`nazarii.webp`, `taras.webp`, `matvii.webp`).
