import Link from 'next/link';
import { BRAND, CONTACTS, VERIFIED_STATS } from '@/lib/site-config';
import {
  buildPageMetadata,
  buildProductJsonLd,
  buildVideoObjectJsonLd,
} from '@/lib/seo';
import { JsonLd } from '@/components/JsonLd';
import { RenderShowcase } from '@/components/RenderShowcase';
import { WheelGuardSchematic } from '@/components/WheelGuardSchematic';
import { KitVisuals } from '@/components/KitVisuals';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon, CheckIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'en',
  path: '/en/',
  useRawTitle: true,
  title: 'WheelGuard (TechBIT) — Commercial Truck Wheel, Brake & Bearing Monitoring',
  description:
    'WheelGuard by TechBIT (Lviv, Ukraine) continuously monitors wheel-end temperature and vibration on tractors and semi-trailers. One frame module per 4 wheels, wireless trailer auto-pairing, and a 3.5-inch cab display.',
});

export default function EnHomePage() {
  return (
    <>
      <JsonLd
        data={[
          buildProductJsonLd('en'),
          buildVideoObjectJsonLd('truck360', 'en', '/en/'),
          buildVideoObjectJsonLd('truckZoom', 'en', '/en/'),
        ]}
      />

      <section className="mx-auto max-w-6xl px-4 pb-12 pt-8 sm:px-6 sm:pt-12 lg:px-8 lg:pb-16">
        <div className="grid items-center gap-8 lg:grid-cols-12 lg:gap-10">
          <div className="lg:col-span-6">
            <div className="inline-flex items-center gap-2 rounded-full bg-white px-3.5 py-1.5 text-xs font-semibold text-[#3F4B5B] shadow-[0_0_0_1px_rgb(17_22_28/0.09)]">
              <span className="h-2 w-2 rounded-full bg-[#EA580C]" aria-hidden="true" />
              <span>{BRAND.productName} • Engineered by {BRAND.companyName} ({BRAND.cityEn})</span>
            </div>

            <h1 className="mt-5 text-3xl font-semibold tracking-tight text-[#11161C] sm:text-4xl lg:text-[2.75rem] lg:leading-[1.12]">
              Early wheel, brake, and hub-bearing overheat warnings while driving
            </h1>

            <p className="mt-4 text-base leading-relaxed text-[#3F4B5B] sm:text-[17px]">
              <strong className="font-semibold text-[#11161C]">WheelGuard</strong> continuously tracks temperature and vibration across tractor and semi-trailer wheel ends. One chassis-mounted module serves 4 wheels (2 axles), pairs wirelessly with any equipped trailer, and alerts the driver on a 3.5-inch cab screen plus the dispatcher via a single SIM + GNSS link.
            </p>

            <ul className="mt-5 grid gap-2 text-sm text-[#11161C] sm:grid-cols-2">
              {[
                '1 frame module per 4 wheels (zero hub batteries)',
                'Left/right axle-pair asymmetry detection',
                'Automatic wireless trailer handoff',
                '3.5" cab display + single SIM/GNSS uplink',
              ].map((point) => (
                <li key={point} className="flex items-start gap-2">
                  <CheckIcon size={16} className="mt-0.5 shrink-0 text-[#B84309]" />
                  <span>{point}</span>
                </li>
              ))}
            </ul>

            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link
                href="/en/contact/"
                className="pressable inline-flex min-h-12 items-center gap-2 rounded-xl bg-[#EA580C] ps-5 pe-4 text-sm font-semibold text-white hover:bg-[#C2410C]"
              >
                <span>Request fleet specification</span>
                <ArrowRightIcon size={16} />
              </Link>
              <Link
                href="/en/how-it-works/"
                className="pressable inline-flex min-h-12 items-center rounded-xl bg-white px-5 text-sm font-semibold text-[#11161C] ring-1 ring-[#11161C]/12 hover:bg-[#F1F4F8]"
              >
                How it works
              </Link>
            </div>

            <p className="mt-3 text-xs text-[#5A6779]">
              Pricing on request by fleet size and axle count. Direct engineering line:{' '}
              <a href={CONTACTS.phoneHref} className="tabular-nums font-semibold text-[#11161C] hover:text-[#B84309]">
                {CONTACTS.phoneDisplay}
              </a>
            </p>
          </div>

          <div className="lg:col-span-6">
            <RenderShowcase
              variant="truck360"
              locale="en"
              priority
              eyebrow="WheelGuard • 360° Full-Rig Render"
              caption="Full tractor and semi-trailer installation: 4 tractor wheel sensors, 4 working semi-trailer wheel sensors, 2 frame modules, and cab unit."
            />
          </div>
        </div>
      </section>

      <section aria-labelledby="en-stats-heading" className="mx-auto max-w-6xl px-4 py-8 sm:px-6 lg:px-8">
        <div className="surface-card rounded-[20px] p-6 sm:p-8">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
                Verified commercial risk benchmarks
              </p>
              <h2 id="en-stats-heading" className="mt-1.5 text-2xl font-semibold tracking-tight text-[#11161C]">
                Why wheel-end failures are expensive
              </h2>
            </div>
            <Link href="/en/market/" className="text-sm font-semibold text-[#B84309] hover:text-[#EA580C]">
              Full market & risk context →
            </Link>
          </div>

          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-2xl bg-[#F7F8FA] p-5 ring-1 ring-[#11161C]/8">
              <p className="tabular-nums text-2xl font-semibold text-[#B84309]">
                {VERIFIED_STATS.ttClubFireShare.value}
              </p>
              <p className="mt-1.5 text-sm font-semibold text-[#11161C]">
                of truck & trailer fires start at wheel/brake ends
              </p>
              <p className="mt-2 text-xs text-[#5A6779]">{VERIFIED_STATS.ttClubFireShare.sourceEn}.</p>
            </div>
            <div className="rounded-2xl bg-[#F7F8FA] p-5 ring-1 ring-[#11161C]/8">
              <p className="tabular-nums text-2xl font-semibold text-[#11161C]">
                {VERIFIED_STATS.ukraineBreakdownCost.valueEn}
              </p>
              <p className="mt-1.5 text-sm font-semibold text-[#11161C]">
                base hub repair per roadside incident
              </p>
              <p className="mt-2 text-xs text-[#5A6779]">{VERIFIED_STATS.ukraineBreakdownCost.sourceEn}.</p>
            </div>
            <div className="rounded-2xl bg-[#F7F8FA] p-5 ring-1 ring-[#11161C]/8">
              <p className="tabular-nums text-2xl font-semibold text-[#11161C]">
                {VERIFIED_STATS.downtimeDaily.valueEn}
              </p>
              <p className="mt-1.5 text-sm font-semibold text-[#11161C]">
                direct unplanned truck downtime per day
              </p>
              <p className="mt-2 text-xs text-[#5A6779]">{VERIFIED_STATS.downtimeDaily.sourceEn}.</p>
            </div>
            <div className="rounded-2xl bg-[#F7F8FA] p-5 ring-1 ring-[#11161C]/8">
              <p className="tabular-nums text-2xl font-semibold text-[#11161C]">
                {VERIFIED_STATS.atriMarginalCost.valueEn}
              </p>
              <p className="mt-1.5 text-sm font-semibold text-[#11161C]">
                average marginal operating cost
              </p>
              <p className="mt-2 text-xs text-[#5A6779]">{VERIFIED_STATS.atriMarginalCost.sourceEn}.</p>
            </div>
          </div>
        </div>
      </section>

      <section aria-labelledby="en-schematic-heading" className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="mb-6 max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
            Interactive System Architecture
          </p>
          <h2 id="en-schematic-heading" className="mt-1.5 text-2xl font-semibold tracking-tight text-[#11161C] sm:text-3xl">
            How WheelGuard separates real wheel faults from normal downhill braking
          </h2>
        </div>
        <WheelGuardSchematic locale="en" />
      </section>

      <section aria-labelledby="en-closeup-heading" className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="grid items-center gap-8 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <RenderShowcase
              variant="truckZoom"
              locale="en"
              eyebrow="3D Close-Up • 4-Wheel Frame Module"
              caption="One sealed chassis module serves four wheel-end sensor cables on 24V vehicle power, paired wirelessly to the 3.5-inch cab display."
            />
          </div>
          <div className="lg:col-span-5">
            <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
              Chassis-first hardware design
            </p>
            <h2 id="en-closeup-heading" className="mt-2 text-2xl font-semibold tracking-tight text-[#11161C] sm:text-3xl">
              One sealed module covers 4 wheels with zero hub batteries
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-[#3F4B5B] sm:text-base">
              Moving all processing and wireless radio hardware onto the protected chassis frame eliminates fragile wheel-mounted batteries while keeping trailer swaps completely hands-free.
            </p>
            <div className="mt-6">
              <Link
                href="/en/how-it-works/"
                className="pressable inline-flex min-h-12 items-center gap-2 rounded-xl bg-[#11161C] ps-5 pe-4 text-sm font-semibold text-white hover:bg-[#1E293B]"
              >
                <span>Explore architecture in detail</span>
                <ArrowRightIcon size={16} />
              </Link>
            </div>
          </div>
        </div>
      </section>

      <section aria-labelledby="en-kit-heading" className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
        <h2 id="en-kit-heading" className="mb-5 text-2xl font-semibold tracking-tight text-[#11161C]">
          Core hardware blocks
        </h2>
        <KitVisuals locale="en" />
      </section>

      <section className="mx-auto max-w-6xl px-4 pt-8 sm:px-6 lg:px-8">
        <div className="surface-obsidian rounded-[24px] p-7 text-white sm:p-10">
          <h2 className="text-2xl font-semibold tracking-tight text-white sm:text-3xl">
            Talk directly to the TechBIT engineering team
          </h2>
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-slate-300 sm:text-base">
            Share your tractor/trailer ratio and axle layout with {CONTACTS.contactPersonEn} in Lviv, Ukraine — we will prepare a clear hardware specification and commercial quote on request.
          </p>
          <div className="mt-6">
            <ContactActions locale="en" dark />
          </div>
        </div>
      </section>
    </>
  );
}
