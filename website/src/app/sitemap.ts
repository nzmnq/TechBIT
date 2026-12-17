import type { MetadataRoute } from 'next';
import { getAllArticles } from '@/lib/articles';
import { SITE_CONFIG } from '@/lib/site-config';
import { absoluteUrl, getAlternatePair } from '@/lib/seo';

export const dynamic = 'force-static';

interface StaticRouteEntry {
  path: string;
  priority: number;
  changeFrequency: MetadataRoute.Sitemap[number]['changeFrequency'];
}

const STATIC_ROUTES: StaticRouteEntry[] = [
  { path: '/', priority: 1.0, changeFrequency: 'weekly' },
  { path: '/yak-pratsiuie/', priority: 0.9, changeFrequency: 'monthly' },
  { path: '/porivniannia/', priority: 0.85, changeFrequency: 'monthly' },
  { path: '/pytannia/', priority: 0.85, changeFrequency: 'monthly' },
  { path: '/pro-nas/', priority: 0.8, changeFrequency: 'monthly' },
  { path: '/kontakty/', priority: 0.85, changeFrequency: 'monthly' },
  { path: '/statti/', priority: 0.8, changeFrequency: 'weekly' },
  { path: '/polityka-konfidentsiinosti/', priority: 0.3, changeFrequency: 'yearly' },
  { path: '/en/', priority: 0.9, changeFrequency: 'weekly' },
  { path: '/en/how-it-works/', priority: 0.8, changeFrequency: 'monthly' },
  { path: '/en/market/', priority: 0.8, changeFrequency: 'monthly' },
  { path: '/en/team/', priority: 0.75, changeFrequency: 'monthly' },
  { path: '/en/contact/', priority: 0.75, changeFrequency: 'monthly' },
];

export default function sitemap(): MetadataRoute.Sitemap {
  const staticEntries: MetadataRoute.Sitemap = STATIC_ROUTES.map((route) => {
    const pair = getAlternatePair(route.path);
    return {
      url: absoluteUrl(route.path),
      lastModified: SITE_CONFIG.publishedDate,
      changeFrequency: route.changeFrequency,
      priority: route.priority,
      ...(pair
        ? {
            alternates: {
              languages: {
                uk: absoluteUrl(pair.uk),
                en: absoluteUrl(pair.en),
                'x-default': absoluteUrl(pair.uk),
              },
            },
          }
        : {}),
    };
  });

  const articleEntries: MetadataRoute.Sitemap = getAllArticles().map((article) => ({
    url: absoluteUrl(`/statti/${article.slug}/`),
    lastModified: article.updatedAt,
    changeFrequency: 'monthly',
    priority: 0.75,
  }));

  return [...staticEntries, ...articleEntries];
}
