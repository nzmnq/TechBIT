import type { Metadata } from 'next';
import {
  absoluteUrl,
  BRAND,
  CONTACTS,
  getBilingualAlternate,
  MEDIA,
  SITE_URL,
  TEAM_MEMBERS,
  type Locale,
} from './site-config';

interface PageMetadataOptions {
  locale: Locale;
  path: string;
  title: string;
  description: string;
  useRawTitle?: boolean;
  type?: 'website' | 'article';
  publishedTime?: string;
  modifiedTime?: string;
}

export function buildPageMetadata({
  locale,
  path,
  title,
  description,
  useRawTitle = false,
  type = 'website',
  publishedTime,
  modifiedTime,
}: PageMetadataOptions): Metadata {
  const canonical = absoluteUrl(path);
  const pair = getBilingualAlternate(path);
  const ogImage = locale === 'uk' ? absoluteUrl(BRAND.ogImageUk) : absoluteUrl(BRAND.ogImageEn);
  const fullTitle = useRawTitle ? title : `${title} | ${BRAND.productName} (${BRAND.companyName})`;

  const languages: Record<string, string> | undefined = pair
    ? {
        uk: absoluteUrl(pair.uk),
        en: absoluteUrl(pair.en),
        'x-default': absoluteUrl(pair.uk),
      }
    : undefined;

  return {
    title: useRawTitle ? { absolute: title } : title,
    description,
    alternates: {
      canonical,
      ...(languages ? { languages } : {}),
    },
    openGraph: {
      type,
      url: canonical,
      title: fullTitle,
      description,
      siteName: `${BRAND.productName} — ${BRAND.companyName}`,
      locale: locale === 'uk' ? 'uk_UA' : 'en_US',
      images: [
        {
          url: ogImage,
          width: 1200,
          height: 630,
          alt:
            locale === 'uk'
              ? 'WheelGuard від TechBIT — система контролю гальм, коліс і підшипників вантажівок'
              : 'WheelGuard by TechBIT — heavy truck and semi-trailer wheel, brake, and bearing monitoring',
        },
      ],
      ...(type === 'article' && publishedTime
        ? {
            publishedTime,
            modifiedTime: modifiedTime ?? publishedTime,
          }
        : {}),
    },
    twitter: {
      card: 'summary_large_image',
      title: fullTitle,
      description,
      images: [ogImage],
    },
  };
}

export const ORG_ID = `${SITE_URL}/#organization`;
export const WEBSITE_ID = `${SITE_URL}/#website`;
export const PRODUCT_ID = `${SITE_URL}/#wheelguard`;

export function buildOrganizationJsonLd(locale: Locale) {
  return {
    '@context': 'https://schema.org',
    '@type': 'Organization',
    '@id': ORG_ID,
    name: BRAND.companyName,
    alternateName: `${BRAND.productName} by ${BRAND.companyName}`,
    url: SITE_URL,
    logo: {
      '@type': 'ImageObject',
      url: absoluteUrl(BRAND.logoUrl),
    },
    description:
      locale === 'uk'
        ? 'Інженерна команда TechBIT зі Львова, розробник системи безперервного контролю гальм, коліс і підшипників вантажівок та напівпричепів WheelGuard.'
        : 'Engineering team TechBIT in Lviv, Ukraine, developing WheelGuard — a continuous wheel, brake, and hub-bearing monitoring system for heavy trucks and semi-trailers.',
    address: {
      '@type': 'PostalAddress',
      addressLocality: locale === 'uk' ? 'Львів' : 'Lviv',
      addressCountry: 'UA',
    },
    email: CONTACTS.email,
    telephone: CONTACTS.phoneE164,
    sameAs: [CONTACTS.telegramHref],
    contactPoint: [
      {
        '@type': 'ContactPoint',
        contactType: 'sales',
        telephone: CONTACTS.phoneE164,
        email: CONTACTS.email,
        availableLanguage: ['uk', 'en'],
        areaServed: ['UA', 'EU'],
      },
    ],
    founder: TEAM_MEMBERS.map((m) => ({
      '@type': 'Person',
      '@id': `${SITE_URL}/#person-${m.id}`,
      name: locale === 'uk' ? m.nameUk : m.nameEn,
      jobTitle: locale === 'uk' ? m.roleUk : m.roleEn,
      email: m.email,
    })),
  };
}

export function buildWebSiteJsonLd(locale: Locale) {
  return {
    '@context': 'https://schema.org',
    '@type': 'WebSite',
    '@id': WEBSITE_ID,
    url: SITE_URL,
    name: `${BRAND.productName} — ${BRAND.companyName}`,
    inLanguage: locale === 'uk' ? 'uk-UA' : 'en-US',
    publisher: { '@id': ORG_ID },
  };
}

/**
 * Product schema intentionally omits offers/price and fake aggregateRating/reviews
 * per commercial policy ("Ціна за запитом") and Schema.org truthfulness rules.
 */
export function buildProductJsonLd(locale: Locale) {
  return {
    '@context': 'https://schema.org',
    '@type': 'Product',
    '@id': PRODUCT_ID,
    name: BRAND.productName,
    brand: {
      '@type': 'Brand',
      name: BRAND.companyName,
    },
    manufacturer: { '@id': ORG_ID },
    category:
      locale === 'uk'
        ? 'Системи контролю температури та вібрації коліс, гальм і підшипників вантажівок'
        : 'Commercial truck wheel, brake, and hub-bearing temperature and vibration monitoring systems',
    description:
      locale === 'uk'
        ? 'WheelGuard — система безперервного контролю температури та вібрації кожного колеса тягача й напівпричепа. Один компактний модуль на рамі обслуговує 4 колеса (2 осі), бездротово передає дані на 3.5-дюймовий дисплей у кабіні водія та сповіщає диспетчера.'
        : 'WheelGuard continuously monitors temperature and vibration across tractor and semi-trailer wheel ends. One compact frame module serves 4 wheels (2 axles), pairing wirelessly with a 3.5-inch cab display unit and dispatcher telemetry.',
    image: [
      absoluteUrl(MEDIA.truck360.posterUrl),
      absoluteUrl(MEDIA.truckZoom.posterUrl),
    ],
    url: locale === 'uk' ? absoluteUrl('/') : absoluteUrl('/en/'),
    additionalProperty: [
      {
        '@type': 'PropertyValue',
        name: locale === 'uk' ? 'Каналів на один рамний модуль' : 'Wheels per frame module',
        value: '4 (2 axle pairs)',
      },
      {
        '@type': 'PropertyValue',
        name: locale === 'uk' ? 'Дисплей у кабіні' : 'Cab display unit',
        value: locale === 'uk' ? '3.5-дюймовий екран, енкодер, кнопка, зумер, USB 5 В' : '3.5-inch screen, rotary knob, button, audible buzzer, USB 5V',
      },
      {
        '@type': 'PropertyValue',
        name: locale === 'uk' ? 'Контрольовані параметри' : 'Monitored parameters',
        value: locale === 'uk' ? 'Температура + вібрація з парним порівнянням лівого і правого колеса осі' : 'Temperature + vibration with left/right axle-pair differential analysis',
      },
    ],
  };
}

export function buildVideoObjectJsonLd(
  variant: 'truck360' | 'truckZoom',
  locale: Locale,
  pagePath: string
) {
  const asset = MEDIA[variant];
  const is360 = variant === 'truck360';
  return {
    '@context': 'https://schema.org',
    '@type': 'VideoObject',
    name:
      locale === 'uk'
        ? is360
          ? 'WheelGuard — 3D-огляд 360° встановлення системи контролю коліс на тягачі та напівпричепі'
          : 'WheelGuard — 3D-візуалізація рамного модуля на 4 колеса, кабельних трас і блоку кабіни'
        : is360
          ? 'WheelGuard — 360° 3D overview of wheel monitoring installation on tractor and semi-trailer'
          : 'WheelGuard — 3D close-up of the 4-wheel frame module, sensor harness, and cab unit',
    description:
      locale === 'uk'
        ? is360
          ? 'Оглядовий 3D-рендер автопоїзда: 8 точок контролю (4 колеса тягача + 4 робочі колеса напівпричепа), два модулі на рамі, радіоантени та індикатор у кабіні водія.'
          : 'Детальний 3D-рендер монтажу герметичного рамного модуля WheelGuard, чотирьох сенсорних ліній до колісних вузлів і живлення на рамі тягача.'
        : is360
          ? '360-degree 3D render showing 8 monitored wheel positions across tractor and semi-trailer, two frame modules, wireless antennas, and cab indicator.'
          : 'Close-up 3D render inspecting the chassis-mounted 4-wheel WheelGuard module, four orange wheel-end sensor cables, antenna feed, and cab indicator.',
    thumbnailUrl: [absoluteUrl(asset.posterUrl)],
    contentUrl: absoluteUrl(asset.videoUrl),
    embedUrl: absoluteUrl(pagePath),
    uploadDate: asset.uploadDate,
    duration: asset.durationIso,
    inLanguage: locale === 'uk' ? 'uk-UA' : 'en-US',
    publisher: { '@id': ORG_ID },
  };
}

export function buildBreadcrumbJsonLd(
  items: ReadonlyArray<{ name: string; path: string }>
) {
  return {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: items.map((item, idx) => ({
      '@type': 'ListItem',
      position: idx + 1,
      name: item.name,
      item: absoluteUrl(item.path),
    })),
  };
}

export function buildFaqJsonLd(items: ReadonlyArray<{ question: string; answer: string }>) {
  return {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: items.map((item) => ({
      '@type': 'Question',
      name: item.question,
      acceptedAnswer: {
        '@type': 'Answer',
        text: item.answer,
      },
    })),
  };
}

export function buildArticleJsonLd(options: {
  title: string;
  description: string;
  path: string;
  datePublished: string;
  dateModified: string;
  authorId: string;
  wordCount: number;
  keywords: string[];
}) {
  const member = TEAM_MEMBERS.find((m) => m.id === options.authorId) ?? TEAM_MEMBERS[0];
  return {
    '@context': 'https://schema.org',
    '@type': 'Article',
    headline: options.title,
    description: options.description,
    url: absoluteUrl(options.path),
    mainEntityOfPage: {
      '@type': 'WebPage',
      '@id': absoluteUrl(options.path),
    },
    image: [absoluteUrl(BRAND.ogImageUk)],
    datePublished: options.datePublished,
    dateModified: options.dateModified,
    wordCount: options.wordCount,
    keywords: options.keywords.join(', '),
    inLanguage: 'uk-UA',
    author: {
      '@type': 'Person',
      '@id': `${SITE_URL}/#person-${member.id}`,
      name: member.nameUk,
      jobTitle: member.roleUk,
    },
    publisher: { '@id': ORG_ID },
  };
}

export function buildTeamPersonsJsonLd(locale: Locale) {
  return {
    '@context': 'https://schema.org',
    '@type': 'ItemList',
    name: locale === 'uk' ? 'Команда TechBIT — розробники WheelGuard' : 'TechBIT Team — WheelGuard Engineers',
    itemListElement: TEAM_MEMBERS.map((m, idx) => ({
      '@type': 'ListItem',
      position: idx + 1,
      item: {
        '@type': 'Person',
        '@id': `${SITE_URL}/#person-${m.id}`,
        name: locale === 'uk' ? m.nameUk : m.nameEn,
        jobTitle: locale === 'uk' ? m.roleUk : m.roleEn,
        description: locale === 'uk' ? m.bioUk : m.bioEn,
        email: m.email,
        worksFor: { '@id': ORG_ID },
      },
    })),
  };
}
