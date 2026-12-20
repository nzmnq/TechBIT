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
        ? 'Українська компанія TechBIT зі Львова, розробник системи безперервного контролю гальм, коліс і підшипників комерційних вантажівок та напівпричепів WheelGuard.'
        : 'TechBIT in Lviv, Ukraine, developing WheelGuard — a continuous wheel, brake, and hub-bearing monitoring system for commercial trucks and semi-trailers.',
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
 * Product schema intentionally omits offers/price, fake reviews, and proprietary
 * engineering internals — highlighting B2B fleet value and AI search discoverability.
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
        ? 'Системи безперервного контролю гальм, коліс і підшипників комерційних вантажівок та напівпричепів'
        : 'Commercial truck and semi-trailer wheel, brake, and hub-bearing monitoring systems',
    description:
      locale === 'uk'
        ? 'WheelGuard — система безперервного контролю стану гальм, ступиць і підшипників тягачів та напівпричепів. Власний алгоритм виявляє перегрів і знос на ранній стадії та відсіює хибні тривоги на спусках, попереджаючи водія на 3.5-дюймовому дисплеї та диспетчера автопарку.'
        : 'WheelGuard continuously monitors brakes, hubs, and wheel bearings on commercial tractors and semi-trailers. Its proprietary algorithm detects overheating and wear early while filtering false alarms on descents, alerting the driver on a 3.5-inch cab display and fleet dispatch.',
    image: [
      absoluteUrl(MEDIA.truck360.posterUrl),
      absoluteUrl(MEDIA.truckZoom.posterUrl),
    ],
    url: locale === 'uk' ? absoluteUrl('/') : absoluteUrl('/en/'),
    audience: {
      '@type': 'BusinessAudience',
      audienceType:
        locale === 'uk'
          ? 'Власники вантажних автопарків, перевізники, рефрижераторні парки, механіки та диспетчери'
          : 'Commercial freight fleets, reefer operators, fleet managers, chief mechanics, and dispatchers',
    },
    additionalProperty: [
      {
        '@type': 'PropertyValue',
        name: locale === 'uk' ? 'Призначення' : 'Application',
        value:
          locale === 'uk'
            ? 'Тягачі, напівпричепи, рефрижератори, парки зі змінними причепами'
            : 'Heavy tractors, semi-trailers, reefers, and swappable trailer fleets',
      },
      {
        '@type': 'PropertyValue',
        name: locale === 'uk' ? 'Живлення та обслуговування' : 'Power & maintenance',
        value:
          locale === 'uk'
            ? 'Штатне живлення 24 В, без батарейок у колесах; дисплей USB 5 В'
            : 'Standard 24V vehicle power, zero wheel batteries; USB 5V cab display',
      },
      {
        '@type': 'PropertyValue',
        name: locale === 'uk' ? 'Сповіщення' : 'Alerts & connectivity',
        value:
          locale === 'uk'
            ? '3.5-дюймовий екран і звуковий сигнал у кабіні + 1 SIM з геолокацією диспетчеру'
            : '3.5-inch cab display with audible alert + single SIM with GNSS location for dispatch',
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
          ? 'WheelGuard — 3D-огляд 360° системи контролю коліс і гальм на автопоїзді'
          : 'WheelGuard — 3D-огляд захищеного бортового блоку на рамі вантажівки'
        : is360
          ? 'WheelGuard — 360° 3D overview of truck and semi-trailer wheel monitoring'
          : 'WheelGuard — 3D overview of the sealed chassis onboard unit',
    description:
      locale === 'uk'
        ? is360
          ? 'Оглядовий 3D-рендер автопоїзда з WheelGuard: безперервний контроль коліс тягача та напівпричепа, захищені бортові блоки на рамі й дисплей у кабіні водія.'
          : '3D-візуалізація захищеного розміщення бортового обладнання WheelGuard на рамі вантажівки зі штатним живленням 24 В.'
        : is360
          ? '360-degree 3D render showing WheelGuard monitoring across tractor and semi-trailer wheel ends with a 3.5-inch cab display.'
          : '3D render highlighting the sealed chassis-mounted WheelGuard unit running on standard 24V power.',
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
    name: locale === 'uk' ? 'Команда TechBIT — розробники WheelGuard' : 'TechBIT Team — WheelGuard',
    itemListElement: TEAM_MEMBERS.map((m, idx) => ({
      '@type': 'ListItem',
      position: idx + 1,
      item: {
        '@type': 'Person',
        '@id': `${SITE_URL}/#person-${m.id}`,
        name: locale === 'uk' ? m.nameUk : m.nameEn,
        jobTitle: locale === 'uk' ? m.roleUk : m.roleEn,
        description: locale === 'uk' ? m.bioUk : m.bioEn,
        worksFor: { '@id': ORG_ID },
      },
    })),
  };
}
