import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import {
  formatUkDate,
  getAllArticles,
  getAllArticleSlugs,
  getArticleBySlug,
} from '@/lib/articles';
import {
  buildMetadata,
  getArticleJsonLd,
  getBreadcrumbJsonLd,
} from '@/lib/seo';
import { SITE_CONFIG } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

interface ArticlePageProps {
  params: Promise<{ slug: string }>;
}

export const dynamicParams = false;

export function generateStaticParams() {
  return getAllArticleSlugs().map((slug) => ({ slug }));
}

export async function generateMetadata({
  params,
}: ArticlePageProps): Promise<Metadata> {
  const { slug } = await params;
  const article = await getArticleBySlug(slug);
  if (!article) return {};

  return buildMetadata({
    locale: 'uk',
    path: `/statti/${article.slug}/`,
    title: article.title,
    description: article.description,
    type: 'article',
    publishedTime: article.publishedAt,
    modifiedTime: article.updatedAt,
    authorName: article.author.name.uk,
  });
}

export default async function ArticleDetailUkPage({ params }: ArticlePageProps) {
  const { slug } = await params;
  const article = await getArticleBySlug(slug);
  if (!article) notFound();

  const breadcrumbs = [
    { name: 'Головна', path: '/' },
    { name: 'Статті', path: '/statti/' },
    { name: article.title, path: `/statti/${article.slug}/` },
  ];

  const otherArticles = getAllArticles().filter((item) => item.slug !== article.slug).slice(0, 3);
  const MdxContent = article.Content;

  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(breadcrumbs)} />
      <JsonLd
        data={getArticleJsonLd({
          slug: article.slug,
          title: article.title,
          description: article.description,
          publishedAt: article.publishedAt,
          updatedAt: article.updatedAt,
          author: article.author,
        })}
      />

      <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={breadcrumbs} locale="uk" />

        <article className="surface-card rounded-2xl p-6 sm:p-10">
          <header className="border-b border-[#ece9e1] pb-6">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-semibold text-[#5d6878]">
              <span className="rounded-md bg-[#fff2eb] px-2.5 py-1 text-[#9a3412]">
                {article.category}
              </span>
              <span>{article.readingTimeMinutes} хв читання</span>
            </div>

            <h1 className="mt-3 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
              {article.title}
            </h1>

            <p className="mt-4 text-lg leading-relaxed text-[#475261]">
              {article.shortLead}
            </p>

            <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-[#5d6878]">
              <span>
                Автор:{' '}
                <Link
                  href="/pro-nas/"
                  className="font-semibold text-[#141920] underline decoration-[#cbd5e1] underline-offset-4 hover:text-[#c2410c]"
                >
                  {article.author.name.uk}
                </Link>{' '}
                ({article.author.role.uk})
              </span>
              <span>
                Опубліковано:{' '}
                <time dateTime={article.publishedAt} className="font-semibold text-[#141920]">
                  {formatUkDate(article.publishedAt)}
                </time>
              </span>
              {article.updatedAt !== article.publishedAt && (
                <span>
                  Оновлено:{' '}
                  <time dateTime={article.updatedAt} className="font-semibold text-[#141920]">
                    {formatUkDate(article.updatedAt)}
                  </time>
                </span>
              )}
            </div>
          </header>

          <div className="article-prose mt-8">
            <MdxContent />
          </div>
        </article>

        <section className="mt-10 rounded-2xl bg-[#11161d] p-6 text-white sm:p-8">
          <h2 className="text-xl font-semibold text-white">
            Хочете обговорити контроль коліс на ваших фурах?
          </h2>
          <p className="mt-2 max-w-2xl text-[15px] text-[#cbd5e1]">
            {SITE_CONFIG.canonicalDescription.uk} Відповідає {SITE_CONFIG.contact.personName.uk}.
          </p>
          <div className="mt-5">
            <ContactActions locale="uk" placement={`article_${article.slug}`} tone="dark" />
          </div>
        </section>

        <section aria-labelledby="more-articles-heading" className="mt-12">
          <h2 id="more-articles-heading" className="text-xl font-semibold text-[#141920]">
            Інші статті
          </h2>
          <div className="mt-4 grid gap-4 md:grid-cols-3">
            {otherArticles.map((item) => (
              <article key={item.slug} className="surface-card interactive-card flex flex-col rounded-xl p-4">
                <p className="text-xs font-semibold text-[#9a3412]">{item.category}</p>
                <h3 className="mt-1.5 flex-1 text-base font-semibold leading-snug text-[#141920]">
                  <Link href={`/statti/${item.slug}/`} className="hover:text-[#c2410c]">
                    {item.title}
                  </Link>
                </h3>
                <Link
                  href={`/statti/${item.slug}/`}
                  className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-[#c2410c]"
                >
                  <span>Читати</span>
                  <ArrowRightIcon className="h-3.5 w-3.5 shrink-0" />
                </Link>
              </article>
            ))}
          </div>
        </section>
      </div>
    </>
  );
}
