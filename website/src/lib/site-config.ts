export type Locale = 'uk' | 'en';

export interface TeamMember {
  id: 'nazarii' | 'taras' | 'matvii';
  name: Record<Locale, string>;
  initials: string;
  role: Record<Locale, string>;
  experience: Record<Locale, string>;
  email: string;
  city: Record<Locale, string>;
  /** Додайте реальний URL LinkedIn перед запуском (потрапить на сторінку та в JSON-LD sameAs). */
  linkedinUrl?: string;
  /** Додайте шлях до фото в public/images/team/ (формат WebP або AVIF, напр. /images/team/nazarii.webp). */
  photoSrc?: string;
}

/**
 * Єдина точка налаштування бренду, домену, контактів і профілів команди.
 * Перед запуском на бойовому домені оновіть назву продукту, SITE_URL і посилання на соцмережі.
 */
export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || 'https://osovyk.com.ua').replace(/\/+$/, '');

export const SITE_CONFIG = {
  teamName: 'TechBIT',
  productName: {
    uk: 'Осьовик',
    en: 'Osovyk',
  } as Record<Locale, string>,
  /**
   * Однаковий опис продукту в одному реченні — слово в слово для сайту,
   * JSON-LD Product/Organization, LinkedIn та YouTube (розділ 10.7 плану).
   */
  canonicalDescription: {
    uk: 'Осьовик — система контролю гальм і коліс від TechBIT: один захищений модуль на рамі машини безперервно вимірює температуру й вібрацію чотирьох коліс (двох пар) і напряму передає попередження про перегрів на екран у кабіні.',
    en: 'Osovyk is a wheel and brake monitoring system by TechBIT where one frame-mounted module per vehicle continuously measures temperature and vibration across four wheels (two pairs) and sends overheating alerts directly to an in-cab display unit.',
  } as Record<Locale, string>,
  tagline: {
    uk: 'Осьовик — система контролю гальм і коліс від TechBIT',
    en: 'Osovyk — wheel and brake monitoring system by TechBIT',
  } as Record<Locale, string>,
  city: {
    uk: 'Львів, Україна',
    en: 'Lviv, Ukraine',
  } as Record<Locale, string>,
  contact: {
    personName: {
      uk: 'Назарій Доскочинський',
      en: 'Nazarii Doskochynskyi',
    } as Record<Locale, string>,
    personRole: {
      uk: 'Відповідальний за підбір системи та технічні питання',
      en: 'Hardware lead & fleet inquiries',
    } as Record<Locale, string>,
    /** Основний контактний номер сайту (перевизначається через NEXT_PUBLIC_CONTACT_PHONE_*). */
    phoneDisplay: process.env.NEXT_PUBLIC_CONTACT_PHONE_DISPLAY || '+380 (96) 923-04-68',
    phoneHref: process.env.NEXT_PUBLIC_CONTACT_PHONE_HREF || 'tel:+380969230468',
    viberHref: process.env.NEXT_PUBLIC_CONTACT_VIBER || 'viber://chat?number=%2B380969230468',
    telegramHref: process.env.NEXT_PUBLIC_CONTACT_TELEGRAM || 'https://t.me/Techbitcorp',
    telegramHandle: process.env.NEXT_PUBLIC_CONTACT_TELEGRAM_HANDLE || '@Techbitcorp',
    email: process.env.NEXT_PUBLIC_CONTACT_EMAIL || 'techbit.corp@gmail.com',
  },
  social: {
    /** Заповніть після створення YouTube-каналу та сторінки LinkedIn (розділ 13 плану). */
    youtubeUrl: process.env.NEXT_PUBLIC_YOUTUBE_URL || '',
    linkedinCompanyUrl: process.env.NEXT_PUBLIC_LINKEDIN_URL || '',
  },
  analytics: {
    /** Токен Cloudflare Web Analytics (без cookie). Залиште порожнім, доки не підключите домен. */
    cloudflareBeaconToken: process.env.NEXT_PUBLIC_CF_BEACON_TOKEN || '',
  },
  ogImage: {
    uk: '/og/og-uk.png',
    en: '/og/og-en.png',
  } as Record<Locale, string>,
  logoPath: '/og/logo-mark.svg',
  publishedDate: '2026-12-17',
} as const;

export const TEAM_MEMBERS: TeamMember[] = [
  {
    id: 'nazarii',
    name: {
      uk: 'Назарій Доскочинський',
      en: 'Nazarii Doskochynskyi',
    },
    initials: 'НД',
    role: {
      uk: 'Електроніка модулів і живлення 12/24 В',
      en: 'Module Electronics & 12/24V Power',
    },
    experience: {
      uk: 'Проєктує чотириколісні модулі для рами тягача й причепа, захист від перепадів бортової мережі 12/24 В та електроніку кабінного приладу з екраном 3,5".',
      en: 'Designs the four-wheel frame modules for tractors and trailers, 12/24V vehicle power protection, and the 3.5-inch in-cab display hardware.',
    },
    email: 'nazar.doskochynskyi@gmail.com',
    city: { uk: 'Львів', en: 'Lviv' },
    linkedinUrl: process.env.NEXT_PUBLIC_LINKEDIN_NAZARII || '',
  },
  {
    id: 'taras',
    name: {
      uk: 'Тарас Недовіз',
      en: 'Taras Nedoviz',
    },
    initials: 'ТН',
    role: {
      uk: 'Алгоритми аналізу й бездротовий зв’язок',
      en: 'Signal Logic & Wireless Telemetry',
    },
    experience: {
      uk: 'Відповідає за логіку порівняння пар коліс у кожному модулі, автономний запис журналу на карту пам’яті та пряму бездротову передачу в кабіну.',
      en: 'Builds wheel-pair comparison logic inside each frame module, autonomous onboard memory logging, and direct wireless telemetry to the cab.',
    },
    email: 'nedovizt26@gmail.com',
    city: { uk: 'Львів', en: 'Lviv' },
    linkedinUrl: process.env.NEXT_PUBLIC_LINKEDIN_TARAS || '',
  },
  {
    id: 'matvii',
    name: {
      uk: 'Матвій Івков',
      en: 'Matvii Ivkov',
    },
    initials: 'МІ',
    role: {
      uk: 'Корпуси, виносні датчики й монтаж',
      en: 'Enclosures, Wheel Sensors & Mounting',
    },
    experience: {
      uk: 'Розробляє герметичні корпуси для кріплення на рамі між осями, прокладання кабелів виносних датчиків біля ступиць та корпус кабінного приладу.',
      en: 'Designs sealed frame enclosures mounted between axles, wheel-end sensor cabling near hubs, and the dashboard enclosure for the cab unit.',
    },
    email: 'matviyivk3@gmail.com',
    city: { uk: 'Львів', en: 'Lviv' },
    linkedinUrl: process.env.NEXT_PUBLIC_LINKEDIN_MATVII || '',
  },
];

export function getTeamMemberById(id: TeamMember['id']): TeamMember {
  return TEAM_MEMBERS.find((m) => m.id === id) || TEAM_MEMBERS[0];
}

export function getOrganizationSameAs(): string[] {
  const links: string[] = [];
  if (SITE_CONFIG.social.youtubeUrl) links.push(SITE_CONFIG.social.youtubeUrl);
  if (SITE_CONFIG.social.linkedinCompanyUrl) links.push(SITE_CONFIG.social.linkedinCompanyUrl);
  for (const member of TEAM_MEMBERS) {
    if (member.linkedinUrl) links.push(member.linkedinUrl);
  }
  return links;
}
