import fs from 'node:fs';
import path from 'node:path';
import matter from 'gray-matter';

export interface ArticleAuthor {
  name: string;
  role: string;
}

export interface ArticleMediaInfo {
  width: number;
  height: number;
  poster?: string;
}

/** Address under `/media/articles/` -> its size in pixels. */
export type ArticleMedia = Record<string, ArticleMediaInfo>;

export interface ArticleMeta {
  slug: string;
  /** `mdx` is written in this repository. `md` comes from the backend and is not trusted. */
  format: 'md' | 'mdx';
  title: string;
  /** Shorter title for search results, without the brand. The page heading stays `title`. */
  seoTitle: string;
  description: string;
  lead: string;
  category: string;
  datePublished: string;
  dateModified: string;
  readingTimeMinutes: number;
  authorId: string;
  /** Replaces `authorId` when the author is not one of TEAM_MEMBERS. */
  author?: ArticleAuthor;
  media: ArticleMedia;
  keywords: string[];
  wordCount: number;
}

export interface ArticleData extends ArticleMeta {
  content: string;
}

const ARTICLES_DIR = path.join(process.cwd(), 'src', 'content', 'articles');

// No dots in the name: `.x.md` and `x.md.tmp` are files still being written.
// scripts/verify-site.mjs uses the same rule.
const ARTICLE_FILE = /^[\w-]+\.mdx?$/;

const MATTER_OPTIONS = {
  engines: {
    // By default gray-matter runs a header that starts with `---js`.
    javascript: () => {
      throw new Error('JavaScript front matter is not allowed');
    },
  },
};

function countWords(text: string): number {
  return text
    .replace(/!\[.*?\]\(.*?\)/g, ' ')
    .replace(/[#>*`_\[\]\(\)\-|]/g, ' ')
    .split(/\s+/)
    .filter(Boolean).length;
}

function parseAuthor(value: unknown): ArticleAuthor | undefined {
  const { name, role } = (value ?? {}) as Partial<ArticleAuthor>;
  return name ? { name: String(name), role: String(role ?? '') } : undefined;
}

function parseMedia(value: unknown): ArticleMedia {
  const media: ArticleMedia = {};
  for (const [address, info] of Object.entries((value ?? {}) as Partial<ArticleMedia>)) {
    const width = Number(info?.width);
    const height = Number(info?.height);
    if (width > 0 && height > 0) {
      media[address] = { width, height, ...(info?.poster ? { poster: String(info.poster) } : {}) };
    }
  }
  return media;
}

/** Slug -> file name. */
function listFiles(): Map<string, string> {
  if (!fs.existsSync(ARTICLES_DIR)) return new Map();
  // `x.mdx` sorts after `x.md`, so it wins when both exist.
  const files = fs.readdirSync(ARTICLES_DIR).filter((file) => ARTICLE_FILE.test(file)).sort();
  return new Map(files.map((file) => [path.parse(file).name, file]));
}

function readArticle(slug: string, file: string): ArticleData {
  const { data, content } = matter(fs.readFileSync(path.join(ARTICLES_DIR, file), 'utf8'), MATTER_OPTIONS);
  const words = countWords(content);

  return {
    slug,
    format: file.endsWith('.mdx') ? 'mdx' : 'md',
    title: String(data.title ?? ''),
    seoTitle: String(data.seoTitle ?? ''),
    description: String(data.description ?? ''),
    lead: String(data.lead ?? ''),
    category: String(data.category ?? 'Технічний розбір'),
    datePublished: String(data.datePublished ?? '2026-12-10'),
    dateModified: String(data.dateModified ?? data.datePublished ?? '2026-12-20'),
    readingTimeMinutes: Number(data.readingTimeMinutes ?? Math.max(3, Math.ceil(words / 180))),
    authorId: String(data.authorId ?? 'nazarii'),
    author: parseAuthor(data.author),
    media: parseMedia(data.media),
    keywords: Array.isArray(data.keywords) ? data.keywords.map(String) : [],
    wordCount: words,
    content,
  };
}

function descending(a: string, b: string): number {
  return a === b ? 0 : a < b ? 1 : -1;
}

/** Newest first. Same-day articles: the last modified one first, then by slug. */
export function getAllArticles(): ArticleMeta[] {
  return [...listFiles()]
    .map(([slug, file]) => readArticle(slug, file))
    .sort(
      (a, b) =>
        descending(a.datePublished, b.datePublished) ||
        descending(a.dateModified, b.dateModified) ||
        descending(b.slug, a.slug)
    );
}

export function getArticleBySlug(slug: string): ArticleData | null {
  const file = listFiles().get(slug);
  return file ? readArticle(slug, file) : null;
}
