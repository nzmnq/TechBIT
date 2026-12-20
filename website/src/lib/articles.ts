import fs from 'node:fs';
import path from 'node:path';
import matter from 'gray-matter';

export interface ArticleMeta {
  slug: string;
  title: string;
  description: string;
  lead: string;
  category: string;
  datePublished: string;
  dateModified: string;
  readingTimeMinutes: number;
  authorId: string;
  keywords: string[];
  wordCount: number;
}

export interface ArticleData extends ArticleMeta {
  content: string;
}

const ARTICLES_DIR = path.join(process.cwd(), 'src', 'content', 'articles');

function countWords(text: string): number {
  return text
    .replace(/[#>*`_\[\]\(\)\-|]/g, ' ')
    .split(/\s+/)
    .filter(Boolean).length;
}

export function getAllArticles(): ArticleMeta[] {
  if (!fs.existsSync(ARTICLES_DIR)) return [];
  const files = fs.readdirSync(ARTICLES_DIR).filter((f) => f.endsWith('.mdx'));

  const items = files.map((file) => {
    const slug = file.replace(/\.mdx$/, '');
    const raw = fs.readFileSync(path.join(ARTICLES_DIR, file), 'utf8');
    const { data, content } = matter(raw);
    const words = countWords(content);

    return {
      slug,
      title: String(data.title ?? ''),
      description: String(data.description ?? ''),
      lead: String(data.lead ?? ''),
      category: String(data.category ?? 'Технічний розбір'),
      datePublished: String(data.datePublished ?? '2026-12-10'),
      dateModified: String(data.dateModified ?? data.datePublished ?? '2026-12-20'),
      readingTimeMinutes: Number(data.readingTimeMinutes ?? Math.max(3, Math.ceil(words / 180))),
      authorId: String(data.authorId ?? 'nazarii'),
      keywords: Array.isArray(data.keywords) ? data.keywords.map(String) : [],
      wordCount: words,
    } satisfies ArticleMeta;
  });

  return items.sort((a, b) => (a.datePublished < b.datePublished ? 1 : -1));
}

export function getArticleBySlug(slug: string): ArticleData | null {
  const fullPath = path.join(ARTICLES_DIR, `${slug}.mdx`);
  if (!fs.existsSync(fullPath)) return null;
  const raw = fs.readFileSync(fullPath, 'utf8');
  const { data, content } = matter(raw);
  const words = countWords(content);

  return {
    slug,
    title: String(data.title ?? ''),
    description: String(data.description ?? ''),
    lead: String(data.lead ?? ''),
    category: String(data.category ?? 'Технічний розбір'),
    datePublished: String(data.datePublished ?? '2026-12-10'),
    dateModified: String(data.dateModified ?? data.datePublished ?? '2026-12-20'),
    readingTimeMinutes: Number(data.readingTimeMinutes ?? Math.max(3, Math.ceil(words / 180))),
    authorId: String(data.authorId ?? 'nazarii'),
    keywords: Array.isArray(data.keywords) ? data.keywords.map(String) : [],
    wordCount: words,
    content,
  };
}
