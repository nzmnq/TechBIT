import type { Metadata } from 'next';
import {
  SITE_CONFIG,
  SITE_URL,
  TEAM_MEMBERS,
  getOrganizationSameAs,
  type Locale,
  type TeamMember,
} from './site-config';

/**
 * Взаємні пари двомовних сторінок (розділи 6 і 12 плану).
 * hreflang (uk, en, x-default) виводиться ТІЛЬКИ для цих пар.
 */
export const BILINGUAL_ROUTE_PAIRS: ReadonlyArray<{ uk: string; en: string }> = [
  { uk: '/', en: '/en/' },
  { uk: '/yak-pratsiuie/', en: '/en/how-it-works/' },
  { uk: '/pro-nas/', en: '/en/team/' },
  { uk: '/kontakty/', en: '/en/contact/' },
];

export function normalizePath(path: string): string {
  if (!path || path === '/') return '/';
  const withLeading = path.startsWith('/') ? path : `/${path}`;
  return withLeading.endsWith('/') ? withLeading : `${withLeading}/`;
}

export function absoluteUrl(path: string): string {
  const normalized = normalizePath(path);
  return `${SITE_URL}${normalized}`;
}

export function getAlternatePair(path: string): { uk: string; en: string } | undefined {
  const normalized = normalizePath(path);
  return BILINGUAL_ROUTE_PAIRS.find(
    (pair) => pair.uk === normalized || pair.en === normalized,
  );
}

interface BuildMetadataOptions {
  locale: Locale;
  path: string;
  title: string;
  description: string;
  type?: 'website' | 'article';
  publishedTime?: string;
  modifiedTime?: string;
  authorName?: string;
  noIndex?: boolean;
}

export function buildMetadata(options: BuildMetadataOptions): Metadata {
  const {
    locale,
    path,
    title,
    description,
    type = 'website',
    publishedTime,
    modifiedTime,
    authorName,
    noIndex = false,
  } = options;

  const canonicalPath = normalizePath(path);
  const canonicalUrl = absoluteUrl(canonicalPath);
  const pair = getAlternatePair(canonicalPath);
  const ogImageUrl = `${SITE_URL}${SITE_CONFIG.ogImage[locale]}`;
  const siteName = `${SITE_CONFIG.productName[locale]} — ${SITE_CONFIG.teamName}`;

  const alternates: Metadata['alternates'] = {
    canonical: canonicalUrl,
    ...(pair
      ? {
          languages: {
            uk: absoluteUrl(pair.uk),
            en: absoluteUrl(pair.en),
            'x-default': absoluteUrl(pair.uk),
          },
        }
      : {}),
  };

  return {
    title,
    description,
    alternates,
    robots: noIndex
      ? { index: false, follow: true }
      : { index: true, follow: true },
    openGraph: {
      title,
      description,
      url: canonicalUrl,
      siteName,
      locale: locale === 'uk' ? 'uk_UA' : 'en_US',
      type,
      ...(type === 'article' && publishedTime
        ? {
            publishedTime,
            modifiedTime: modifiedTime || publishedTime,
            authors: authorName ? [authorName] : undefined,
          }
        : {}),
      images: [
        {
          url: ogImageUrl,
          width: 1200,
          height: 630,
          alt: SITE_CONFIG.tagline[locale],
        },
      ],
    },
    twitter: {
      card: 'summary_large_image',
      title,
      description,
      images: [ogImageUrl],
    },
  };
}

export function getOrganizationJsonLd(locale: Locale) {
  const sameAs = getOrganizationSameAs();
  return {
    '@context': 'https://schema.org',
    '@type': 'Organization',
    '@id': `${SITE_URL}/#organization`,
    name: SITE_CONFIG.teamName,
    url: `${SITE_URL}/`,
    logo: `${SITE_URL}${SITE_CONFIG.logoPath}`,
    description: SITE_CONFIG.canonicalDescription[locale],
    telephone: SITE_CONFIG.contact.phoneDisplay,
    email: SITE_CONFIG.contact.email,
    address: {
      '@type': 'PostalAddress',
      addressLocality: locale === 'uk' ? 'Львів' : 'Lviv',
      addressCountry: 'UA',
    },
    ...(sameAs.length > 0 ? { sameAs } : {}),
  };
}

export function getWebSiteJsonLd(locale: Locale) {
  return {
    '@context': 'https://schema.org',
    '@type': 'WebSite',
    '@id': `${SITE_URL}/#website-${locale}`,
    name: SITE_CONFIG.tagline[locale],
    url: locale === 'uk' ? `${SITE_URL}/` : `${SITE_URL}/en/`,
    inLanguage: locale,
    publisher: {
      '@id': `${SITE_URL}/#organization`,
    },
  };
}

export interface BreadcrumbItem {
  name: string;
  path: string;
}

export function getBreadcrumbJsonLd(items: BreadcrumbItem[]) {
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

/**
 * Product без ціни й без відгуків (розділ 9 плану):
 * описує продукт для пошуковиків і ШІ без вигаданих offers/aggregateRating.
 */
export function getProductJsonLd(locale: Locale) {
  return {
    '@context': 'https://schema.org',
    '@type': 'Product',
    '@id': `${SITE_URL}/#product-${locale}`,
    name: SITE_CONFIG.tagline[locale],
    description: SITE_CONFIG.canonicalDescription[locale],
    image: [`${SITE_URL}${SITE_CONFIG.ogImage[locale]}`],
    category:
      locale === 'uk'
        ? 'Системи контролю температури й вібрації коліс та гальм вантажного транспорту'
        : 'Commercial truck and semi-trailer wheel and brake monitoring systems',
    brand: {
      '@type': 'Brand',
      name: SITE_CONFIG.teamName,
    },
    manufacturer: {
      '@id': `${SITE_URL}/#organization`,
    },
  };
}

export function getFaqJsonLd(items: ReadonlyArray<{ question: string; answer: string }>) {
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

export function getArticleJsonLd(params: {
  slug: string;
  title: string;
  description: string;
  publishedAt: string;
  updatedAt: string;
  author: TeamMember;
}) {
  const url = absoluteUrl(`/statti/${params.slug}/`);
  return {
    '@context': 'https://schema.org',
    '@type': 'Article',
    headline: params.title,
    description: params.description,
    inLanguage: 'uk',
    datePublished: params.publishedAt,
    dateModified: params.updatedAt,
    image: [`${SITE_URL}${SITE_CONFIG.ogImage.uk}`],
    mainEntityOfPage: {
      '@type': 'WebPage',
      '@id': url,
    },
    author: {
      '@type': 'Person',
      name: params.author.name.uk,
      jobTitle: params.author.role.uk,
      worksFor: {
        '@id': `${SITE_URL}/#organization`,
      },
      ...(params.author.linkedinUrl ? { sameAs: [params.author.linkedinUrl] } : {}),
    },
    publisher: {
      '@id': `${SITE_URL}/#organization`,
    },
  };
}

export function getTeamPersonsJsonLd(locale: Locale) {
  return TEAM_MEMBERS.map((member) => ({
    '@context': 'https://schema.org',
    '@type': 'Person',
    name: member.name[locale],
    jobTitle: member.role[locale],
    description: member.experience[locale],
    email: `mailto:${member.email}`,
    address: {
      '@type': 'PostalAddress',
      addressLocality: member.city[locale],
      addressCountry: 'UA',
    },
    worksFor: {
      '@id': `${SITE_URL}/#organization`,
    },
    ...(member.linkedinUrl ? { sameAs: [member.linkedinUrl] } : {}),
  }));
}
