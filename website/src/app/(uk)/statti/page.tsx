import Link from 'next/link';
import { getAllArticles } from '@/lib/articles';
import { buildBreadcrumbJsonLd, buildPageMetadata } from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/statti/',
  title: 'Статті про контроль коліс, гальм і підшипників вантажівок',
  description:
    'Технічні й економічні розбори для перевізників від інженерів TechBIT: вартість заклиненого колеса, причини пожеж напівпричепів, діагностика ступиць, змінні причепи та порівняння з TPMS.',
});

export default function ArticlesIndexPage() {
  const articles = getAllArticles();

  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={buildBreadcrumbJsonLd([
          { name: 'Головна', path: '/' },
          { name: 'Статті', path: '/statti/' },
        ])}
      />

      <Breadcrumbs items={[{ name: 'Головна', href: '/' }, { name: 'Статті' }]} />

      <header className="max-w-3xl">
        <h1 className="ds-display text-[2rem] text-ink sm:text-[2.75rem]">
          Статті про безпеку коліс, гальм і ходової вантажівок
        </h1>
        <p className="mt-3 text-base leading-relaxed text-ink-secondary">
          Практичні матеріали з перевіреними цифрами для власників автопарків, головних механіків і логістів.
        </p>
      </header>

      <div className="mt-10 grid gap-5 md:grid-cols-2">
        {articles.map((article) => (
          <article
            key={article.slug}
            className="surface-card surface-card-interactive flex flex-col justify-between rounded-2xl p-6"
          >
            <div>
              <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                <span className="rounded-md bg-surface-subtle px-2.5 py-1 font-semibold text-ink-secondary">
                  {article.category}
                </span>
                <time dateTime={article.datePublished} className="tabular-nums">
                  {article.datePublished}
                </time>
                <span aria-hidden="true">·</span>
                <span className="tabular-nums">{article.readingTimeMinutes} хв читання</span>
              </div>
              <h2 className="mt-3 text-xl font-semibold leading-snug text-ink">
                <Link href={`/statti/${article.slug}/`} className="hover:text-accent-text">
                  {article.title}
                </Link>
              </h2>
              <p className="mt-2.5 text-sm leading-relaxed text-ink-secondary">{article.lead || article.description}</p>
            </div>

            <div className="mt-5 border-t border-ink/8 pt-2">
              <Link
                href={`/statti/${article.slug}/`}
                className="inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-accent-text hover:text-accent-hover"
              >
                <span>Читати повністю</span>
                <ArrowRightIcon size={15} />
              </Link>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
