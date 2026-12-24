import Link from 'next/link';
import { buildBreadcrumbJsonLd, buildPageMetadata } from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { ComparisonTable } from '@/components/ComparisonTable';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/porivniannia/',
  title: 'Контроль гальм, TPMS і пірометр: порівняння',
  description:
    'Порівняння контролю гальм і ступиць WheelGuard з ручним оглядом пірометром, шинною TPMS та термоковпачками для комерційних автопарків.',
});

export default function ComparisonPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={buildBreadcrumbJsonLd([
          { name: 'Головна', path: '/' },
          { name: 'Порівняння підходів', path: '/porivniannia/' },
        ])}
      />

      <Breadcrumbs items={[{ name: 'Головна', href: '/' }, { name: 'Порівняння' }]} />

      <header className="max-w-3xl">
        <h1 className="ds-display text-[2rem] text-ink sm:text-[2.75rem]">
          Порівняння WheelGuard із ручним оглядом, шинною TPMS і термоковпачками
        </h1>
        <p className="mt-4 text-base leading-relaxed text-ink-secondary sm:text-lg">
          Різні засоби контролю закривають різні бізнес-ризики. Шинна TPMS стежить за тиском повітря в шині, пірометр працює лише на зупинках, а <strong className="font-semibold text-ink">WheelGuard</strong> безперервно контролює гальмівні та ступичні вузли тягача й напівпричепа прямо в русі.
        </p>
      </header>

      <section aria-labelledby="table-heading" className="mt-10">
        <h2 id="table-heading" className="mb-4 text-xl font-semibold text-ink">
          Зведена таблиця для власника автопарку
        </h2>
        <ComparisonTable locale="uk" />
      </section>

      <section aria-labelledby="when-what-heading" className="mt-12 grid gap-4 md:grid-cols-3">
        <article className="surface-card rounded-2xl p-6">
          <h2 id="when-what-heading" className="text-lg font-semibold text-ink">
            Коли достатньо TPMS?
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-ink-secondary">
            Якщо головна задача — ресурс шин, контроль тиску та раннє виявлення проколу. Проте на підклинений супорт або зношений підшипник ступиці шинна TPMS реагує із запізненням. Детальніше — у{' '}
            <Link href="/statti/tpms-chy-kontrol-temperatury-halm/" className="font-semibold text-accent-text underline">
              статті про різницю між TPMS і контролем гальм
            </Link>
            .
          </p>
        </article>

        <article className="surface-card rounded-2xl p-6">
          <h3 className="text-lg font-semibold text-ink">Коли потрібен WheelGuard?</h3>
          <p className="mt-2 text-sm leading-relaxed text-ink-secondary">
            Коли потрібно вчасно помічати перегрів супорта, руйнування підшипника ступиці та ризик пожежі в дорозі на тягачах і змінних напівпричепах — без батарейок у колесах і без ручної переприв’язки причепа. Як розвиваються ці поломки, читайте у статтях про{' '}
            <Link href="/statti/iak-vchasno-pomityty-perehriv-stupytci/" className="font-semibold text-accent-text underline">
              перегрів ступиці
            </Link>{' '}
            та{' '}
            <Link href="/statti/pidklynyv-suport-na-furi-symptomy-i-dii-vodiia/" className="font-semibold text-accent-text underline">
              підклинений супорт
            </Link>
            .
          </p>
        </article>

        <article className="surface-card rounded-2xl p-6">
          <h3 className="text-lg font-semibold text-ink">Чи можна поєднати?</h3>
          <p className="mt-2 text-sm leading-relaxed text-ink-secondary">
            Так. WheelGuard не займає вентиль і не встановлюється всередину шини, тому вільно працює поруч із наявною шинною TPMS або штатною GPS-телематикою вашого парку.
          </p>
        </article>
      </section>

      <section className="mt-12 surface-card rounded-none p-6 sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-xl font-semibold text-ink">
              Хочете перевірити сумісність із вашими тягачами та причепами?
            </h2>
            <p className="mt-1 text-sm text-ink-secondary">
              Зв’яжіться з командою TechBIT напряму — без посередників і нав’язливих дзвінків.
            </p>
          </div>
          <Link
            href="/yak-pratsiuie/"
            className="pressable inline-flex min-h-11 shrink-0 items-center gap-2 rounded-xl bg-white ps-4 pe-3.5 text-sm font-semibold text-ink ring-1 ring-ink/12 hover:bg-surface-subtle"
          >
            <span>Як працює система</span>
            <ArrowRightIcon size={15} />
          </Link>
        </div>
        <div className="mt-5">
          <ContactActions locale="uk" />
        </div>
      </section>
    </div>
  );
}
