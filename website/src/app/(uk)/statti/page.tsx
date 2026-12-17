import Link from 'next/link';
import { buildMetadata, getBreadcrumbJsonLd } from '@/lib/seo';
import { formatUkDate, getAllArticles } from '@/lib/articles';
import { SITE_CONFIG } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'uk',
  path: '/statti/',
  title: 'Статті про перегрів коліс, ступиць і гальм фур',
  description:
    'Практичні матеріали для власників автопарків, механіків і водіїв: чому гріється ступиця на причепі, скільки коштує поломка, як порівнювати методи контролю та звідки починаються пожежі.',
});

const BREADCRUMBS = [
  { name: 'Головна', path: '/' },
  { name: 'Статті', path: '/statti/' },
];

export default function ArticlesIndexUkPage() {
  const articles = getAllArticles();

  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />

      <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="uk" />

        <header className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            База знань
          </p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            Статті про перегрів коліс, ступиць і гальм на фурах
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            Пишемо лише про те, у чому розуміємося: вимірювання температури й вібрації, ознаки перегріву на причепі, реальну вартість поломок і порівняння підходів. Інструкцій із ремонту не публікуємо.
          </p>
        </header>

        <section aria-label="Список статей" className="mt-10 space-y-5">
          {articles.map((article) => (
            <article
              key={article.slug}
              className="surface-card interactive-card rounded-2xl p-6 sm:p-7"
            >
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-semibold text-[#5d6878]">
                <span className="rounded-md bg-[#fff2eb] px-2.5 py-1 text-[#9a3412]">
                  {article.category}
                </span>
                <time dateTime={article.publishedAt}>
                  {formatUkDate(article.publishedAt)}
                </time>
                <span aria-hidden="true">·</span>
                <span>{article.readingTimeMinutes} хв читання</span>
                <span aria-hidden="true">·</span>
                <span>Автор: {article.author.name.uk}</span>
              </div>

              <h2 className="mt-3 text-xl font-semibold leading-snug text-[#141920] sm:text-2xl">
                <Link
                  href={`/statti/${article.slug}/`}
                  className="hover:text-[#c2410c]"
                >
                  {article.title}
                </Link>
              </h2>

              <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#475261]">
                {article.shortLead}
              </p>

              <div className="mt-4">
                <Link
                  href={`/statti/${article.slug}/`}
                  className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
                >
                  <span>Читати повністю</span>
                  <ArrowRightIcon className="h-4 w-4 shrink-0" />
                </Link>
              </div>
            </article>
          ))}
        </section>
      </div>
    </>
  );
}
