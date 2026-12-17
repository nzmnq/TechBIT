import fs from 'node:fs';
import path from 'node:path';
import matter from 'gray-matter';
import { evaluate } from '@mdx-js/mdx';
import * as runtime from 'react/jsx-runtime';
import remarkGfm from 'remark-gfm';
import type { ComponentType } from 'react';
import { getTeamMemberById, type TeamMember } from './site-config';

const ARTICLES_DIR = path.join(process.cwd(), 'src', 'content', 'articles');

export interface ArticleMeta {
  slug: string;
  order: number;
  title: string;
  description: string;
  shortLead: string;
  category: string;
  publishedAt: string;
  updatedAt: string;
  readingTimeMinutes: number;
  authorId: TeamMember['id'];
  author: TeamMember;
}

export interface CompiledArticle extends ArticleMeta {
  Content: ComponentType<{ components?: Record<string, ComponentType<Record<string, unknown>>> }>;
}

function parseArticleFile(filename: string): { meta: ArticleMeta; content: string } {
  const fullPath = path.join(ARTICLES_DIR, filename);
  const raw = fs.readFileSync(fullPath, 'utf-8');
  const { data, content } = matter(raw);

  const slug = String(data.slug || filename.replace(/\.mdx$/, ''));
  const authorId = (data.authorId as TeamMember['id']) || 'nazarii';

  return {
    meta: {
      slug,
      order: Number(data.order || 99),
      title: String(data.title),
      description: String(data.description),
      shortLead: String(data.shortLead || data.description),
      category: String(data.category || 'Аналітика'),
      publishedAt: String(data.publishedAt),
      updatedAt: String(data.updatedAt || data.publishedAt),
      readingTimeMinutes: Number(data.readingTimeMinutes || 4),
      authorId,
      author: getTeamMemberById(authorId),
    },
    content,
  };
}

export function getAllArticles(): ArticleMeta[] {
  if (!fs.existsSync(ARTICLES_DIR)) return [];
  const files = fs
    .readdirSync(ARTICLES_DIR)
    .filter((file) => file.endsWith('.mdx'));

  return files
    .map((file) => parseArticleFile(file).meta)
    .sort((a, b) => a.order - b.order);
}

export function getAllArticleSlugs(): string[] {
  return getAllArticles().map((article) => article.slug);
}

export async function getArticleBySlug(slug: string): Promise<CompiledArticle | null> {
  if (!fs.existsSync(ARTICLES_DIR)) return null;
  const files = fs
    .readdirSync(ARTICLES_DIR)
    .filter((file) => file.endsWith('.mdx'));

  for (const file of files) {
    const parsed = parseArticleFile(file);
    if (parsed.meta.slug === slug) {
      const evaluated = await evaluate(parsed.content, {
        ...runtime,
        remarkPlugins: [remarkGfm],
      });
      return {
        ...parsed.meta,
        Content: evaluated.default as CompiledArticle['Content'],
      };
    }
  }

  return null;
}

export function formatUkDate(isoDate: string): string {
  const [year, month, day] = isoDate.split('-').map(Number);
  const months = [
    'січня',
    'лютого',
    'березня',
    'квітня',
    'травня',
    'червня',
    'липня',
    'серпня',
    'вересня',
    'жовтня',
    'листопада',
    'грудня',
  ];
  if (!year || !month || !day) return isoDate;
  return `${day} ${months[month - 1]} ${year} року`;
}
