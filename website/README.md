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
NEXT_PUBLIC_SITE_URL=https://wheelguard.com.ua
```

## Медіа та фото команди

- 3D-рендери та WebP-постери розміщені у `public/media/`.
- За потреби реальні фото команди можна додати у `public/images/team/` (`nazarii.webp`, `taras.webp`, `matvii.webp`).
