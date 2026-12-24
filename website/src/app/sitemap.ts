import type { MetadataRoute } from 'next';
import { getAllArticles } from '@/lib/articles';
import { absoluteUrl, getBilingualAlternate } from '@/lib/site-config';

export const dynamic = 'force-static';

/* No dates here: a date that does not match a real change teaches Google to ignore them all. */
const STATIC_PATHS: ReadonlyArray<{
  path: string;
  changeFrequency: MetadataRoute.Sitemap[number]['changeFrequency'];
  priority: number;
}> = [
  { path: '/', changeFrequency: 'weekly', priority: 1.0 },
  { path: '/yak-pratsiuie/', changeFrequency: 'monthly', priority: 0.9 },
  { path: '/porivniannia/', changeFrequency: 'monthly', priority: 0.85 },
  { path: '/pytannia/', changeFrequency: 'monthly', priority: 0.85 },
  { path: '/pro-nas/', changeFrequency: 'monthly', priority: 0.75 },
  { path: '/kontakty/', changeFrequency: 'monthly', priority: 0.8 },
  { path: '/statti/', changeFrequency: 'weekly', priority: 0.85 },
  { path: '/polityka-konfidentsiinosti/', changeFrequency: 'yearly', priority: 0.3 },
  { path: '/en/', changeFrequency: 'weekly', priority: 0.9 },
  { path: '/en/how-it-works/', changeFrequency: 'monthly', priority: 0.85 },
  { path: '/en/market/', changeFrequency: 'monthly', priority: 0.8 },
  { path: '/en/team/', changeFrequency: 'monthly', priority: 0.7 },
  { path: '/en/contact/', changeFrequency: 'monthly', priority: 0.75 },
];

export default function sitemap(): MetadataRoute.Sitemap {
  const articles = getAllArticles();
  const newestArticle = articles.map((article) => article.dateModified).sort().at(-1);

  const entries: MetadataRoute.Sitemap = STATIC_PATHS.map((item) => {
    const pair = getBilingualAlternate(item.path);
    return {
      url: absoluteUrl(item.path),
      ...(item.path === '/statti/' && newestArticle ? { lastModified: new Date(newestArticle) } : {}),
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
