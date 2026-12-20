import type { MetadataRoute } from 'next';
import { getAllArticles } from '@/lib/articles';
import { absoluteUrl, getBilingualAlternate } from '@/lib/site-config';

export const dynamic = 'force-static';

const STATIC_PATHS: ReadonlyArray<{
  path: string;
  changeFrequency: MetadataRoute.Sitemap[number]['changeFrequency'];
  priority: number;
  lastModified: string;
}> = [
  { path: '/', changeFrequency: 'weekly', priority: 1.0, lastModified: '2026-12-20' },
  { path: '/yak-pratsiuie/', changeFrequency: 'monthly', priority: 0.9, lastModified: '2026-12-20' },
  { path: '/porivniannia/', changeFrequency: 'monthly', priority: 0.85, lastModified: '2026-12-20' },
  { path: '/pytannia/', changeFrequency: 'monthly', priority: 0.85, lastModified: '2026-12-20' },
  { path: '/pro-nas/', changeFrequency: 'monthly', priority: 0.75, lastModified: '2026-12-20' },
  { path: '/kontakty/', changeFrequency: 'monthly', priority: 0.8, lastModified: '2026-12-20' },
  { path: '/statti/', changeFrequency: 'weekly', priority: 0.85, lastModified: '2026-12-20' },
  { path: '/polityka-konfidentsiinosti/', changeFrequency: 'yearly', priority: 0.3, lastModified: '2026-12-20' },
  { path: '/en/', changeFrequency: 'weekly', priority: 0.9, lastModified: '2026-12-20' },
  { path: '/en/how-it-works/', changeFrequency: 'monthly', priority: 0.85, lastModified: '2026-12-20' },
  { path: '/en/market/', changeFrequency: 'monthly', priority: 0.8, lastModified: '2026-12-20' },
  { path: '/en/team/', changeFrequency: 'monthly', priority: 0.7, lastModified: '2026-12-20' },
  { path: '/en/contact/', changeFrequency: 'monthly', priority: 0.75, lastModified: '2026-12-20' },
];

export default function sitemap(): MetadataRoute.Sitemap {
  const entries: MetadataRoute.Sitemap = STATIC_PATHS.map((item) => {
    const pair = getBilingualAlternate(item.path);
    return {
      url: absoluteUrl(item.path),
      lastModified: new Date(item.lastModified),
      changeFrequency: item.changeFrequency,
      priority: item.priority,
      ...(pair
        ? {
            alternates: {
              languages: {
                uk: absoluteUrl(pair.uk),
                en: absoluteUrl(pair.en),
              },
            },
          }
        : {}),
    };
  });

  const articles = getAllArticles();
  for (const article of articles) {
    entries.push({
      url: absoluteUrl(`/statti/${article.slug}/`),
      lastModified: new Date(article.dateModified),
      changeFrequency: 'monthly',
      priority: 0.75,
    });
  }

  return entries;
}
