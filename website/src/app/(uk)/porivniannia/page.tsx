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
  title: 'Порівняння WheelGuard із TPMS, пірометром і термоковпачками',
  description:
    'Об’єктивне порівняння системи контролю гальм і ступиць WheelGuard із ручним оглядом пірометром, шинною TPMS та термоіндикаторними накладками на гайки.',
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
        <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
          Вибір підходу для автопарку
        </p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-[#11161C] sm:text-4xl">
          Порівняння WheelGuard із ручним оглядом, шинною TPMS і термоковпачками
        </h1>
        <p className="mt-4 text-base leading-relaxed text-[#3F4B5B] sm:text-lg">
          Різні засоби контролю закривають різні ризики. Шинна TPMS стежить за тиском повітря в шині, пірометр дає точковий зріз на зупинці, а <strong className="font-semibold text-[#11161C]">WheelGuard</strong> безперервно контролює самі гальмівні та ступичні вузли на тягачі й напівпричепі в русі.
        </p>
      </header>

      <section aria-labelledby="table-heading" className="mt-10">
        <h2 id="table-heading" className="mb-4 text-xl font-semibold text-[#11161C]">
          Зведена таблиця характеристик
        </h2>
        <ComparisonTable locale="uk" />
      </section>

      <section aria-labelledby="when-what-heading" className="mt-12 grid gap-4 md:grid-cols-3">
        <article className="surface-card rounded-2xl p-6">
          <h2 id="when-what-heading" className="text-lg font-semibold text-[#11161C]">
            Коли достатньо TPMS?
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B]">
            Якщо головна задача — економія ресурсу шин, контроль тиску та раннє виявлення повільного проколу. Проте для гальмівних супортів і підшипників ступиць TPMS реагує із запізненням. Детальніше — у{' '}
            <Link href="/statti/tpms-chy-kontrol-temperatury-halm/" className="font-semibold text-[#B84309] underline">
              статті про різницю між TPMS і контролем гальм
            </Link>
            .
          </p>
        </article>

        <article className="surface-card rounded-2xl p-6">
          <h3 className="text-lg font-semibold text-[#11161C]">Коли потрібен WheelGuard?</h3>
          <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B]">
            Коли потрібно попереджати перегрів супорта, руйнування підшипника ступиці та ризик пожежі в дорозі на тягачах і змінних напівпричепах — без батарейок у колесах і без ручної переприв’язки причепа.
          </p>
        </article>

        <article className="surface-card rounded-2xl p-6">
          <h3 className="text-lg font-semibold text-[#11161C]">Чи можна поєднати?</h3>
          <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B]">
            Так. WheelGuard монтується на рамі й ступицях і не займає вентиль чи порожнину шини, тому вільно працює поруч із наявною шинною TPMS або штатною GPS-телематикою тягача.
          </p>
        </article>
      </section>

      <section className="mt-12 surface-card rounded-[20px] p-6 sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-xl font-semibold text-[#11161C]">
              Хочете перевірити сумісність із вашими тягачами та причепами?
            </h2>
            <p className="mt-1 text-sm text-[#3F4B5B]">
              Зв’яжіться з інженерами TechBIT напряму — без посередників і нав’язливих дзвінків.
            </p>
          </div>
          <Link
            href="/yak-pratsiuie/"
            className="pressable inline-flex min-h-11 shrink-0 items-center gap-2 rounded-xl bg-white ps-4 pe-3.5 text-sm font-semibold text-[#11161C] ring-1 ring-[#11161C]/12 hover:bg-[#F1F4F8]"
          >
            <span>Дивитись схему роботи</span>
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
