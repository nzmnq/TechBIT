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
import { ContactActions } from '@/components/ContactActions';
import { DOC_ID } from '@/components/SiteFooter';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'uk',
  path: '/',
  useRawTitle: true,
  title: 'WheelGuard (TechBIT) — контроль гальм і коліс вантажівок',
  description:
    'WheelGuard (TechBIT, Львів) — безперервний контроль гальм, ступиць і підшипників вантажівок та причепів. Сигнал водію й диспетчеру без хибних тривог.',
});

const WRAP = 'mx-auto max-w-6xl px-4 sm:px-6 lg:px-8';

const KEY_METRICS = [
  {
    value: VERIFIED_STATS.ttClubFireShare.value,
    label: 'пожеж вантажівок починаються біля коліс і гальм',
    source: 'TT Club, 2024',
    heat: true,
  },
  {
    value: VERIFIED_STATS.ukraineBreakdownCost.value,
    label: 'прямий ремонт одного колеса без пожежі',
    source: 'перевізники України',
    heat: false,
  },
  {
    value: VERIFIED_STATS.downtimeDaily.value,
    label: 'доба незапланованого простою авто',
    source: 'TMC / FleetNet, США',
    heat: false,
  },
  {
    value: VERIFIED_STATS.atriMarginalCost.value,
    label: 'маржинальна собівартість руху фури',
    source: 'ATRI, 2025/2026',
    heat: false,
  },
] as const;

export default function HomePage() {
  const latestArticles = getAllArticles().slice(0, 3);

  return (
    <>
      <JsonLd
        data={[
          buildProductJsonLd('uk'),
          buildVideoObjectJsonLd('truck360', 'uk', '/'),
          buildFaqJsonLd(FAQ_HOME_PREVIEW),
        ]}
      />

      {/* ================= COMPACT DOCUMENT ROW ================= */}
      <div className="border-b-2 border-ink">
        <div className={`${WRAP} flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3.5 text-xs text-ink-secondary sm:text-sm`}>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span className="font-mono font-bold text-ink">{DOC_ID}</span>
            <span>Рефрижератори та перевізники</span>
            <span className="hidden sm:inline">· {BRAND.cityUk}</span>
          </div>
          <p className="font-mono text-xs font-bold uppercase tracking-[0.08em] text-ink">
            {BRAND.productName} · Контроль колісних вузлів
          </p>
        </div>
      </div>

      {/* ================= HERO: CONCISE OVERVIEW, EXPLORATION-FIRST CTA ================= */}
      <section className={`${WRAP} pb-8 pt-6 lg:pb-10 lg:pt-8`}>
        <div className="grid items-start gap-7 lg:grid-cols-12 lg:gap-10">
          <div className="lg:col-span-6">
            <h1 className="ds-display text-[2rem] text-ink sm:text-[2.625rem] lg:text-[2.625rem]">
              Вчасне попередження про перегрів колеса, гальм і підшипника <span className="text-accent-text">в русі.</span>
            </h1>

            <p className="mt-3.5 max-w-[54ch] text-[15px] leading-relaxed text-ink-secondary sm:text-base">
              <strong className="font-bold text-ink">WheelGuard</strong> — система безперервного контролю гальм, ступиць і підшипників тягачів та напівпричепів від команди TechBIT (Львів). Попереджає водія й диспетчера до поломки, простою або займання.
            </p>

            <ul className="ds-list mt-4 space-y-1.5 text-sm text-ink-secondary sm:text-[15px]">
              <li>
                <b className="text-ink">Без хибних тривог на спусках</b> — власний алгоритм відрізняє звичайне гальмування від реальної несправності
              </li>
              <li>
                <b className="text-ink">Без батарейок у колесах</b> — живлення від бортової мережі 24 В, без перешкод на шиномонтажі
              </li>
              <li>
                <b className="text-ink">Змінні причепи без кабелів</b> — автоматичне підхоплення оснащеного напівпричепа після зчеплення
              </li>
              <li>
                <b className="text-ink">Екран 3.5″ у кабіні + диспетчер</b> — точна позиція колеса водію та 1 SIM з геолокацією на весь автопоїзд
              </li>
            </ul>

            {/* Calm discovery buttons first — phone/messengers stay available after product overview */}
            <div className="mt-5 grid gap-2.5 sm:flex sm:flex-wrap">
              <Link href="/yak-pratsiuie/" className="pressable btn btn-primary w-full sm:w-auto">
                <span>Як працює система</span>
                <ArrowRightIcon size={16} />
              </Link>
              <Link href="/porivniannia/" className="pressable btn btn-secondary w-full sm:w-auto">
                <span>Порівняти з TPMS</span>
              </Link>
            </div>
            <p className="mt-2.5 text-xs text-ink-muted">
              Ціна за запитом під ваш автопарк ·{' '}
              <a href="#cta" className="font-semibold text-ink underline hover:text-accent-text">
                Перейти до команди і контактів ↓
              </a>
            </p>
          </div>

          <div className="lg:col-span-6">
            <RenderShowcase
              variant="truck360"
              locale="uk"
              priority
              figureLabel="Рисунок 1."
              caption="Огляд встановлення WheelGuard на автопоїзді: контроль коліс тягача й напівпричепа та екран у кабіні."
            />
          </div>
        </div>
      </section>

      {/* ================= 1 COMPACT LOSS METRICS ================= */}
      <section aria-labelledby="risk-heading" className={`${WRAP} py-8`}>
        <div className="border-t-2 border-ink pt-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 id="risk-heading" className="ds-h2-sm">
              <span className="ds-num">1</span> Чому один перегрів коштує дорого
            </h2>
            <Link href="/statti/skilky-koshtuie-odne-zaklynene-koleso/" className="text-link inline-flex items-center gap-1 text-xs font-semibold sm:text-sm">
              <span>Детальний розрахунок</span>
              <ArrowRightIcon size={13} />
            </Link>
          </div>

          <dl className="mt-4 grid grid-cols-2 border border-hair bg-white lg:grid-cols-4">
            {KEY_METRICS.map((item, idx) => (
              <div
                key={item.label}
                className={`p-4 ${item.heat ? 'bg-accent-tint' : ''} ${idx % 2 === 1 ? 'border-l border-hair' : ''} ${idx >= 2 ? 'border-t border-hair lg:border-l lg:border-t-0' : ''}`}
              >
                <dt className="text-xs leading-snug text-ink-secondary">{item.label}</dt>
                <dd className={`mt-1.5 font-mono text-xl font-bold tabular-nums sm:text-2xl ${item.heat ? 'text-accent-text' : 'text-ink'}`}>
                  {item.value}
                </dd>
                <p className="mt-1 text-[11px] text-ink-muted">{item.source}</p>
              </div>
            ))}
          </dl>
        </div>
      </section>

      {/* ================= 2 INTERACTIVE ROAD SCENARIOS ================= */}
      <section id="schematic" aria-labelledby="schematic-heading" className={`${WRAP} scroll-mt-24 py-8`}>
        <div className="mb-5 flex flex-col gap-2 md:flex-row md:items-end md:justify-between">
          <div>
            <h2 id="schematic-heading" className="ds-h2">
              <span className="ds-num">2</span> Що бачать водій і диспетчер у рейсі
            </h2>
            <p className="mt-2 max-w-[60ch] text-sm leading-relaxed text-ink-secondary sm:text-base">
              Власний алгоритм відсіює хибні тривоги на спуску й миттєво вказує на реальний перегрів конкретного колеса.
            </p>
          </div>
          <Link href="/yak-pratsiuie/" className="text-link inline-flex min-h-10 shrink-0 items-center gap-1.5 text-sm font-semibold">
            <span>Склад рішення та деталі</span>
            <ArrowRightIcon size={14} />
          </Link>
        </div>

        <WheelGuardSchematic locale="uk" />

        {/* Quick navigation strip to deep sections without bloating homepage scroll */}
        <div className="mt-6 grid grid-cols-2 gap-px border border-ink bg-ink sm:grid-cols-4">
          {[
            { href: '/yak-pratsiuie/', label: 'Як працює та склад' },
            { href: '/porivniannia/', label: 'Порівняння з TPMS' },
            { href: '/pytannia/', label: '10 частих питань' },
            { href: '/statti/', label: 'Статті для парків' },
          ].map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className="flex min-h-12 items-center justify-between gap-2 bg-surface-subtle px-3.5 py-2.5 text-xs font-bold text-ink transition-colors duration-150 hover:bg-white hover:text-accent-text sm:text-sm"
            >
              <span>{item.label}</span>
              <ArrowRightIcon size={14} className="shrink-0" />
            </Link>
          ))}
        </div>
      </section>

      {/* ================= 3 TEAM (ALL 3 FOUNDERS) & DIRECT CONTACT ================= */}
      <section id="cta" aria-labelledby="cta-heading" className="surface-obsidian mt-10 scroll-mt-20">
        <div className={`${WRAP} grid gap-10 py-12 lg:grid-cols-12 lg:py-16`}>
          <div className="lg:col-span-6">
            <h2 id="cta-heading" className="ds-display text-3xl text-white sm:text-4xl">
              Підберемо конфігурацію під ваш <span className="text-accent-on-dark">автопарк.</span>
            </h2>
            <p className="mt-4 max-w-[52ch] text-sm leading-relaxed text-white/80 sm:text-base">
              Без форм і кол-центру: телефонуйте напряму. На зв’язку <strong className="text-white">{CONTACTS.contactPersonUk}</strong>, співзасновник {BRAND.companyName} ({BRAND.cityUk}). Підкажіть кількість тягачів, напівпричепів і тип осей — підготуємо специфікацію та прорахунок за запитом.
            </p>
            <div className="mt-6">
              <ContactActions locale="uk" dark />
            </div>
          </div>

          <div className="lg:col-span-6">
            <div className="border-t-2 border-white/80 pt-4">
              <div className="flex items-baseline justify-between gap-4">
                <h3 className="text-xs font-bold uppercase tracking-[0.12em] text-accent-on-dark">
                  Команда TechBIT · Львів
                </h3>
                <Link href="/pro-nas/" className="text-xs font-semibold text-white/80 underline hover:text-white">
                  Про команду →
                </Link>
              </div>

              <ul className="mt-3 divide-y divide-white/15">
                {TEAM_MEMBERS.map((member) => (
                  <li key={member.id} className="flex items-center gap-3.5 py-3">
                    <span
                      aria-hidden="true"
                      className="flex h-10 w-10 shrink-0 items-center justify-center border border-white/30 bg-white/10 font-mono text-xs font-bold text-white"
                    >
                      {member.initials}
                    </span>
                    <div className="min-w-0">
                      <p className="text-sm font-bold text-white">{member.nameUk}</p>
                      <p className="text-xs text-white/70">{member.shortRoleUk}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </section>

      {/* ================= COMPACT FURTHER READING ================= */}
      <section aria-labelledby="articles-heading" className={`${WRAP} pt-10`}>
        <div className="flex items-end justify-between gap-4 border-b-2 border-ink pb-2.5">
          <h2 id="articles-heading" className="ds-h2-sm">
            Корисні матеріали
          </h2>
          <Link href="/statti/" className="text-link inline-flex min-h-10 items-center gap-1.5 text-sm font-semibold">
            <span>Усі статті</span>
            <ArrowRightIcon size={14} />
          </Link>
        </div>

        <ul className="divide-y divide-hair">
          {latestArticles.map((article) => (
            <li key={article.slug} className="flex flex-col gap-1 py-3.5 sm:flex-row sm:items-baseline sm:justify-between sm:gap-6">
              <Link
                href={`/statti/${article.slug}/`}
                className="text-sm font-bold text-ink transition-colors duration-150 hover:text-accent-text sm:text-base"
              >
                {article.title}
              </Link>
              <span className="shrink-0 font-mono text-xs tabular-nums text-ink-muted">
                {article.category} · {article.readingTimeMinutes} хв
              </span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
