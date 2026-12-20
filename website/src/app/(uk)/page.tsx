import Link from 'next/link';
import { BRAND, CONTACTS, TEAM_MEMBERS, VERIFIED_STATS } from '@/lib/site-config';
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
import { CallButton } from '@/components/CallButton';
import { StatLedger } from '@/components/StatLedger';
import { DOC_ID } from '@/components/SiteFooter';
import { ArrowRightIcon, TelegramIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/',
  useRawTitle: true,
  title: 'WheelGuard (TechBIT) — система контролю температури гальм, коліс і підшипників вантажівок',
  description:
    'WheelGuard від TechBIT (Львів) — система безперервного контролю температури та вібрації гальм, ступиць і коліс тягача й напівпричепа. 1 рамний модуль на 4 колеса, 3.5" дисплей у кабіні, авторозпізнавання причепів.',
});

const WRAP = 'mx-auto max-w-6xl px-4 sm:px-6 lg:px-8';

const PREPARE_LIST = [
  'Скільки тягачів і скільки напівпричепів плануєте оснастити.',
  'Які типи осей переважають (наприклад, 2-вісний тягач + 3-вісний напівпричіп).',
  'Чи перечіплюєте причепи між тягачами.',
] as const;

function Tbd({ children = 'Lorem ipsum dolor sit amet' }: { children?: React.ReactNode }) {
  return (
    <span className="ds-tbd">
      {children} <span className="ds-dagger">‡</span>
    </span>
  );
}

export default function HomePage() {
  const latestArticles = getAllArticles().slice(0, 3);
  const contact = TEAM_MEMBERS.find((m) => m.nameUk === CONTACTS.contactPersonUk) ?? TEAM_MEMBERS[0];
  const contactRole = contact.roleUk.split(',')[0].toLowerCase();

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

      {/* ================= DOCUMENT ROW ================= */}
      <div className="border-b-2 border-ink">
        <div className={`${WRAP} flex flex-wrap items-end justify-between gap-x-8 gap-y-4 pb-4 pt-7`}>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-ink-secondary">
            <span className="ds-stamp">Попередній опис</span>
            <span className="font-mono text-ink">{DOC_ID}</span>
            <span>Грудень 2026</span>
            <span>Ревізія A</span>
          </div>
          <div className="sm:text-right">
            <p className="ds-display text-4xl text-ink sm:text-5xl">{BRAND.productName}</p>
            <p className="mt-1 text-sm text-ink-secondary">Контроль колісних вузлів автопоїзда</p>
          </div>
        </div>
      </div>

      {/* ================= HERO + FEATURES ================= */}
      <section className={`${WRAP} pb-14 pt-10 lg:pt-14`}>
        <div className="grid gap-10 lg:grid-cols-12 lg:gap-12">
          <div className="lg:col-span-7">
            <h1 className="ds-display text-[2.375rem] text-ink sm:text-5xl lg:text-[2.9rem]">
              Вчасне попередження про перегрів колеса, гальм і підшипника <span className="text-accent-text">в русі.</span>
            </h1>

            <p className="mt-5 max-w-[54ch] text-[17px] leading-relaxed text-ink-secondary">
              <strong className="font-bold text-ink">WheelGuard</strong> безперервно стежить за температурою й вібрацією кожного колеса тягача й напівпричепа і попереджає водія та диспетчера ще на початку перегріву.
            </p>

            <div className="mt-7 grid gap-3 sm:flex sm:flex-wrap">
              <CallButton locale="uk" label="Подзвонити інженеру" className="pressable btn btn-primary w-full sm:w-auto" />
              <a
                href={CONTACTS.telegramHref}
                target="_blank"
                rel="noopener noreferrer"
                className="pressable btn btn-secondary w-full sm:w-auto"
              >
                <TelegramIcon size={16} />
                <span>Написати в Telegram</span>
              </a>
            </div>
            <p className="mt-3 max-w-[54ch] text-sm text-ink-muted">
              Ціна за запитом. Підкажіть кількість тягачів, причепів і схему осей — підготуємо специфікацію та прорахунок.
            </p>

            <h2 className="ds-h2-sm mt-12">
              <span className="ds-num">1</span> Особливості
            </h2>
            <ul className="ds-list mt-4 space-y-2.5 text-[15px] text-ink-secondary sm:text-base">
              <li>
                <b className="text-ink">Парне порівняння</b> лівого й правого колеса кожної осі — без хибних тривог на спусках
              </li>
              <li>
                <b className="text-ink">1 рамний модуль на 4 колеса</b>, живлення від бортової мережі 24 В, без батарейок на ступицях
              </li>
              <li>
                <b className="text-ink">Автоматичне підхоплення</b> змінного напівпричепа бездротовим каналом
              </li>
              <li>
                <b className="text-ink">Тривога водію</b> на 3.5″ екрані, <b className="text-ink">диспетчеру</b> — через 1 SIM + GNSS. Канал сповіщення:{' '}
                <Tbd>Lorem ipsum (SMS / Telegram / вебпанель)</Tbd>
              </li>
            </ul>
          </div>

          <div className="lg:col-span-5 lg:pt-2">
            <RenderShowcase
              variant="truck360"
              locale="uk"
              priority
              figureLabel="Рисунок 1."
              caption="Розміщення на автопоїзді: 8 датчиків на ступицях, 2 рамні модулі, кабінний блок 3.5″."
            />

            <div className="mt-10">
              <p className="ds-table-title">
                <b>Таблиця 1.</b> Основні параметри
              </p>
              <table className="ds-table mt-2">
                <thead>
                  <tr>
                    <th scope="col">Параметр</th>
                    <th scope="col">Значення</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td className="ds-strong">Живлення рамного модуля</td>
                    <td className="font-mono text-ink">24 В</td>
                  </tr>
                  <tr>
                    <td className="ds-strong">Живлення кабінного блока</td>
                    <td className="text-ink">USB <span className="font-mono">5 В</span></td>
                  </tr>
                  <tr>
                    <td className="ds-strong">Поріг різниці ліве / праве</td>
                    <td><Tbd>Lorem ipsum</Tbd></td>
                  </tr>
                  <tr>
                    <td className="ds-strong">Інтервал вимірювань</td>
                    <td><Tbd>Lorem ipsum</Tbd></td>
                  </tr>
                  <tr>
                    <td className="ds-strong">Робоча температура модуля</td>
                    <td><Tbd>Lorem ipsum</Tbd></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      {/* ================= APPLICATIONS · DESCRIPTION · TABLE 1 ================= */}
      <section className={`${WRAP}`}>
        <div className="grid gap-10 border-t border-hair pt-10 md:grid-cols-2 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <h2 className="ds-h2-sm">
              <span className="ds-num">2</span> Застосування
            </h2>
            <ul className="mt-4 space-y-2 text-[15px] text-ink-secondary">
              {[
                'Рефрижератори',
                'Перевізники',
              ].map((item) => (
                <li key={item} className="flex gap-2.5">
                  <span className="mt-[0.7em] h-[2px] w-2.5 shrink-0 bg-ink" aria-hidden="true" />
                  {item}
                </li>
              ))}
            </ul>
          </div>

          <div className="lg:col-span-7">
            <h2 className="ds-h2-sm">
              <span className="ds-num">3</span> Опис
            </h2>
            <p className="mt-4 text-[15px] leading-relaxed text-ink-secondary">
              WheelGuard — це система безперервного контролю температури та вібрації колісних вузлів тягача й напівпричепа. Один герметичний модуль на рамі обслуговує одразу 4 колеса (2 осі), бездротово з’єднується з 3.5-дюймовим екраном у кабіні та попереджає водія й диспетчера ще на початку перегріву.
            </p>
          </div>

        </div>
      </section>

      {/* ================= 4 SCHEMATIC ================= */}
      <section id="schematic" aria-labelledby="schematic-heading" className={`${WRAP} scroll-mt-24 pt-20`}>
        <div className="mb-6 flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
          <div>
            <h2 id="schematic-heading" className="ds-h2">
              <span className="ds-num">4</span> Схема роботи і сценарії
            </h2>
            <p className="mt-3 max-w-[62ch] text-base leading-relaxed text-ink-secondary">
              Замість одного фіксованого порогу система порівнює ліве і праве колесо кожної осі. <b className="text-ink">Рівномірний нагрів на спуску — норма, одне гаряче колесо — тривога.</b>
            </p>
          </div>
          <Link href="/yak-pratsiuie/" className="text-link inline-flex min-h-11 shrink-0 items-center gap-1.5 text-sm font-semibold">
            <span>Повний інженерний розбір</span>
            <ArrowRightIcon size={14} />
          </Link>
        </div>

        <WheelGuardSchematic locale="uk" />
      </section>

      {/* ================= 5 COST ================= */}
      <section aria-labelledby="risk-heading" className={`${WRAP} pt-20`}>
        <h2 id="risk-heading" className="ds-h2">
          <span className="ds-num">5</span> Вартість непоміченого перегріву
        </h2>
        <p className="mt-3 max-w-[62ch] text-base leading-relaxed text-ink-secondary">
          Водій у кабіні не відчуває легкого підклинювання одного колеса на 40-тонному автопоїзді, поки не з’явиться дим або руйнування ступиці.
        </p>

        <div className="mt-8 grid gap-10 lg:grid-cols-12">
          <div className="min-w-0 lg:col-span-7">
            <StatLedger
              title={<><b>Таблиця 5-1.</b> Орієнтири втрат</>}
              columns={{ label: 'Показник', value: 'Значення', source: 'Джерело' }}
              items={[
                { value: VERIFIED_STATS.ttClubFireShare.value, label: 'Пожеж вантажівок починаються біля коліс і гальм', source: VERIFIED_STATS.ttClubFireShare.sourceUk, heat: true },
                { value: VERIFIED_STATS.ukraineBreakdownCost.value, label: 'Прямий ремонт одного колеса без пожежі', source: VERIFIED_STATS.ukraineBreakdownCost.sourceUk },
                { value: VERIFIED_STATS.downtimeDaily.value, label: 'Доба незапланованого простою', source: VERIFIED_STATS.downtimeDaily.sourceUk },
                { value: VERIFIED_STATS.atriMarginalCost.value, label: 'Маржинальна собівартість руху', source: VERIFIED_STATS.atriMarginalCost.sourceUk },
              ]}
            />
          </div>

          <div className="min-w-0 lg:col-span-5">
            <p className="ds-table-title">
              <b>Таблиця 5-2.</b> Один інцидент в Україні, грн
            </p>
            <table className="ds-table mt-2">
              <thead>
                <tr>
                  <th scope="col">Стаття</th>
                  <th scope="col" className="text-right">Сума</th>
                </tr>
              </thead>
              <tbody>
                {['Ремонт ступиці й гальм', 'Евакуація', 'Доба простою'].map((row) => (
                  <tr key={row}>
                    <td className="ds-strong">{row}</td>
                    <td className="text-right font-mono">
                      <Tbd>0 000 грн</Tbd>
                    </td>
                  </tr>
                ))}
                <tr>
                  <td className="ds-strong">Разом</td>
                  <td className="text-right font-mono font-bold">
                    <Tbd>00 000 грн</Tbd>
                  </td>
                </tr>
              </tbody>
            </table>
            <p className="ds-caption mt-2">
              <span className="ds-dagger">‡</span> Lorem ipsum dolor sit amet: дані уточнюються з українськими перевізниками.
            </p>
          </div>
        </div>
      </section>

      {/* ================= 6 CONSTRUCTION ================= */}
      <section aria-labelledby="module-heading" className={`${WRAP} pt-20`}>
        <h2 id="module-heading" className="ds-h2">
          <span className="ds-num">6</span> Конструкція: електроніка на рамі
        </h2>
        <p className="mt-3 max-w-[62ch] text-base leading-relaxed text-ink-secondary">
          Ми відмовилися від окремих батарейкових модулів на кожному колесі. Вся електроніка збору й обробки сигналу винесена в один герметичний корпус на рамі, захищений від ударів каміння та зручний для огляду на СТО.
        </p>

        <div className="mt-8 grid border-t-2 border-ink md:grid-cols-2">
          {[
            { n: '6.1', title: 'Без батарейок на ступицях', text: 'Живлення береться від штатної бортової мережі 24 В на тягачі та напівпричепі.' },
            { n: '6.2', title: 'Без роз’єму в кабіну', text: 'Модуль причепа передає телеметрію на кабінний блок 3.5″ бездротовим каналом і розпізнається після перечеплення.' },
          ].map((item, i) => (
            <div
              key={item.n}
              className={`py-6 md:px-6 ${i > 0 ? 'border-t border-hair md:border-l md:border-t-0' : 'md:pl-0'}`}
            >
              <h3 className="text-lg font-bold text-ink">
                <span className="ds-num mr-2 text-sm">{item.n}</span>
                {item.title}
              </h3>
              <p className="mt-2 text-[15px] leading-relaxed text-ink-secondary">{item.text}</p>
            </div>
          ))}
        </div>

        <div className="mt-6 grid gap-8 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <RenderShowcase
              variant="truckZoom"
              locale="uk"
              figureLabel="Рисунок 3."
              caption="Рамний модуль на рамі причепа: живлення 24 В і чотири кабелі до датчиків на ступицях."
            />
          </div>
          <figure className="lg:col-span-5">
            <div className="ds-grid flex aspect-[16/9] flex-col items-center justify-center border border-dashed border-ink/50 px-6 text-center lg:aspect-auto lg:h-[calc(100%-2.25rem)]">
              <p className="text-xs font-bold uppercase tracking-[0.12em] text-ink">Фото прототипу</p>
              <p className="mt-2 max-w-[30ch] text-sm">
                <Tbd>Lorem ipsum dolor sit amet, consectetur adipiscing elit</Tbd>
              </p>
            </div>
            <figcaption className="ds-caption mt-2.5 text-center">
              <b>Рисунок 4.</b> Прототип на стенді. <Tbd>Lorem ipsum</Tbd>
            </figcaption>
          </figure>
        </div>
      </section>

      {/* ================= 7 KIT ================= */}
      <section aria-labelledby="kit-heading" className={`${WRAP} pt-20`}>
        <h2 id="kit-heading" className="ds-h2">
          <span className="ds-num">7</span> Комплект на один автопоїзд
        </h2>
        <p className="mb-8 mt-3 max-w-[62ch] text-base leading-relaxed text-ink-secondary">
          Комплектація масштабується під реальне співвідношення тягачів і напівпричепів: можна оснастити більше причепів, ніж тягачів, без купівлі зайвих екранів чи SIM-карток.
        </p>
        <KitVisuals locale="uk" title="Таблиця 7-1. Склад комплекту" />
      </section>

      {/* ================= 8 QUESTIONS ================= */}
      <section aria-labelledby="faq-preview-heading" className={`${WRAP} pt-20`}>
        <h2 id="faq-preview-heading" className="ds-h2">
          <span className="ds-num">8</span> Питання перевізників
        </h2>

        <div className="mt-8 grid items-start gap-10 lg:grid-cols-12">
          <div className="lg:col-span-4">
            <h3 className="ds-h2-sm">
              <span className="ds-num">8.1</span> TPMS і пірометр
            </h3>
            <p className="mt-3 text-[15px] leading-relaxed text-ink-secondary">
              Шинна TPMS вимірює повітря всередині шини, куди тепло від заклиненого супорта доходить із великим запізненням. Ручний пірометр працює лише на стоянках. WheelGuard контролює самі колісні вузли безперервно під час руху.
            </p>
            <Link href="/porivniannia/" className="pressable btn btn-secondary mt-5">
              <span>Повне порівняння</span>
              <ArrowRightIcon size={16} />
            </Link>
          </div>

          <div className="lg:col-span-8">
            <h3 className="ds-h2-sm mb-3">
              <span className="ds-num">8.2</span> Часті питання
            </h3>
            <FaqList items={FAQ_HOME_PREVIEW} />
            <Link href="/pytannia/" className="text-link mt-3 inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold">
              <span>Усі 10 питань</span>
              <ArrowRightIcon size={14} />
            </Link>
          </div>
        </div>
      </section>

      {/* ================= DIRECT CONTACT (dark band) ================= */}
      <section id="cta" aria-labelledby="cta-heading" className="surface-obsidian mt-24 scroll-mt-20">
        <div className={`${WRAP} grid gap-12 py-16 lg:grid-cols-12 lg:py-20`}>
          <div className="lg:col-span-7">
            <h2 id="cta-heading" className="ds-display text-4xl text-white sm:text-5xl">
              Підберемо конфігурацію під ваш <span className="text-accent">автопарк.</span>
            </h2>
            <p className="mt-5 max-w-[54ch] text-base leading-relaxed text-white/75">
              Без форм і кол-центру: телефонуйте напряму. На зв’язку {CONTACTS.contactPersonUk}, {contactRole} {BRAND.companyName}. Надішлемо специфікацію та прорахунок вартості за запитом.
            </p>
            <div className="mt-8">
              <ContactActions locale="uk" dark />
            </div>
          </div>

          <div className="lg:col-span-5">
            <table className="w-full border-t-2 border-white/80 text-sm">
              <tbody>
                <tr className="border-b border-white/15">
                  <th scope="row" className="py-3.5 pr-4 text-left align-top font-bold text-white">Що підготувати</th>
                  <td className="py-3.5 text-white/75">
                    <ul className="space-y-1.5">
                      {PREPARE_LIST.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </td>
                </tr>
                <tr className="border-b border-white/15">
                  <th scope="row" className="py-3.5 pr-4 text-left align-top font-bold text-white">Відповідаємо</th>
                  <td className="py-3.5 text-white/60 italic">
                    Lorem ipsum: пн–пт, 00:00–00:00 <span className="ds-dagger not-italic text-accent-on-dark">‡</span>
                  </td>
                </tr>
                <tr className="border-b border-white/15">
                  <th scope="row" className="py-3.5 pr-4 text-left align-top font-bold text-white">Терміни запуску</th>
                  <td className="py-3.5 text-white/60 italic">
                    Lorem ipsum dolor sit amet, consectetur adipiscing elit <span className="ds-dagger not-italic text-accent-on-dark">‡</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* ================= FURTHER READING ================= */}
      <section aria-labelledby="articles-heading" className={`${WRAP} pt-14`}>
        <div className="flex items-end justify-between gap-4 border-b-2 border-ink pb-3">
          <h2 id="articles-heading" className="ds-h2-sm">
            Читати далі
          </h2>
          <Link href="/statti/" className="text-link inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold">
            <span>Усі статті</span>
            <ArrowRightIcon size={14} />
          </Link>
        </div>
        <ul>
          {latestArticles.map((article) => (
            <li key={article.slug} className="border-b border-hair">
              <Link
                href={`/statti/${article.slug}/`}
                className="group flex min-h-14 items-center justify-between gap-4 py-3 text-[15px]"
              >
                <span className="font-semibold text-ink group-hover:text-accent-text">{article.title}</span>
                <span className="inline-flex shrink-0 items-center gap-2 font-mono text-xs text-ink-muted">
                  {article.readingTimeMinutes} хв
                  <ArrowRightIcon size={14} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
