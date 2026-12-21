import Link from 'next/link';
import { BRAND, CONTACTS, TEAM_MEMBERS, VERIFIED_STATS } from '@/lib/site-config';
import {
  buildPageMetadata,
  buildProductJsonLd,
  buildVideoObjectJsonLd,
} from '@/lib/seo';
import { JsonLd } from '@/components/JsonLd';
import { RenderShowcase } from '@/components/RenderShowcase';
import { WheelGuardSchematic } from '@/components/WheelGuardSchematic';
import { ContactActions } from '@/components/ContactActions';
import { DOC_ID } from '@/components/SiteFooter';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'en',
  path: '/en/',
  useRawTitle: true,
  title: 'WheelGuard (TechBIT) — Truck Wheel & Brake Monitoring',
  description:
    'WheelGuard by TechBIT (Lviv, Ukraine) monitors truck and semi-trailer brakes, hubs, and bearings while driving. Early alerts with zero wheel batteries.',
});

const WRAP = 'mx-auto max-w-6xl px-4 sm:px-6 lg:px-8';

const KEY_METRICS = [
  {
    value: VERIFIED_STATS.ttClubFireShare.value,
    label: 'of truck & trailer fires start at wheel/brake ends',
    source: 'TT Club, 2024',
    heat: true,
  },
  {
    value: VERIFIED_STATS.ukraineBreakdownCost.valueEn,
    label: 'base roadside hub repair without fire',
    source: 'Ukraine carriers',
    heat: false,
  },
  {
    value: VERIFIED_STATS.downtimeDaily.valueEn,
    label: 'direct unplanned truck downtime per day',
    source: 'TMC / FleetNet, USA',
    heat: false,
  },
  {
    value: VERIFIED_STATS.atriMarginalCost.valueEn,
    label: 'average marginal operating cost',
    source: 'ATRI, 2025/2026',
    heat: false,
  },
] as const;

export default function EnHomePage() {
  return (
    <>
      <JsonLd
        data={[
          buildProductJsonLd('en'),
          buildVideoObjectJsonLd('truck360', 'en', '/en/'),
        ]}
      />

      <div className="border-b-2 border-ink">
        <div className={`${WRAP} flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3.5 text-xs text-ink-secondary sm:text-sm`}>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span className="font-mono font-bold text-ink">{DOC_ID}</span>
            <span>Reefers & commercial freight fleets</span>
            <span className="hidden sm:inline">· {BRAND.cityEn}</span>
          </div>
          <p className="font-mono text-xs font-bold uppercase tracking-[0.08em] text-ink">
            {BRAND.productName} · Wheel-End Monitoring
          </p>
        </div>
      </div>

      {/* ================= HERO: CONCISE, EXPLORATION-FIRST ================= */}
      <section className={`${WRAP} pb-8 pt-6 lg:pb-10 lg:pt-8`}>
        <div className="grid items-start gap-7 lg:grid-cols-12 lg:gap-10">
          <div className="lg:col-span-6">
            <h1 className="ds-display text-[2rem] text-ink sm:text-[2.625rem] lg:text-[2.625rem]">
              Early wheel, brake, and hub-bearing overheat warnings <span className="text-accent-text">while driving.</span>
            </h1>

            <p className="mt-3.5 max-w-[54ch] text-[15px] leading-relaxed text-ink-secondary sm:text-base">
              <strong className="font-bold text-ink">WheelGuard</strong> continuously monitors tractor and semi-trailer brakes, hubs, and bearings — warning the driver and fleet dispatcher before a breakdown, downtime, or fire escalates.
            </p>

            <ul className="ds-list mt-4 space-y-1.5 text-sm text-ink-secondary sm:text-[15px]">
              <li>
                <b className="text-ink">No false alarms on descents</b> — proprietary algorithm separates normal braking load from real wheel faults
              </li>
              <li>
                <b className="text-ink">Zero batteries inside wheels</b> — 24V vehicle power with zero tire-service interference
              </li>
              <li>
                <b className="text-ink">Cable-free trailer swaps</b> — automatic recognition when coupling to another equipped semi-trailer
              </li>
              <li>
                <b className="text-ink">3.5″ cab display + dispatch</b> — exact wheel position for the driver plus single SIM + GNSS per rig
              </li>
            </ul>

            <div className="mt-5 grid gap-2.5 sm:flex sm:flex-wrap">
              <Link href="/en/how-it-works/" className="pressable btn btn-primary w-full sm:w-auto">
                <span>How it works</span>
                <ArrowRightIcon size={16} />
              </Link>
              <Link href="/en/market/" className="pressable btn btn-secondary w-full sm:w-auto">
                <span>Market & risk data</span>
              </Link>
            </div>
            <p className="mt-2.5 text-xs text-ink-muted">
              Pricing on request by fleet size ·{' '}
              <a href="#cta" className="font-semibold text-ink underline hover:text-accent-text">
                Jump to team & contact ↓
              </a>
            </p>
          </div>

          <div className="lg:col-span-6">
            <RenderShowcase
              variant="truck360"
              locale="en"
              priority
              figureLabel="Figure 1."
              caption="Full tractor and semi-trailer coverage: continuous wheel-end monitoring with a 3.5″ driver display."
            />
          </div>
        </div>
      </section>

      {/* ================= 1 COMPACT LOSS METRICS ================= */}
      <section aria-labelledby="en-stats-heading" className={`${WRAP} py-8`}>
        <div className="border-t-2 border-ink pt-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 id="en-stats-heading" className="ds-h2-sm">
              <span className="ds-num">1</span> Why wheel-end failures are expensive
            </h2>
            <Link href="/en/market/" className="text-link inline-flex items-center gap-1 text-xs font-semibold sm:text-sm">
              <span>Verified sources</span>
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
      <section id="schematic" aria-labelledby="en-schematic-heading" className={`${WRAP} scroll-mt-24 py-8`}>
        <div className="mb-5 flex flex-col gap-2 md:flex-row md:items-end md:justify-between">
          <div>
            <h2 id="en-schematic-heading" className="ds-h2">
              <span className="ds-num">2</span> What the driver and dispatcher see
            </h2>
            <p className="mt-2 max-w-[60ch] text-sm leading-relaxed text-ink-secondary sm:text-base">
              WheelGuard filters normal descent braking while flagging real wheel-end overheating immediately.
            </p>
          </div>
          <Link href="/en/how-it-works/" className="text-link inline-flex min-h-10 shrink-0 items-center gap-1.5 text-sm font-semibold">
            <span>Full overview & comparison</span>
            <ArrowRightIcon size={14} />
          </Link>
        </div>

        <WheelGuardSchematic locale="en" />
      </section>

      {/* ================= 3 TEAM (ALL 3 FOUNDERS) & DIRECT CONTACT ================= */}
      <section id="cta" aria-labelledby="en-cta-heading" className="surface-obsidian mt-10 scroll-mt-20">
        <div className={`${WRAP} grid gap-10 py-12 lg:grid-cols-12 lg:py-16`}>
          <div className="lg:col-span-6">
            <h2 id="en-cta-heading" className="ds-display text-3xl text-white sm:text-4xl">
              Tailored specification for your <span className="text-accent-on-dark">fleet.</span>
            </h2>
            <p className="mt-4 max-w-[52ch] text-sm leading-relaxed text-white/80 sm:text-base">
              No forms or call centers. Your direct contact is <strong className="text-white">{CONTACTS.contactPersonEn}</strong>, co-founder at {BRAND.companyName} ({BRAND.cityEn}). Share your tractor/trailer count and axle layout for a tailored quote on request.
            </p>
            <div className="mt-6">
              <ContactActions locale="en" dark />
            </div>
          </div>

          <div className="lg:col-span-6">
            <div className="border-t-2 border-white/80 pt-4">
              <div className="flex items-baseline justify-between gap-4">
                <h3 className="text-xs font-bold uppercase tracking-[0.12em] text-accent-on-dark">
                  TechBIT Team · Lviv, Ukraine
                </h3>
                <Link href="/en/team/" className="text-xs font-semibold text-white/80 underline hover:text-white">
                  Full team →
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
                      <p className="text-sm font-bold text-white">{member.nameEn}</p>
                      <p className="text-xs text-white/70">{member.shortRoleEn}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
