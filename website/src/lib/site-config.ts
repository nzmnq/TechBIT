export type Locale = 'uk' | 'en';

const RAW_SITE_URL = process.env.NEXT_PUBLIC_SITE_URL?.trim() || 'https://wheelguard.com.ua';

export const SITE_URL = RAW_SITE_URL.replace(/\/+$/, '');

export const BRAND = {
  productName: 'WheelGuard',
  companyName: 'TechBIT',
  cityUk: 'Львів, Україна',
  cityEn: 'Lviv, Ukraine',
  taglineUk: 'Система безперервного контролю гальм, коліс і підшипників вантажівок та напівпричепів',
  taglineEn: 'Continuous wheel, brake, and hub-bearing monitoring for heavy trucks and semi-trailers',
  logoUrl: '/og/logo-mark.svg',
  ogImageUk: '/og/og-uk.png',
  ogImageEn: '/og/og-en.png',
} as const;

export const MEDIA = {
  truck360: {
    videoUrl: '/media/truck-360.mp4',
    posterUrl: '/media/truck-360-poster.webp',
    width: 1280,
    height: 720,
    durationIso: 'PT10S',
    uploadDate: '2026-12-20T00:00:00+02:00',
  },
  truckZoom: {
    videoUrl: '/media/truck-zoom.mp4',
    posterUrl: '/media/truck-zoom-poster.webp',
    width: 1280,
    height: 720,
    durationIso: 'PT16S',
    uploadDate: '2026-12-20T00:00:00+02:00',
  },
} as const;

export const CONTACTS = {
  contactPersonUk: 'Назарій Доскочинський',
  contactPersonEn: 'Nazarii Doskochynskyi',
  phoneDisplay: '+380 (96) 923-04-68',
  phoneHref: 'tel:+380969230468',
  phoneE164: '+380969230468',
  viberHref: 'viber://chat?number=%2B380969230468',
  telegramHandle: '@Techbitcorp',
  telegramHref: 'https://t.me/Techbitcorp',
  email: 'techbit.corp@gmail.com',
  emailHref: 'mailto:techbit.corp@gmail.com',
  locationUk: 'Львів, Україна',
  locationEn: 'Lviv, Ukraine',
} as const;

export interface TeamMember {
  id: string;
  nameUk: string;
  nameEn: string;
  roleUk: string;
  roleEn: string;
  bioUk: string;
  bioEn: string;
  email: string;
  initials: string;
  photoPath?: string;
}

export const TEAM_MEMBERS: readonly TeamMember[] = [
  {
    id: 'nazarii',
    nameUk: 'Назарій Доскочинський',
    nameEn: 'Nazarii Doskochynskyi',
    roleUk: 'Співзасновник, архітектура системи та апаратна частина',
    roleEn: 'Co-founder, System Architecture & Hardware',
    bioUk:
      'Відповідає за конструкцію рамних модулів, вузлів кріплення датчиків на ступицях, стендові випробування та технічний супровід автопарків.',
    bioEn:
      'Leads frame-module hardware architecture, hub sensor mounting mechanics, bench validation, and technical deployment with commercial fleets.',
    email: 'nazar.doskochynskyi@gmail.com',
    initials: 'НД',
  },
  {
    id: 'taras',
    nameUk: 'Тарас Недовіз',
    nameEn: 'Taras Nedoviz',
    roleUk: 'Співзасновник, електроніка та вбудоване ПЗ',
    roleEn: 'Co-founder, Electronics & Embedded Firmware',
    bioUk:
      'Розробляє логіку збору сигналів температури та вібрації, алгоритм парного порівняння осей, бездротовий канал тягач–причіп і логіку тривог.',
    bioEn:
      'Builds temperature and vibration acquisition, axle-pair differential detection, wireless tractor–trailer pairing, and alert reliability logic.',
    email: 'nedovizt26@gmail.com',
    initials: 'ТН',
  },
  {
    id: 'matvii',
    nameUk: 'Матвій Івков',
    nameEn: 'Matvii Ivkov',
    roleUk: 'Співзасновник, інтерфейс кабіни та веб-інфраструктура',
    roleEn: 'Co-founder, Cab Interface & Web Infrastructure',
    bioUk:
      'Проєктує інтерфейс 3.5-дюймового дисплея для водія, сценарії сповіщень диспетчеру, тестовий веб-стенд і технічну документацію.',
    bioEn:
      'Designs the 3.5-inch driver display interface, dispatcher alert workflows, test workbench software, and technical documentation.',
    email: 'matviyivk3@gmail.com',
    initials: 'МІ',
  },
] as const;

export interface NavItem {
  href: string;
  label: string;
}

export const NAV_UK: readonly NavItem[] = [
  { href: '/yak-pratsiuie/', label: 'Як працює' },
  { href: '/porivniannia/', label: 'Порівняння' },
  { href: '/pytannia/', label: 'Питання' },
  { href: '/statti/', label: 'Статті' },
  { href: '/pro-nas/', label: 'Команда' },
  { href: '/kontakty/', label: 'Контакти' },
] as const;

export const NAV_EN: readonly NavItem[] = [
  { href: '/en/how-it-works/', label: 'How it works' },
  { href: '/en/market/', label: 'Market & Risk' },
  { href: '/en/team/', label: 'Team' },
  { href: '/en/contact/', label: 'Contact' },
] as const;

/**
 * Only the 4 reciprocal bilingual pairs receive hreflang alternates.
 * UK-only pages (/porivniannia/, /pytannia/, /statti/*, /polityka-konfidentsiinosti/)
 * and EN-only /en/market/ intentionally do NOT emit cross-locale hreflang.
 */
export const BILINGUAL_PAIRS: ReadonlyArray<{ uk: string; en: string }> = [
  { uk: '/', en: '/en/' },
  { uk: '/yak-pratsiuie/', en: '/en/how-it-works/' },
  { uk: '/pro-nas/', en: '/en/team/' },
  { uk: '/kontakty/', en: '/en/contact/' },
];

export const VERIFIED_STATS = {
  ttClubFireShare: {
    value: '~60%',
    sourceUk: 'TT Club (TT Talk, 2021, міжнародна статистика страхування вантажоперевезень)',
    sourceEn: 'TT Club (TT Talk, 2021, international freight insurance data)',
  },
  ukraineBreakdownCost: {
    value: 'від $800',
    valueEn: 'from $800',
    sourceUk: 'інтерв’ю TechBIT з українськими перевізниками (Україна): орієнтовно $500 ступиця + від $300 робота, ще до врахування простою',
    sourceEn: 'TechBIT carrier interviews (Ukraine): ~$500 hub assembly + from $300 roadside/workshop labor, before downtime costs',
  },
  downtimeDaily: {
    value: '$448–$760 / добу',
    valueEn: '$448–$760 / day',
    sourceUk: 'TMC / FleetNet America (дані з 2018 року, США — прямий незапланований простій вантажівки)',
    sourceEn: 'TMC / FleetNet America (since 2018, USA — direct unplanned commercial truck downtime)',
  },
  atriMarginalCost: {
    value: '$2.336 / милю',
    valueEn: '$2.336 / mile',
    sourceUk: 'ATRI (Operational Costs of Trucking, дані 2025 року, опубліковано у 2026, США; $1.854/милю без пального)',
    sourceEn: 'ATRI (Operational Costs of Trucking, 2025 data published 2026, USA; $1.854/mile excluding fuel)',
  },
} as const;

export function absoluteUrl(pathname: string): string {
  const normalized = pathname.startsWith('/') ? pathname : `/${pathname}`;
  return `${SITE_URL}${normalized}`;
}

export function getBilingualAlternate(pathname: string): { uk: string; en: string } | null {
  const normalized = pathname.endsWith('/') ? pathname : `${pathname}/`;
  return BILINGUAL_PAIRS.find((p) => p.uk === normalized || p.en === normalized) ?? null;
}

export function getLocaleSwitchHref(currentPath: string, currentLocale: Locale): string {
  const pair = getBilingualAlternate(currentPath);
  if (pair) {
    return currentLocale === 'uk' ? pair.en : pair.uk;
  }
  return currentLocale === 'uk' ? '/en/' : '/';
}
