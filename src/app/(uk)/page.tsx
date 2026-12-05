import Link from 'next/link';
import { buildMetadata, getProductJsonLd } from '@/lib/seo';
import { SITE_CONFIG, TEAM_MEMBERS } from '@/lib/site-config';
import { FAQ_ITEMS_UK } from '@/content/faq-uk';
import { JsonLd } from '@/components/JsonLd';
import { ContactActions } from '@/components/ContactActions';
import { TruckSchematicSvg } from '@/components/TruckSchematicSvg';
import {
  AxleSensorIllustration,
  CabScreenIllustration,
  WirelessBridgeIllustration,
} from '@/components/KitVisuals';
import { TeamCard } from '@/components/TeamCard';
import { FaqList } from '@/components/FaqList';
import { AlertTriangleIcon, ArrowRightIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'uk',
  path: '/',
  title: `${SITE_CONFIG.productName.uk} — система контролю гальм і коліс на фурі та причепі від TechBIT`,
  description: SITE_CONFIG.canonicalDescription.uk,
});

export default function UkHomePage() {
  const featuredFaq = FAQ_ITEMS_UK.slice(0, 5);

  return (
    <>
      <JsonLd data={getProductJsonLd('uk')} />

      {/* 1–3. Головний екран: h1, самодостатній перший абзац, кнопки дзвінка й месенджерів */}
      <section className="border-b border-[#e2dfd7] bg-white">
        <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6 sm:py-16 lg:py-20">
          <div className="max-w-3xl">
            <p className="inline-flex items-center gap-2 rounded-full border border-[#fed7aa] bg-[#fff2eb] px-3.5 py-1 text-xs font-semibold uppercase tracking-wide text-[#9a3412]">
              {SITE_CONFIG.tagline.uk} · 5 осей · 24 В
            </p>

            <h1 className="mt-5 text-3xl font-semibold leading-[1.16] tracking-tight text-[#141920] sm:text-4xl lg:text-[44px]">
              Система, яка попереджає водія про заклинене гальмо й перегріте колесо на фурі та причепі
            </h1>

            <p className="mt-5 text-lg leading-relaxed text-[#2d3642] sm:text-[19px]">
              {SITE_CONFIG.canonicalDescription.uk} Вона розрахована на п’ятиосьову зчіпку з бортовою мережею 24 В і передає дані з напівпричепа без додаткових дротів.
            </p>

            <div className="mt-8">
              <ContactActions locale="uk" placement="home_hero" />
              <p className="mt-3 text-sm text-[#5d6878]">
                На зв’язку <strong className="font-semibold text-[#141920]">{SITE_CONFIG.contact.personName.uk}</strong> ({SITE_CONFIG.city.uk}) · Ціна за запитом, залежить від кількості осей.
              </p>
            </div>
          </div>

          <div className="mt-10 grid gap-4 border-t border-[#ece9e1] pt-8 sm:grid-cols-3">
            <div className="rounded-xl bg-[#f8f7f4] p-4">
              <p className="text-sm font-semibold text-[#141920]">П’ять осей під наглядом</p>
              <p className="mt-1 text-sm text-[#475261]">
                Дві осі тягача та три осі напівпричепа контролюються безперервно під час руху.
              </p>
            </div>
            <div className="rounded-xl bg-[#f8f7f4] p-4">
              <p className="text-sm font-semibold text-[#141920]">Ліве проти правого колеса</p>
              <p className="mt-1 text-sm text-[#475261]">
                Порівняння обох сторін на одній осі допомагає бачити саме локальний перегрів.
              </p>
            </div>
            <div className="rounded-xl bg-[#f8f7f4] p-4">
              <p className="text-sm font-semibold text-[#141920]">Причіп без зайвих кабелів</p>
              <p className="mt-1 text-sm text-[#475261]">
                Бездротовий зв’язок працює, коли напівпричепи регулярно перечіплюють між тягачами.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* 4. Що відбувається без контролю + анонімна історія з візиту */}
      <section aria-labelledby="without-monitoring-heading" className="mx-auto max-w-6xl px-4 py-14 sm:px-6 sm:py-16">
        <div className="grid gap-8 lg:grid-cols-12 lg:items-start">
          <div className="lg:col-span-7">
            <h2
              id="without-monitoring-heading"
              className="text-2xl font-semibold tracking-tight text-[#141920] sm:text-3xl"
            >
              Що відбувається без контролю колеса на ходу
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#475261]">
              Коли на причепі починає клинити супорт або підгоряти підшипник, тягач має достатньо тяги, щоб водій не відчув опору на педалі. До першої зупинки вузол встигає перегрітися.
            </p>

            <ol className="mt-6 space-y-3">
              {[
                {
                  step: '1',
                  title: 'Підклинює колодка або гріється підшипник',
                  text: 'Гальмівна колодка не відходить повністю, або в ступиці порушується змащення. Температура на одному колесі починає рости.',
                },
                {
                  step: '2',
                  title: 'Водій не відчуває проблеми в кабіні',
                  text: 'Особливо на напівпричепі: у дзеркалах ще немає диму, а на кермі чи в динаміці тягача зміни майже непомітні.',
                },
                {
                  step: '3',
                  title: 'Тріскає гальмівний диск і руйнується ступиця',
                  text: 'Від перегріву метал веде, википає мастило, виходить з ладу підшипниковий вузол, а в гіршому випадку займаються мастило й шина.',
                },
              ].map((item) => (
                <li key={item.step} className="surface-card flex gap-4 rounded-xl p-4">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#fff2eb] text-sm font-semibold text-[#c2410c]">
                    {item.step}
                  </span>
                  <div>
                    <h3 className="text-base font-semibold text-[#141920]">{item.title}</h3>
                    <p className="mt-1 text-sm leading-relaxed text-[#475261]">{item.text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>

          <aside className="surface-elevated rounded-2xl p-6 sm:p-7 lg:col-span-5 lg:mt-2">
            <div className="inline-flex items-center gap-2 rounded-lg bg-[#fff2eb] px-3 py-1.5 text-xs font-semibold uppercase tracking-wide text-[#9a3412]">
              <AlertTriangleIcon className="h-4 w-4 shrink-0" />
              <span>Із розмови з перевізником</span>
            </div>
            <h3 className="mt-4 text-xl font-semibold leading-snug text-[#141920]">
              Перегріте колесо причепа знайшли вже на стоянці — у гаражі лежали три тріснуті диски
            </h3>
            <p className="mt-3 text-[15px] leading-relaxed text-[#475261]">
              Під час одного з візитів до власника парку перегріте колесо напівпричепа помітили випадково після зупинки. У тому самому гаражі вже лежали три тріснуті гальмівні диски після попередніх рейсів.
            </p>
            <p className="mt-3 text-[15px] leading-relaxed text-[#475261]">
              У кожному випадку сценарій повторювався: супорт починав клинити в дорозі, але без сповіщення в кабіні про це дізнавалися запізно.
            </p>
            <div className="mt-5 border-t border-[#ece9e1] pt-4">
              <Link
                href="/statti/chomu-hriietsia-stupytsia-na-prychepi/"
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
              >
                <span>Детальніше про те, чому гріється ступиця на причепі</span>
                <ArrowRightIcon className="h-4 w-4 shrink-0" />
              </Link>
            </div>
          </aside>
        </div>
      </section>

      {/* 5. Як це працює: 3 кроки + схема фури у форматі SVG */}
      <section aria-labelledby="how-it-works-heading" className="border-y border-[#e2dfd7] bg-white py-14 sm:py-16">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
            <div className="max-w-2xl">
              <h2
                id="how-it-works-heading"
                className="text-2xl font-semibold tracking-tight text-[#141920] sm:text-3xl"
              >
                Як працює система
              </h2>
              <p className="mt-2.5 text-base text-[#475261]">
                Три зрозумілі кроки: вимірювання на кожній осі, порівняння лівого й правого колеса та миттєве попередження водія в кабіні.
              </p>
            </div>

            <Link
              href="/yak-pratsiuie/"
              className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
            >
              <span>Докладний принцип роботи</span>
              <ArrowRightIcon className="h-4 w-4 shrink-0" />
            </Link>
          </div>

          <ol className="mt-8 grid gap-4 md:grid-cols-3">
            <li className="rounded-2xl border border-[#e2dfd7] bg-[#f8f7f4] p-5">
              <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">Крок 1</p>
              <h3 className="mt-2 text-lg font-semibold text-[#141920]">
                Датчик на кожній осі міряє обидва колеса
              </h3>
              <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
                На кожній із п’яти осей тягача та причепа стоїть датчик, який безперервно вимірює температуру й вібрацію лівого та правого колісного вузла.
              </p>
            </li>
            <li className="rounded-2xl border border-[#e2dfd7] bg-[#f8f7f4] p-5">
              <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">Крок 2</p>
              <h3 className="mt-2 text-lg font-semibold text-[#141920]">
                Система порівнює ліве колесо з правим
              </h3>
              <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
                Замість реагування на кожне звичайне гальмування на спуску система порівнює пару коліс на одній осі й виділяє перегрів конкретного колеса.
              </p>
            </li>
            <li className="rounded-2xl border border-[#e2dfd7] bg-[#f8f7f4] p-5">
              <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">Крок 3</p>
              <h3 className="mt-2 text-lg font-semibold text-[#141920]">
                Водій бачить попередження на екрані в кабіні
              </h3>
              <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
                Дані з причепа надходять без дротів. Якщо температура або вібрація виходять за норму, на екрані в кабіні одразу підсвічується потрібна вісь і сторона.
              </p>
            </li>
          </ol>

          <div className="mt-8">
            <TruckSchematicSvg
              locale="uk"
              caption="Схема п’ятиосьової зчіпки: датчики на двох осях тягача і трьох осях напівпричепа, бездротова передача даних і підсвічування перегрітого правого колеса 4-ї осі на екрані водія."
            />
          </div>
        </div>
      </section>

      {/* 6. Що в комплекті (без цін) */}
      <section aria-labelledby="whats-in-kit-heading" className="mx-auto max-w-6xl px-4 py-14 sm:px-6 sm:py-16">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div className="max-w-2xl">
            <h2
              id="whats-in-kit-heading"
              className="text-2xl font-semibold tracking-tight text-[#141920] sm:text-3xl"
            >
              Що входить у комплект на п’ять осей
            </h2>
            <p className="mt-2.5 text-base text-[#475261]">
              Базовий набір для двовісного тягача з тривісним напівпричепом. Конфігурацію під іншу кількість осей підбираємо індивідуально.
            </p>
          </div>
          <p className="inline-flex self-start rounded-lg border border-[#fed7aa] bg-[#fff2eb] px-3.5 py-2 text-sm font-semibold text-[#9a3412] sm:self-auto">
            Ціна за запитом
          </p>
        </div>

        <div className="mt-8 grid gap-5 md:grid-cols-3">
          <article className="surface-card rounded-2xl p-5">
            <AxleSensorIllustration locale="uk" />
            <h3 className="mt-4 text-lg font-semibold text-[#141920]">Датчики на п’ять осей</h3>
            <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
              Герметичні вузли на кожну вісь тягача та причепа, які міряють температуру й вібрацію лівого і правого колеса в робочих умовах траси.
            </p>
          </article>

          <article className="surface-card rounded-2xl p-5">
            <CabScreenIllustration locale="uk" />
            <h3 className="mt-4 text-lg font-semibold text-[#141920]">Екран у кабіну водія</h3>
            <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
              Компактний екран, який живиться від бортової мережі 24 В і показує зрозуміле попередження: яка саме вісь і яке колесо вимагає огляду.
            </p>
          </article>

          <article className="surface-card rounded-2xl p-5">
            <WirelessBridgeIllustration locale="uk" />
            <h3 className="mt-4 text-lg font-semibold text-[#141920]">Бездротовий зв’язок із причепом</h3>
            <p className="mt-2 text-[15px] leading-relaxed text-[#475261]">
              Модуль передачі даних із напівпричепа на тягач без додаткової розетки або кабелю — причіп можна перечіплювати без перепідключення.
            </p>
          </article>
        </div>

        <div className="mt-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-[#e2dfd7] bg-white px-5 py-4 text-sm text-[#475261]">
          <p>
            Хочете порівняти систему з пірометром, оглядом рукою на стоянці та датчиками тиску в шинах?
          </p>
          <Link
            href="/porivniannia/"
            className="inline-flex items-center gap-1.5 font-semibold text-[#c2410c] hover:text-[#9a3412]"
          >
            <span>Дивитися таблицю порівняння</span>
            <ArrowRightIcon className="h-4 w-4 shrink-0" />
          </Link>
        </div>
      </section>

      {/* 7. Скільки коштує одна поломка */}
      <section aria-labelledby="breakdown-cost-heading" className="border-y border-[#e2dfd7] bg-white py-14 sm:py-16">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="grid gap-8 lg:grid-cols-12 lg:items-center">
            <div className="lg:col-span-7">
              <h2
                id="breakdown-cost-heading"
                className="text-2xl font-semibold tracking-tight text-[#141920] sm:text-3xl"
              >
                Скільки коштує одна поломка через перегрів колеса
              </h2>
              <p className="mt-3 text-base leading-relaxed text-[#475261]">
                За цифрами з розмов із українськими перевізниками, один випадок із заклиненим гальмом і виходом ступиці з ладу обходиться щонайменше у <strong className="font-semibold text-[#141920]">800 доларів</strong> лише на запчастини та ремонт — без урахування простою фури, евакуації й зриву доставки.
              </p>
              <p className="mt-3 text-sm text-[#5d6878]">
                Джерело цифр: оцінки власників парків із розмов із командою TechBIT (Україна).
              </p>
              <div className="mt-5">
                <Link
                  href="/statti/skilky-koshtuie-odne-zaklynene-koleso/"
                  className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
                >
                  <span>Повний розбір витрат на поломку і простій</span>
                  <ArrowRightIcon className="h-4 w-4 shrink-0" />
                </Link>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-3 lg:col-span-5 lg:grid-cols-1">
              <div className="rounded-xl border border-[#e2dfd7] bg-[#f8f7f4] p-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-[#5d6878]">
                  Заміна ступиці
                </p>
                <p className="mt-1 text-2xl font-semibold text-[#141920]">близько 500 $</p>
                <p className="mt-1 text-xs text-[#5d6878]">Орієнтовна вартість вузла (з розмов із перевізниками)</p>
              </div>
              <div className="rounded-xl border border-[#e2dfd7] bg-[#f8f7f4] p-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-[#5d6878]">
                  Робота й супутні деталі
                </p>
                <p className="mt-1 text-2xl font-semibold text-[#141920]">від 300 $</p>
                <p className="mt-1 text-xs text-[#5d6878]">Робота механіків, мастило, дрібні витратні (у гаражі чи на СТО)</p>
              </div>
              <div className="rounded-xl border border-[#fed7aa] bg-[#fff2eb] p-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-[#9a3412]">
                  Разом за один випадок
                </p>
                <p className="mt-1 text-2xl font-semibold text-[#9a3412]">від 800 $ + простій</p>
                <p className="mt-1 text-xs text-[#9a3412]">Окрім самого ремонту: затримка рейсу й ремонт у дорозі</p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 8. Хто ми */}
      <section aria-labelledby="team-heading" className="mx-auto max-w-6xl px-4 py-14 sm:px-6 sm:py-16">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div className="max-w-2xl">
            <h2
              id="team-heading"
              className="text-2xl font-semibold tracking-tight text-[#141920] sm:text-3xl"
            >
              Хто стоїть за системою
            </h2>
            <p className="mt-2.5 text-base text-[#475261]">
              Команда {SITE_CONFIG.teamName} зі Львова. Проєктуємо електроніку, алгоритми аналізу та корпуси самі й напряму відповідаємо за систему перед перевізниками.
            </p>
          </div>
          <Link
            href="/pro-nas/"
            className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
          >
            <span>Сторінка команди</span>
            <ArrowRightIcon className="h-4 w-4 shrink-0" />
          </Link>
        </div>

        <div className="mt-8 grid gap-5 md:grid-cols-3">
          {TEAM_MEMBERS.map((member) => (
            <TeamCard key={member.id} member={member} locale="uk" />
          ))}
        </div>
      </section>

      {/* 9. Часті питання (4–5 питань + посилання на повний список) */}
      <section aria-labelledby="faq-preview-heading" className="border-t border-[#e2dfd7] bg-white py-14 sm:py-16">
        <div className="mx-auto max-w-4xl px-4 sm:px-6">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
            <div>
              <h2
                id="faq-preview-heading"
                className="text-2xl font-semibold tracking-tight text-[#141920] sm:text-3xl"
              >
                Питання, які ставлять найчастіше
              </h2>
              <p className="mt-2 text-base text-[#475261]">
                Коротко про спуски, перечіплювання причепа, живлення 24 В і встановлення.
              </p>
            </div>
            <Link
              href="/pytannia/"
              className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
            >
              <span>Усі 8 питань, включно з обмеженнями</span>
              <ArrowRightIcon className="h-4 w-4 shrink-0" />
            </Link>
          </div>

          <div className="mt-8">
            <FaqList items={featuredFaq} headingLevel="h3" />
          </div>
        </div>
      </section>

      {/* 10. Контакти ще раз */}
      <section aria-labelledby="contact-cta-heading" className="mx-auto max-w-6xl px-4 pt-14 sm:px-6">
        <div className="rounded-2xl bg-[#11161d] p-7 text-white sm:p-10">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-wider text-[#fb923c]">
              Прямий зв’язок без форм і кол-центрів
            </p>
            <h2
              id="contact-cta-heading"
              className="mt-2 text-2xl font-semibold tracking-tight text-white sm:text-3xl"
            >
              Обговорити систему для вашого автопарку
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#cbd5e1]">
              Подзвоніть або напишіть у Viber чи Telegram. Відповідає <strong className="font-semibold text-white">{SITE_CONFIG.contact.personName.uk}</strong> ({SITE_CONFIG.city.uk}). Підкажемо по комплектації на вашу кількість осей і назвемо вартість після розмови.
            </p>
          </div>

          <div className="mt-7">
            <ContactActions locale="uk" placement="home_bottom" tone="dark" showPhoneNumber />
          </div>
        </div>
      </section>
    </>
  );
}
