export type Locale = 'uk' | 'en';

const RAW_SITE_URL = process.env.NEXT_PUBLIC_SITE_URL?.trim() || 'https://wheelguard.pp.ua';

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

/** Shown with every 3D render: it illustrates the system, it is not a photo of it. */
export const RENDER_NOTE: Record<Locale, string> = {
  uk: '3D-візуалізація. Реальний вигляд і розташування елементів можуть відрізнятися.',
  en: '3D visualization. Actual appearance and placement may differ.',
};

/** For renders that also show temperatures or other readings. */
export const READINGS_NOTE: Record<Locale, string> = {
  uk: 'Показники умовні.',
  en: 'Readings are illustrative.',
};

export const CONTACTS = {
  contactPersonUk: 'Матвій Івков',
  contactPersonEn: 'Matvii Ivkov',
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
  shortRoleUk: string;
  shortRoleEn: string;
  bioUk: string;
  bioEn: string;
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
    shortRoleUk: 'Архітектура та апаратна частина',
    shortRoleEn: 'Architecture & Hardware',
    bioUk:
      'Відповідає за промислове виконання обладнання для комерційного транспорту, стендові випробування та технічний супровід автопарків.',
    bioEn:
      'Leads commercial-grade hardware design, durability validation, and technical deployment with freight fleets.',
    initials: 'НД',
  },
  {
    id: 'taras',
    nameUk: 'Тарас Недовіз',
    nameEn: 'Taras Nedoviz',
    roleUk: 'Співзасновник, електроніка та вбудоване ПЗ',
    roleEn: 'Co-founder, Electronics & Embedded Software',
    shortRoleUk: 'Електроніка та вбудоване ПЗ',
    shortRoleEn: 'Electronics & Embedded Software',
    bioUk:
      'Відповідає за електроніку, інтелектуальні алгоритми розпізнавання несправностей і стабільність системи сповіщень у дорозі.',
    bioEn:
      'Leads electronics engineering, proprietary fault-detection algorithms, and roadside alert reliability.',
    initials: 'ТН',
  },
  {
    id: 'matvii',
    nameUk: 'Матвій Івков',
    nameEn: 'Matvii Ivkov',
    roleUk: 'Співзасновник, інтерфейс кабіни та робота з клієнтами',
    roleEn: 'Co-founder, Cab Interface & Fleet Operations',
    shortRoleUk: 'Інтерфейс кабіни та робота з автопарками',
    shortRoleEn: 'Cab Interface & Fleet Operations',
    bioUk:
      'Відповідає за інтерфейс дисплея водія, сповіщення для диспетчерів, комунікацію з перевізниками та впровадження системи в автопарках.',
    bioEn:
      'Leads driver display usability, dispatcher notification workflows, carrier communication, and fleet rollouts.',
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
    sourceUk: 'TT Club (TT Talk, 2026, міжнародна статистика страхування вантажоперевезень)',
    sourceEn: 'TT Club (TT Talk, 2026, international freight insurance data)',
  },
  ukraineBreakdownCost: {
    value: 'від $600',
    valueEn: 'from $600',
    sourceUk: 'інтерв’ю TechBIT з українськими перевізниками (Україна): орієнтовно $500 ступиця + $100 робота, ще до врахування простою',
    sourceEn: 'TechBIT carrier interviews (Ukraine): ~$500 hub assembly + $100 roadside/workshop labor, before downtime costs',
  },
  downtimeDaily: {
    value: '$448–$760 / добу',
    valueEn: '$448–$760 / day',
    sourceUk: 'TMC / FleetNet America (дані з 2018 року, США — прямий незапланований простій вантажівки)',
    sourceEn: 'TMC / FleetNet America (since 2018, USA — direct unplanned commercial truck downtime)',
  },
  atriMarginalCost: {
    value: '$1.452 / км',
    valueEn: '$1.452 / km',
    sourceUk: 'ATRI (Operational Costs of Trucking, дані 2025 року, опубліковано у 2026, США; $1.152/км без пального; перераховано з $/милю)',
    sourceEn: 'ATRI (Operational Costs of Trucking, 2025 data published 2026, USA; $1.152/km excluding fuel; converted from $/mile)',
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
