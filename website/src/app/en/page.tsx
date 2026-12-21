import Link from 'next/link';
import { BRAND, CONTACTS, TEAM_MEMBERS, VERIFIED_STATS } from '@/lib/site-config';
import {
  buildPageMetadata,
  buildProductJsonLd,
} from '@/lib/seo';
import { JsonLd } from '@/components/JsonLd';
import { BlackStage } from '@/components/BlackStage';
import { WheelGuardSchematic } from '@/components/WheelGuardSchematic';
import { STAGE_SHOTS } from '@/lib/stage-shots';
import { LossMetrics } from '@/components/LossMetrics';
import { ContactActions } from '@/components/ContactActions';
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
    source: 'TT Club, 2026',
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
        ]}
      />

      {/* ================= HERO: HEADLINE + BLACK STAGE WITH THE RENDERS ================= */}
      <BlackStage
        title={['Wheel overheating', 'spotted']}
        hot="before the fire"
        lead={
          <>
            <strong className="font-bold text-ink">WheelGuard</strong> continuously monitors tractor and semi-trailer brakes, hubs, and bearings while driving. No false alarms on descents.
          </>
        }
        actions={
          <>
            <Link href="/en/how-it-works/" className="pressable btn btn-primary">
              <span>How it works</span>
              <ArrowRightIcon size={16} />
            </Link>
            <Link href="/en/market/" className="pressable btn btn-secondary">
              Market &amp; risk data
            </Link>
          </>
        }
        note="~60% of truck and trailer fires start at wheel and brake ends (TT Club, 2026)"
        locale="en"
        shots={STAGE_SHOTS.en}
      />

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

          <LossMetrics items={KEY_METRICS} />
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
