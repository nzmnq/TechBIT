import Link from 'next/link';
import { BRAND, CONTACTS, VERIFIED_STATS } from '@/lib/site-config';
import {
  buildFaqJsonLd,
  buildPageMetadata,
  buildProductJsonLd,
  buildVideoObjectJsonLd,
} from '@/lib/seo';
import { getAllArticles } from '@/lib/articles';
import { FAQ_HOME_PREVIEW } from '@/lib/faq-data';
import { JsonLd } from '@/components/JsonLd';
import { RenderShowcase } from '@/components/RenderShowcase';
import { WheelGuardSchematic } from '@/components/WheelGuardSchematic';
import { KitVisuals } from '@/components/KitVisuals';
import { FaqList } from '@/components/FaqList';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon, CheckIcon, ShieldCheckIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/',
  useRawTitle: true,
  title: 'WheelGuard (TechBIT) — система контролю температури гальм, коліс і підшипників вантажівок',
  description:
    'WheelGuard від TechBIT (Львів) — система безперервного контролю температури та вібрації гальм, ступиць і коліс тягача й напівпричепа. 1 рамний модуль на 4 колеса, 3.5" дисплей у кабіні, авторозпізнавання причепів.',
});

export default function HomePage() {
  const latestArticles = getAllArticles().slice(0, 3);

  return (
    <>
      <JsonLd
        data={[
          buildProductJsonLd('uk'),
          buildVideoObjectJsonLd('truck360', 'uk', '/'),
          buildVideoObjectJsonLd('truckZoom', 'uk', '/'),
          buildFaqJsonLd(FAQ_HOME_PREVIEW),
        ]}
      />

      {/* ================= HERO SECTION ================= */}
      <section className="mx-auto max-w-6xl px-4 pb-12 pt-8 sm:px-6 sm:pt-12 lg:px-8 lg:pb-16">
        <div className="grid items-center gap-8 lg:grid-cols-12 lg:gap-10">
          <div className="lg:col-span-6">
            <div className="inline-flex items-center gap-2 rounded-full bg-white px-3.5 py-1.5 text-xs font-semibold text-[#3F4B5B] shadow-[0_0_0_1px_rgb(17_22_28/0.09)]">
              <span className="h-2 w-2 rounded-full bg-[#EA580C]" aria-hidden="true" />
              <span>{BRAND.productName} • розробка {BRAND.companyName} ({BRAND.cityUk})</span>
            </div>

            <h1 className="mt-5 text-3xl font-semibold tracking-tight text-[#11161C] sm:text-4xl lg:text-[2.75rem] lg:leading-[1.12]">
              Вчасне попередження про перегрів колеса, гальм і підшипника в русі
            </h1>

            {/* GEO-optimized 50-word self-contained definition block */}
            <p className="mt-4 text-base leading-relaxed text-[#3F4B5B] sm:text-[17px]">
              <strong className="font-semibold text-[#11161C]">WheelGuard</strong> — це система безперервного контролю температури та вібрації колісних вузлів тягача й напівпричепа. Один герметичний модуль на рамі обслуговує одразу 4 колеса (2 осі), бездротово з’єднується з 3.5-дюймовим екраном у кабіні та попереджає водія й диспетчера ще на початку перегріву.
            </p>

            <ul className="mt-5 grid gap-2 text-sm text-[#11161C] sm:grid-cols-2">
              {[
                '1 модуль на 4 колеса (без батарейок)',
                'Парне порівняння лівого й правого колеса',
                'Автоматичне підхоплення змінного причепа',
                '3.5" дисплей у кабіні + 1 SIM диспетчеру',
              ].map((point) => (
                <li key={point} className="flex items-start gap-2">
                  <CheckIcon size={16} className="mt-0.5 shrink-0 text-[#B84309]" />
                  <span>{point}</span>
                </li>
              ))}
            </ul>

            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link
                href="/kontakty/"
                className="pressable inline-flex min-h-12 items-center gap-2 rounded-xl bg-[#EA580C] ps-5 pe-4 text-sm font-semibold text-white hover:bg-[#C2410C]"
              >
                <span>Обговорити комплектацію</span>
                <ArrowRightIcon size={16} />
              </Link>
              <Link
                href="/yak-pratsiuie/"
                className="pressable inline-flex min-h-12 items-center gap-2 rounded-xl bg-white px-5 text-sm font-semibold text-[#11161C] ring-1 ring-[#11161C]/12 hover:bg-[#F1F4F8]"
              >
                <span>Як працює система</span>
              </Link>
            </div>

            <p className="mt-3 text-xs text-[#5A6779]">
              Ціна за запитом — розрахунок під вашу кількість тягачів та напівпричепів. Прямий зв’язок:{' '}
              <a href={CONTACTS.phoneHref} className="tabular-nums font-semibold text-[#11161C] hover:text-[#B84309]">
                {CONTACTS.phoneDisplay}
              </a>
            </p>
          </div>

          <div className="lg:col-span-6">
            <RenderShowcase
              variant="truck360"
              locale="uk"
              priority
              eyebrow="WheelGuard • 360° огляд автопоїзда"
              caption="Оглядова схема розміщення на автопоїзді: 4 датчики на тягачі, 4 датчики на двох робочих осях напівпричепа, 2 рамні модулі та індикатор у кабіні."
            />
          </div>
        </div>
      </section>

      {/* ================= VERIFIED RISK & COST BENCHMARKS ================= */}
      <section aria-labelledby="risk-heading" className="mx-auto max-w-6xl px-4 py-8 sm:px-6 lg:px-8">
        <div className="surface-card rounded-[20px] p-6 sm:p-8">
          <div className="max-w-3xl">
            <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
              Чому контроль коліс окупається з першого інциденту
            </p>
            <h2 id="risk-heading" className="mt-2 text-2xl font-semibold tracking-tight text-[#11161C]">
              Скільки коштує непомічений перегрів супорта або підшипника?
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B] sm:text-base">
              Водій у кабіні не відчуває легкого підклинювання одного колеса на 40-тонному автопоїзді, поки не з’явиться дим або руйнування ступиці. Ось перевірені орієнтири втрат:
            </p>
          </div>

          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-2xl bg-[#F7F8FA] p-5 ring-1 ring-[#11161C]/8">
              <p className="tabular-nums text-2xl font-semibold tracking-tight text-[#B84309]">
                {VERIFIED_STATS.ttClubFireShare.value}
              </p>
              <p className="mt-1.5 text-sm font-semibold text-[#11161C]">
                пожеж вантажівок починаються біля коліс і гальм
              </p>
              <p className="mt-2 text-xs leading-relaxed text-[#5A6779]">
                Джерело: {VERIFIED_STATS.ttClubFireShare.sourceUk}.
              </p>
            </div>

            <div className="rounded-2xl bg-[#F7F8FA] p-5 ring-1 ring-[#11161C]/8">
              <p className="tabular-nums text-2xl font-semibold tracking-tight text-[#11161C]">
                {VERIFIED_STATS.ukraineBreakdownCost.value}
              </p>
              <p className="mt-1.5 text-sm font-semibold text-[#11161C]">
                прямий ремонт одного колеса без пожежі
              </p>
              <p className="mt-2 text-xs leading-relaxed text-[#5A6779]">
                Джерело: {VERIFIED_STATS.ukraineBreakdownCost.sourceUk}.
              </p>
            </div>

            <div className="rounded-2xl bg-[#F7F8FA] p-5 ring-1 ring-[#11161C]/8">
              <p className="tabular-nums text-2xl font-semibold tracking-tight text-[#11161C]">
                {VERIFIED_STATS.downtimeDaily.value}
              </p>
              <p className="mt-1.5 text-sm font-semibold text-[#11161C]">
                вартість доби незапланованого простою
              </p>
              <p className="mt-2 text-xs leading-relaxed text-[#5A6779]">
                Джерело: {VERIFIED_STATS.downtimeDaily.sourceUk}.
              </p>
            </div>

            <div className="rounded-2xl bg-[#F7F8FA] p-5 ring-1 ring-[#11161C]/8">
              <p className="tabular-nums text-2xl font-semibold tracking-tight text-[#11161C]">
                {VERIFIED_STATS.atriMarginalCost.value}
              </p>
              <p className="mt-1.5 text-sm font-semibold text-[#11161C]">
                середня маржинальна собівартість руху
              </p>
              <p className="mt-2 text-xs leading-relaxed text-[#5A6779]">
                Джерело: {VERIFIED_STATS.atriMarginalCost.sourceUk}.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* ================= INTERACTIVE ARCHITECTURAL SCHEMATIC ================= */}
      <section aria-labelledby="schematic-heading" className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="mb-6 flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
          <div className="max-w-3xl">
            <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
              Принцип роботи WheelGuard
            </p>
            <h2 id="schematic-heading" className="mt-1.5 text-2xl font-semibold tracking-tight text-[#11161C] sm:text-3xl">
              Як WheelGuard відрізняє реальний перегрів від звичайного спуску?
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B] sm:text-base">
              Замість одного фіксованого порогу система безперервно порівнює ліве і праве колесо кожної осі за температурою й вібрацією. Перемкніть сценарії нижче, щоб побачити поведінку автопоїзда і 3.5-дюймового дисплея в кабіні.
            </p>
          </div>
          <Link
            href="/yak-pratsiuie/"
            className="pressable inline-flex min-h-11 shrink-0 items-center gap-2 rounded-xl bg-white ps-4 pe-3.5 text-sm font-semibold text-[#11161C] ring-1 ring-[#11161C]/12 hover:bg-[#F1F4F8]"
          >
            <span>Повний інженерний розбір</span>
            <ArrowRightIcon size={15} />
          </Link>
        </div>

        <WheelGuardSchematic locale="uk" />
      </section>

      {/* ================= INSIDE THE FRAME MODULE (3D ZOOM RENDER) ================= */}
      <section aria-labelledby="module-closeup-heading" className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="grid items-center gap-8 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <RenderShowcase
              variant="truckZoom"
              locale="uk"
              eyebrow="Всередині вузла • 3D-деталізація монтажу"
              caption="Один рамний модуль на 4 колеса монтується на рамі, підключається до живлення 24 В і приймає чотири захищені сенсорні лінії від ступиць."
            />
          </div>

          <div className="lg:col-span-5">
            <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
              Мінімум вузлів — максимум надійності
            </p>
            <h2 id="module-closeup-heading" className="mt-2 text-2xl font-semibold tracking-tight text-[#11161C] sm:text-3xl">
              Один рамний модуль закриває одразу 4 колеса (2 осі)
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-[#3F4B5B] sm:text-base">
              Ми відмовилися від окремих батарейкових модулів на кожному колесі. Вся електроніка збору й обробки сигналу винесена в один герметичний корпус на рамі, захищений від ударів каміння та зручний для огляду на СТО.
            </p>

            <ol className="mt-5 space-y-3 text-sm text-[#3F4B5B]">
              <li className="surface-card rounded-xl p-3.5">
                <strong className="block font-semibold text-[#11161C]">1. Жодних батарейок на ступицях</strong>
                Живлення береться від штатної бортової мережі 24 В на тягачі та напівпричепі.
              </li>
              <li className="surface-card rounded-xl p-3.5">
                <strong className="block font-semibold text-[#11161C]">2. Без зайвого роз’єму в кабіну</strong>
                Модуль причепа передає телеметрію на кабінний блок 3.5" бездротовим каналом і автоматично розпізнається після перечеплення.
              </li>
              <li className="surface-card rounded-xl p-3.5">
                <strong className="block font-semibold text-[#11161C]">3. Контроль цілісності лінії</strong>
                Обрив кабелю до колеса або втрата зв’язку з причепом виводиться окремим попередженням, а не маскується під «норму».
              </li>
            </ol>
          </div>
        </div>
      </section>

      {/* ================= KIT COMPONENTS ================= */}
      <section aria-labelledby="kit-heading" className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="mb-6 max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
            Склад комплекту WheelGuard
          </p>
          <h2 id="kit-heading" className="mt-1.5 text-2xl font-semibold tracking-tight text-[#11161C] sm:text-3xl">
            Що входить у систему на тягач і напівпричіп?
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B] sm:text-base">
            Комплектація масштабується під реальне співвідношення тягачів і напівпричепів в автопарку: ви можете оснастити більше причепів, ніж тягачів, без купівлі зайвих екранів чи SIM-карток.
          </p>
        </div>

        <KitVisuals locale="uk" />
      </section>

      {/* ================= COMPARISON TEASER + FAQ PREVIEW ================= */}
      <section aria-labelledby="faq-preview-heading" className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="grid gap-8 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <div className="surface-card flex h-full flex-col justify-between rounded-[20px] p-6 sm:p-7">
              <div>
                <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[#11161C] text-white">
                  <ShieldCheckIcon size={20} weight="semibold" />
                </span>
                <h2 className="mt-4 text-2xl font-semibold tracking-tight text-[#11161C]">
                  Чим WheelGuard відрізняється від TPMS та пірометра?
                </h2>
                <p className="mt-3 text-sm leading-relaxed text-[#3F4B5B]">
                  Шинна TPMS вимірює повітря всередині шини, куди тепло від заклиненого супорта доходить із великим запізненням. Ручний пірометр працює лише на стоянках. WheelGuard контролює самі колісні вузли безперервно під час руху.
                </p>
              </div>
              <div className="mt-6">
                <Link
                  href="/porivniannia/"
                  className="pressable inline-flex min-h-12 items-center gap-2 rounded-xl bg-[#11161C] ps-5 pe-4 text-sm font-semibold text-white hover:bg-[#1E293B]"
                >
                  <span>Дивитися повне порівняння</span>
                  <ArrowRightIcon size={16} />
                </Link>
              </div>
            </div>
          </div>

          <div className="lg:col-span-7">
            <div className="mb-4 flex items-end justify-between gap-4">
              <h2 id="faq-preview-heading" className="text-2xl font-semibold tracking-tight text-[#11161C]">
                Часті питання перевізників
              </h2>
              <Link
                href="/pytannia/"
                className="text-sm font-semibold text-[#B84309] hover:text-[#EA580C]"
              >
                Усі 10 питань →
              </Link>
            </div>
            <FaqList items={FAQ_HOME_PREVIEW} />
          </div>
        </div>
      </section>

      {/* ================= ARTICLES PREVIEW ================= */}
      <section aria-labelledby="articles-heading" className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="mb-6 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
              Технічна база знань
            </p>
            <h2 id="articles-heading" className="mt-1 text-2xl font-semibold tracking-tight text-[#11161C]">
              Практичні матеріали про гальма, ступиці та простої
            </h2>
          </div>
          <Link href="/statti/" className="text-sm font-semibold text-[#B84309] hover:text-[#EA580C]">
            Усі статті →
          </Link>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          {latestArticles.map((article) => (
            <article
              key={article.slug}
              className="surface-card surface-card-interactive flex flex-col justify-between rounded-2xl p-6"
            >
              <div>
                <div className="flex items-center justify-between gap-2 text-xs text-[#5A6779]">
                  <span className="rounded-md bg-[#F1F4F8] px-2 py-0.5 font-semibold text-[#3F4B5B]">
                    {article.category}
                  </span>
                  <span className="tabular-nums">{article.readingTimeMinutes} хв</span>
                </div>
                <h3 className="mt-3 text-base font-semibold leading-snug text-[#11161C]">
                  <Link href={`/statti/${article.slug}/`} className="hover:text-[#B84309]">
                    {article.title}
                  </Link>
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B]">{article.lead}</p>
              </div>
              <div className="mt-4 pt-2">
                <Link
                  href={`/statti/${article.slug}/`}
                  className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#B84309] hover:text-[#EA580C]"
                >
                  <span>Читати матеріал</span>
                  <ArrowRightIcon size={14} />
                </Link>
              </div>
            </article>
          ))}
        </div>
      </section>

      {/* ================= DIRECT CONTACT CTA ================= */}
      <section aria-labelledby="cta-heading" className="mx-auto max-w-6xl px-4 pt-8 sm:px-6 lg:px-8">
        <div className="surface-obsidian rounded-[24px] p-7 text-white sm:p-10">
          <div className="max-w-3xl">
            <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#FB923C]">
              Прямий контакт з інженерами TechBIT • Львів
            </p>
            <h2 id="cta-heading" className="mt-2 text-2xl font-semibold tracking-tight text-white sm:text-3xl">
              Підберемо конфігурацію WheelGuard під ваш автопарк
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-slate-300 sm:text-base">
              Без форм очікування і менеджерів кол-центру: зв’яжіться напряму з {CONTACTS.contactPersonUk}. Підкажіть кількість тягачів, причепів і схему осей — підготуємо специфікацію та прорахунок вартості за запитом.
            </p>
          </div>
          <div className="mt-6">
            <ContactActions locale="uk" dark />
          </div>
        </div>
      </section>
    </>
  );
}
