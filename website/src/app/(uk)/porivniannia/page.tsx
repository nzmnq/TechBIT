import Link from 'next/link';
import { buildMetadata, getBreadcrumbJsonLd } from '@/lib/seo';
import { SITE_CONFIG } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { ComparisonTable } from '@/components/ComparisonTable';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'uk',
  path: '/porivniannia/',
  title: 'Порівняння способів контролю перегріву коліс на фурі',
  description:
    'Чим постійний контроль температури й вібрації чотирьох коліс одним рамним модулем відрізняється від перевірки ступиці рукою, пірометра та датчиків тиску в шинах.',
});

const BREADCRUMBS = [
  { name: 'Головна', path: '/' },
  { name: 'Порівняння', path: '/porivniannia/' },
];

export default function ComparisonUkPage() {
  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />

      <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="uk" />

        <header className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            Порівняння підходів
          </p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            Чим постійний контроль коліс відрізняється від того, що перевізники роблять зараз
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            Більшість автопарків перевіряє нагрів коліс рукою на стоянці, пірометром або частково покладається на датчики тиску в шинах. Нижче — чесне порівняння чотирьох способів без прив’язки до конкретних брендів.
          </p>
        </header>

        <section aria-labelledby="comparison-table-heading" className="mt-10">
          <h2 id="comparison-table-heading" className="sr-only">
            Таблиця порівняння чотирьох способів перевірки коліс
          </h2>
          <ComparisonTable />
        </section>

        <section aria-labelledby="details-heading" className="mt-12 grid gap-5 md:grid-cols-2">
          <h2 id="details-heading" className="sr-only">
            Пояснення до кожного способу
          </h2>

          <article className="surface-card rounded-2xl p-6">
            <h3 className="text-lg font-semibold text-[#141920]">
              Рука на ступицю на стоянці
            </h3>
            <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
              Найпоширеніша звичка досвідчених водіїв. Не коштує нічого, але працює лише після зупинки: якщо супорт почав клинити через 20 кілометрів після виїзду, до наступної стоянки колесо може їхати перегрітим кілька годин.
            </p>
          </article>

          <article className="surface-card rounded-2xl p-6">
            <h3 className="text-lg font-semibold text-[#141920]">
              Інфрачервоний пірометр
            </h3>
            <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
              Дає точне число на зупинці й дозволяє порівняти температуру лівого та правого колеса без ризику обпектися. Обмеження те саме: пірометр не працює в русі й повністю залежить від дисципліни водія.
            </p>
          </article>

          <article className="surface-card rounded-2xl p-6">
            <h3 className="text-lg font-semibold text-[#141920]">
              Датчики тиску в шинах
            </h3>
            <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
              Частина систем контролю тиску в шинах також показує температуру повітря всередині шини. Вони добре стежать за проколами й спущеним колесом, але сам датчик стоїть у повітряній камері шини, а не біля ступиці чи супорта — тепло від гальм доходить туди через диск із затримкою, а вібрацію підшипника такі датчики не вимірюють.
            </p>
          </article>

          <article className="surface-card rounded-2xl border-[#fed7aa] bg-[#fffaf6] p-6">
            <h3 className="text-lg font-semibold text-[#9a3412]">
              Постійний контроль температури й вібрації
            </h3>
            <p className="mt-2 text-[15px] leading-relaxed text-[#2d3642]">
              {SITE_CONFIG.productName.uk} використовує по одному захищеному модулю на рамі тягача й причепа (по чотири колеса на кожен модуль), вимірює температуру й вібрацію біля коліс під час руху та порівнює парні колеса. Система не замінює контроль тиску в шинах, а закриває саме вузол гальм і ступиць.
            </p>
          </article>
        </section>

        <div className="mt-10 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-[#e2dfd7] bg-white p-5">
          <div>
            <p className="text-base font-semibold text-[#141920]">
              Хочете прочитати розгорнутий розбір усіх чотирьох методів?
            </p>
            <p className="mt-1 text-sm text-[#475261]">
              Окрема стаття з практичними сценаріями рейсу й обмеженнями кожного підходу.
            </p>
          </div>
          <Link
            href="/statti/iak-pereviriaiut-perehriv-kolis-chotyry-sposoby/"
            className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
          >
            <span>Читати статтю</span>
            <ArrowRightIcon className="h-4 w-4 shrink-0" />
          </Link>
        </div>

        <section className="mt-10 rounded-2xl bg-[#11161d] p-6 text-white sm:p-8">
          <h2 className="text-xl font-semibold text-white">
            Підкажемо, чи підходить система під ваш режим роботи
          </h2>
          <p className="mt-2 max-w-2xl text-[15px] text-[#cbd5e1]">
            Відповідає {SITE_CONFIG.contact.personName.uk}. Без нав’язування — чесно скажемо, що система вирішує, а чого не робить.
          </p>
          <div className="mt-5">
            <ContactActions locale="uk" placement="comparison_uk" tone="dark" />
          </div>
        </section>
      </div>
    </>
  );
}
