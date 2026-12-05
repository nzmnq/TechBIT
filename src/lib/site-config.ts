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
 * Перед запуском на бойовому домені оновіть назву продукту, SITE_URL, телефон і посилання на соцмережі.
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
    uk: 'Осьовик — система контролю гальм і коліс від TechBIT, яка безперервно вимірює температуру й вібрацію на кожній осі тягача та причепа й попереджає водія про перегрів у кабіні.',
    en: 'Osovyk is a wheel and brake monitoring system by TechBIT that continuously measures temperature and vibration on every tractor and trailer axle and alerts the driver inside the cab.',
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
    phoneDisplay: process.env.NEXT_PUBLIC_CONTACT_PHONE_DISPLAY || '+380 (99) 604-85-08',
    phoneHref: process.env.NEXT_PUBLIC_CONTACT_PHONE_HREF || 'tel:+380996048508',
    viberHref: process.env.NEXT_PUBLIC_CONTACT_VIBER || 'viber://chat?number=%2B380996048508',
    telegramHref: process.env.NEXT_PUBLIC_CONTACT_TELEGRAM || 'https://t.me/techbit_ua',
    telegramHandle: process.env.NEXT_PUBLIC_CONTACT_TELEGRAM_HANDLE || '@techbit_ua',
    email: process.env.NEXT_PUBLIC_CONTACT_EMAIL || 'nazar.doskochynskyi@gmail.com',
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
  publishedDate: '2026-12-05',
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
      uk: 'Електроніка та живлення 24 В',
      en: 'Electronics & 24V Vehicle Power',
    },
    experience: {
      uk: 'Проєктує електроніку осьових датчиків, захист від стрибків напруги в бортовій мережі 24 В і живлення вузлів на причепах.',
      en: 'Designs axle sensor hardware, protection for 24V commercial vehicle electrical systems, and power modules for semi-trailers.',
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
      uk: 'Алгоритми й бездротовий зв’язок',
      en: 'Signal Logic & Wireless Link',
    },
    experience: {
      uk: 'Відповідає за логіку порівняння лівого й правого колеса на осі, бездротову передачу даних із причепа та екран у кабіні.',
      en: 'Builds left-versus-right axle comparison logic, wireless trailer-to-cab data transmission, and in-cab driver alert software.',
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
      uk: 'Корпуси, кріплення й монтаж',
      en: 'Mechanical Mounting & Enclosures',
    },
    experience: {
      uk: 'Розробляє герметичні корпуси для роботи біля ступиці, кріплення на осі тягача й причепа та процедуру встановлення.',
      en: 'Designs sealed wheel-end enclosures, tractor and trailer axle mounts, and practical workshop installation workflows.',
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
