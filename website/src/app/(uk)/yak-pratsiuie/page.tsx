import Link from 'next/link';
import {
  buildBreadcrumbJsonLd,
  buildPageMetadata,
  buildProductJsonLd,
  buildVideoObjectJsonLd,
} from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { WheelGuardSchematic } from '@/components/WheelGuardSchematic';
import { RenderShowcase } from '@/components/RenderShowcase';
import { KitVisuals } from '@/components/KitVisuals';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/yak-pratsiuie/',
  title: 'Як працює система контролю коліс і гальм WheelGuard',
  description:
    'Технічний розбір архітектури WheelGuard: 1 рамний модуль на 4 колеса, парне порівняння лівого й правого колеса осі, авторозпізнавання причепів та 3.5-дюймовий блок у кабіні водія.',
});

export default function HowItWorksUkPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={[
          buildBreadcrumbJsonLd([
            { name: 'Головна', path: '/' },
            { name: 'Як працює WheelGuard', path: '/yak-pratsiuie/' },
          ]),
          buildProductJsonLd('uk'),
          buildVideoObjectJsonLd('truckZoom', 'uk', '/yak-pratsiuie/'),
        ]}
      />

      <Breadcrumbs items={[{ name: 'Головна', href: '/' }, { name: 'Як працює' }]} />

      <header className="max-w-3xl">
        <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
          Архітектура системи WheelGuard
        </p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-[#11161C] sm:text-4xl">
          Як працює контроль гальм, коліс і підшипників у WheelGuard
        </h1>
        <p className="mt-4 text-base leading-relaxed text-[#3F4B5B] sm:text-lg">
          <strong className="font-semibold text-[#11161C]">WheelGuard</strong> побудований навколо трьох інженерних рішень: один компактний рамний модуль на 4 колеса, парний аналіз асиметрії температури й вібрації по осі та автоматичне бездротове підключення будь-якого оснащеного напівпричепа до 3.5-дюймового дисплея в кабіні.
        </p>
      </header>

      <section aria-labelledby="interactive-schema-heading" className="mt-10">
        <h2 id="interactive-schema-heading" className="mb-4 text-2xl font-semibold tracking-tight text-[#11161C]">
          Інтерактивна схема автопоїзда та сценарії тривог
        </h2>
        <WheelGuardSchematic locale="uk" />
      </section>

      <section aria-labelledby="zoom-render-heading" className="mt-14 grid items-center gap-8 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <RenderShowcase
            variant="truckZoom"
            locale="uk"
            eyebrow="3D-деталізація • рамний модуль WheelGuard"
            caption="Один модуль на рамі об’єднує 4 колісні канали, живлення 24 В і виносну радіоантену зв’язку з кабіною."
          />
        </div>
        <div className="lg:col-span-5">
          <h2 id="zoom-render-heading" className="text-2xl font-semibold tracking-tight text-[#11161C]">
            Чому датчики підключені дротами до рами, а зв’язок із кабіною — бездротовий?
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-[#3F4B5B] sm:text-base">
            На самій ступиці важкі умови: вібрація, мороз, нагрів до високих температур, вода та реагенти. Розміщення батарейки всередині колісного датчика означає регулярну заміну елементів і втрату сигналу взимку.
          </p>
          <p className="mt-3 text-sm leading-relaxed text-[#3F4B5B] sm:text-base">
            У WheelGuard чотири датчики під’єднані до одного герметичного модуля на рамі, який живиться від бортової мережі 24 В. Водночас між причепом і кабіною немає жодного додаткового кабелю — зв’язок іде захищеним радіоканалом, тому перечеплення займає нуль секунд налаштування.
          </p>
        </div>
      </section>

      <section aria-labelledby="algorithm-heading" className="mt-14">
        <h2 id="algorithm-heading" className="text-2xl font-semibold tracking-tight text-[#11161C]">
          Чотири рівні діагностики в русі
        </h2>
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          {[
            {
              step: '01',
              title: 'Парне порівняння лівого і правого колеса осі',
              body: 'Обидва колеса однієї осі працюють за однакової погоди, швидкості та інтенсивності гальмування. На затяжному спуску обидві сторони гріються симетрично — система не відволікає водія. Коли підклинює один супорт, різниця ΔT стрімко зростає.',
            },
            {
              step: '02',
              title: 'Поєднання температури з вібраційним каналом',
              body: 'Руйнування підшипника ступиці часто починається зі зміни вібрації вузла ще до різкого стрибка температури. Спільний аналіз двох фізичних величин підвищує точність раннього попередження.',
            },
            {
              step: '03',
              title: 'Точна локалізація колеса на 3.5" екрані в кабіні',
              body: 'Під час тривоги спрацьовує звуковий зумер, а на дисплеї підсвічується конкретна позиція (наприклад, «Причіп • Пара 2 • Праве») разом із поточною температурою та різницею по осі. Керування — поворотний енкодер і одна кнопка.',
            },
            {
              step: '04',
              title: 'Сповіщення диспетчера через 1 SIM + GNSS',
              body: 'У кабінному блоці встановлена одна SIM-картка та приймач геолокації GNSS. При критичній події диспетчер отримує дані про конкретний автопоїзд, проблемне колесо і координати, щоб завчасно спланувати сервіс.',
            },
          ].map((card) => (
            <article key={card.step} className="surface-card rounded-2xl p-6">
              <span className="tabular-nums text-xs font-semibold text-[#B84309]">Етап {card.step}</span>
              <h3 className="mt-1.5 text-lg font-semibold text-[#11161C]">{card.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B]">{card.body}</p>
            </article>
          ))}
        </div>
      </section>

      <section aria-labelledby="components-heading" className="mt-14">
        <h2 id="components-heading" className="mb-5 text-2xl font-semibold tracking-tight text-[#11161C]">
          Вузли комплекту на автопоїзд
        </h2>
        <KitVisuals locale="uk" />
      </section>

      <section className="mt-14 surface-card rounded-[20px] p-6 sm:p-8">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-2xl">
            <h2 className="text-xl font-semibold text-[#11161C]">
              Маєте нестандартну схему осей або кілька причепів на один тягач?
            </h2>
            <p className="mt-2 text-sm text-[#3F4B5B]">
              Обговоримо вашу конфігурацію, кількість робочих і підйомних осей та надамо специфікацію. Також перегляньте{' '}
              <Link href="/porivniannia/" className="font-semibold text-[#B84309] underline">
                порівняння з TPMS та іншими підходами
              </Link>{' '}
              або{' '}
              <Link href="/pytannia/" className="font-semibold text-[#B84309] underline">
                відповіді на часті питання
              </Link>
              .
            </p>
          </div>
          <Link
            href="/kontakty/"
            className="pressable inline-flex min-h-12 shrink-0 items-center gap-2 rounded-xl bg-[#EA580C] ps-5 pe-4 text-sm font-semibold text-white hover:bg-[#C2410C]"
          >
            <span>Зв’язатися з інженером</span>
            <ArrowRightIcon size={16} />
          </Link>
        </div>
        <div className="mt-5 border-t border-[#11161C]/8 pt-5">
          <ContactActions locale="uk" compact />
        </div>
      </section>
    </div>
  );
}
