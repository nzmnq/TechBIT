import Link from 'next/link';
import { buildMetadata, getBreadcrumbJsonLd, getProductJsonLd } from '@/lib/seo';
import { SITE_CONFIG } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { TruckSchematicSvg } from '@/components/TruckSchematicSvg';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'uk',
  path: '/yak-pratsiuie/',
  title: `Як працює ${SITE_CONFIG.productName.uk} — принцип контролю гальм і коліс`,
  description:
    'Принцип роботи системи контролю температури й вібрації коліс на п’ятиосьовій фурі: порівняння лівого й правого колеса, бездротовий зв’язок із причепом та екран у кабіні.',
});

const BREADCRUMBS = [
  { name: 'Головна', path: '/' },
  { name: 'Як працює', path: '/yak-pratsiuie/' },
];

export default function HowItWorksUkPage() {
  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />
      <JsonLd data={getProductJsonLd('uk')} />

      <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="uk" />

        <header className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            Принцип роботи · 5 осей
          </p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            Як працює система контролю гальм і коліс на тягачі та причепі
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            {SITE_CONFIG.canonicalDescription.uk} Нижче — простий розбір того, що саме вимірюється на кожній осі, чому порівнюється ліве колесо з правим і як дані потрапляють до водія.
          </p>
        </header>

        <div className="mt-8">
          <TruckSchematicSvg
            locale="uk"
            caption="Схема п’ятиосьової зчіпки: по одному датчику на кожній осі, бездротовий канал із причепа та екран у кабіні водія."
          />
        </div>

        <div className="mt-12 space-y-8">
          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-2xl font-semibold text-[#141920]">
              Що саме вимірює система на кожній осі?
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#2d3642]">
              <strong className="font-semibold text-[#141920]">
                Датчик на кожній із п’яти осей безперервно вимірює два показники для обох коліс: температуру в зоні ступиці й гальм та характер вібрації.
              </strong>{' '}
              Поєднання двох параметрів дає повнішу картину, ніж один термометр.
            </p>
            <p className="mt-3 text-[15.5px] leading-relaxed text-[#475261]">
              Заклинений супорт або колодка, що не відійшла, насамперед піднімає температуру колеса. Зношений або пошкоджений підшипник ступиці часто спершу змінює вібрацію, а потім також починає грітися. Система фіксує обидва типи змін під час руху.
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-2xl font-semibold text-[#141920]">
              Чому порівнюється ліве колесо з правим?
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#2d3642]">
              <strong className="font-semibold text-[#141920]">
                Порівняння лівого й правого колеса на одній осі дозволяє відрізнити реальну несправність від нормального нагріву на довгому спуску чи в літню спеку.
              </strong>{' '}
              Обидві сторони однієї осі їдуть по тій самій дорозі, з тим самим навантаженням і в ту саму погоду.
            </p>
            <p className="mt-3 text-[15.5px] leading-relaxed text-[#475261]">
              Коли водій довго пригальмовує на спуску, рівномірно нагріваються обидва колеса осі. Через такий підхід довге гальмування на спуску не має викликати хибну тривогу. Натомість коли клинить один супорт або руйнується одна ступиця, температура й вібрація помітно ростуть саме з одного боку осі.
            </p>
            <p className="mt-3 text-sm">
              <Link
                href="/statti/chomu-riznytsia-mizh-livym-i-pravym-kolesom-vazhyt-bilshe/"
                className="inline-flex items-center gap-1.5 font-semibold text-[#c2410c] hover:text-[#9a3412]"
              >
                <span>Детальніше в статті про різницю між лівим і правим колесом</span>
                <ArrowRightIcon className="h-4 w-4 shrink-0" />
              </Link>
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-2xl font-semibold text-[#141920]">
              Як причіп зв’язується з тягачем без дротів?
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#2d3642]">
              <strong className="font-semibold text-[#141920]">
                Датчики на трьох осях напівпричепа передають показники в кабіну бездротовим зв’язком — без додаткових кабелів і роз’ємів на зчіпці.
              </strong>{' '}
              Це прибирає найслабше місце на фурах — обриви й окислення перекидних дротів.
            </p>
            <p className="mt-3 text-[15.5px] leading-relaxed text-[#475261]">
              Якщо в парку тягачі регулярно змінюють напівпричепи, водієві не потрібно нічого перепідключати вручну. Коли тягач із кабінним блоком підчіплює оснащений причіп, дані з трьох осей причепа починають надходити автоматично.
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-2xl font-semibold text-[#141920]">
              Що бачить водій і що записується?
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#2d3642]">
              <strong className="font-semibold text-[#141920]">
                У кабіні встановлено екран, який не відволікає водія цифрами в нормальній дорозі й подає чітке попередження лише тоді, коли на конкретному колесі росте температура чи вібрація.
              </strong>{' '}
              На екрані видно номер осі та сторону — ліворуч чи праворуч.
            </p>
            <p className="mt-3 text-[15.5px] leading-relaxed text-[#475261]">
              Окрім миттєвого сповіщення водія, система веде журнал зафіксованих подій: час спрацювання, вісь і характер відхилення. Після повернення на базу механік бачить, на яке саме колесо звернути увагу під час огляду.
            </p>
          </section>
        </div>

        <section className="mt-12 rounded-2xl bg-[#11161d] p-6 text-white sm:p-8">
          <h2 className="text-xl font-semibold text-white sm:text-2xl">
            Маєте запитання щодо ваших осей або причепів?
          </h2>
          <p className="mt-2 max-w-2xl text-[15px] text-[#cbd5e1]">
            Зателефонуйте або напишіть у месенджер — відповідає {SITE_CONFIG.contact.personName.uk}. Розкажемо про монтаж і порахуємо вартість під вашу конфігурацію.
          </p>
          <div className="mt-5">
            <ContactActions locale="uk" placement="how_it_works_uk" tone="dark" />
          </div>
        </section>
      </div>
    </>
  );
}
