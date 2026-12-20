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
        <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
          Технічна база знань WheelGuard
        </p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-[#11161C] sm:text-4xl">
          Статті про безпеку коліс, гальм і ходової вантажівок
        </h1>
        <p className="mt-3 text-base leading-relaxed text-[#3F4B5B]">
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
              <div className="flex flex-wrap items-center gap-2 text-xs text-[#5A6779]">
                <span className="rounded-md bg-[#F1F4F8] px-2.5 py-1 font-semibold text-[#3F4B5B]">
                  {article.category}
                </span>
                <time dateTime={article.datePublished} className="tabular-nums">
                  {article.datePublished}
                </time>
                <span aria-hidden="true">·</span>
                <span className="tabular-nums">{article.readingTimeMinutes} хв читання</span>
              </div>
              <h2 className="mt-3 text-xl font-semibold leading-snug text-[#11161C]">
                <Link href={`/statti/${article.slug}/`} className="hover:text-[#B84309]">
                  {article.title}
                </Link>
              </h2>
              <p className="mt-2.5 text-sm leading-relaxed text-[#3F4B5B]">{article.lead}</p>
            </div>

            <div className="mt-5 border-t border-[#11161C]/8 pt-4">
              <Link
                href={`/statti/${article.slug}/`}
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#B84309] hover:text-[#EA580C]"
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
