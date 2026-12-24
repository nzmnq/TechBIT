import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { MDXRemote } from 'next-mdx-remote/rsc';
import remarkGfm from 'remark-gfm';
import { isArticlePhoto, rehypeArticleMedia } from '@/lib/article-media';
import { getAllArticles, getArticleBySlug, type ArticleMeta } from '@/lib/articles';
import { BRAND, TEAM_MEMBERS } from '@/lib/site-config';
import {
  buildArticleJsonLd,
  buildBreadcrumbJsonLd,
  buildPageMetadata,
} from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

interface PageProps {
  params: Promise<{ slug: string }>;
}

function getByline({ author, authorId }: ArticleMeta) {
  if (author) {
    const initials = author.name
      .split(/\s+/)
      .map((word) => /[\p{L}\p{N}]/u.exec(word)?.[0] ?? '')
      .join('')
      .slice(0, 2)
      .toUpperCase();
    return { ...author, initials };
  }
  const member = TEAM_MEMBERS.find((m) => m.id === authorId) ?? TEAM_MEMBERS[0];
  return { name: member.nameUk, role: member.roleUk, initials: member.initials };
}

export function generateStaticParams() {
  return getAllArticles().map((article) => ({ slug: article.slug }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { slug } = await params;
  const article = getArticleBySlug(slug);
  if (!article) return {};
  const title = article.seoTitle || article.title;

  return buildPageMetadata({
    locale: 'uk',
    path: `/statti/${article.slug}/`,
    title,
    // The template adds the brand; a title that names it already stays as it is.
    useRawTitle: title.includes(BRAND.productName),
    description: article.description,
    type: 'article',
    publishedTime: article.datePublished,
    modifiedTime: article.dateModified,
  });
}

export default async function ArticleDetailPage({ params }: PageProps) {
  const { slug } = await params;
  const article = getArticleBySlug(slug);
  if (!article) notFound();

  const author = getByline(article);
  // The next three in the list, starting over at its end, so every article gets links.
  const all = getAllArticles();
  const position = all.findIndex((item) => item.slug === article.slug);
  const related = [...all.slice(position + 1), ...all.slice(0, position)].slice(0, 3);

  return (
    <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={[
          buildBreadcrumbJsonLd([
            { name: 'Головна', path: '/' },
            { name: 'Статті', path: '/statti/' },
            { name: article.title, path: `/statti/${article.slug}/` },
          ]),
          buildArticleJsonLd({
            title: article.title,
            description: article.description,
            path: `/statti/${article.slug}/`,
            datePublished: article.datePublished,
            dateModified: article.dateModified,
            authorId: article.authorId,
            author: article.author,
            photos: Object.keys(article.media).filter(isArticlePhoto),
            wordCount: article.wordCount,
            keywords: article.keywords,
          }),
        ]}
      />

      <Breadcrumbs
        items={[
          { name: 'Головна', href: '/' },
          { name: 'Статті', href: '/statti/' },
          { name: article.title },
        ]}
      />

      <article>
        <header className="border-b border-ink/10 pb-6">
          <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
            <span className="rounded-md bg-surface-subtle px-2.5 py-1 font-semibold text-ink-secondary">
              {article.category}
            </span>
            <time dateTime={article.datePublished} className="tabular-nums">
              Опубліковано: {article.datePublished}
            </time>
            <span aria-hidden="true">·</span>
            <time dateTime={article.dateModified} className="tabular-nums">
              Оновлено: {article.dateModified}
            </time>
            <span aria-hidden="true">·</span>
            <span className="tabular-nums">{article.readingTimeMinutes} хв читання</span>
          </div>

          <h1 className="ds-display mt-3 text-[2rem] text-ink sm:text-[2.6rem]">
            {article.title}
          </h1>

          {article.lead ? (
            <p className="mt-4 max-w-[68ch] rounded-2xl bg-white p-5 text-base leading-relaxed text-ink shadow-[0_0_0_1px_rgb(17_22_28/0.08)]">
              {article.lead}
            </p>
          ) : null}

          <div className="mt-5 flex items-center gap-3 text-sm">
            <span
              aria-hidden="true"
              className="flex h-10 w-10 items-center justify-center rounded-xl bg-ink text-xs font-semibold text-white"
            >
              {author.initials}
            </span>
            <div>
              <p className="font-semibold text-ink">{author.name}</p>
              {author.role ? <p className="text-xs text-ink-muted">{author.role}</p> : null}
            </div>
          </div>
        </header>

        <div className="prose-wg mt-8 overflow-x-auto">
          <MDXRemote
            source={article.content}
            options={{
              mdxOptions: {
                remarkPlugins: [remarkGfm],
                ...(article.format === 'md'
                  ? {
                      // Plain Markdown: `{…}`, `import` and tags in it are never code.
                      format: 'md',
                      rehypePlugins: [[rehypeArticleMedia, article.media]],
                    }
                  : {}),
              },
            }}
          />
        </div>
      </article>

      <section className="mt-12 surface-card rounded-none p-6 sm:p-7">
        <h2 className="text-lg font-semibold text-ink">
          Обговорити контроль коліс WheelGuard для вашого автопарку
        </h2>
        <p className="mt-1.5 text-sm text-ink-secondary">
          Пояснимо комплектацію на вашу схему тягачів і напівпричепів. Ціна формується за запитом.
        </p>
        <div className="mt-4">
          <ContactActions locale="uk" compact />
        </div>
      </section>

      <section aria-labelledby="related-heading" className="mt-12">
        <h2 id="related-heading" className="text-xl font-semibold text-ink">
          Інші технічні матеріали
        </h2>
        <div className="mt-4 grid gap-4 sm:grid-cols-3">
          {related.map((item) => (
            <article key={item.slug} className="surface-card surface-card-interactive flex flex-col justify-between rounded-2xl p-5">
              <div>
                <p className="text-xs font-semibold text-ink-muted">{item.category}</p>
                <h3 className="mt-2 text-sm font-semibold leading-snug text-ink">
                  <Link href={`/statti/${item.slug}/`} className="hover:text-accent-text">
                    {item.title}
                  </Link>
                </h3>
              </div>
              <Link
                href={`/statti/${item.slug}/`}
                className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-accent-text"
              >
                <span>Читати</span>
                <ArrowRightIcon size={13} />
              </Link>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
