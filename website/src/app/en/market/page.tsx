import Link from 'next/link';
import { VERIFIED_STATS } from '@/lib/site-config';
import { buildBreadcrumbJsonLd, buildPageMetadata } from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildPageMetadata({
  locale: 'en',
  path: '/en/market/',
  title: 'Market & Risk Context — Wheel-End Failures in Commercial Fleets',
  description:
    'Verified industry benchmarks behind WheelGuard: wheel-end fire share (TT Club 2024), hub repair costs in Ukraine, daily truck downtime (TMC/FleetNet America), and marginal operating costs (ATRI).',
});

export default function EnMarketPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={buildBreadcrumbJsonLd([
          { name: 'Home', path: '/en/' },
          { name: 'Market & Risk', path: '/en/market/' },
        ])}
      />

      <Breadcrumbs items={[{ name: 'Home', href: '/en/' }, { name: 'Market & Risk' }]} />

      <header className="max-w-3xl">
        <h1 className="ds-display text-[2rem] text-ink sm:text-[2.75rem]">
          The real cost of wheel, brake, and bearing failures in heavy trucking
        </h1>
        <p className="mt-4 text-base leading-relaxed text-ink-secondary sm:text-lg">
          Wheel-end thermal anomalies remain one of the highest-severity operational blind spots in commercial road freight. Every benchmark below cites its original source, year, and geography.
        </p>
      </header>

      <section aria-labelledby="benchmarks-table-heading" className="mt-10">
        <h2 id="benchmarks-table-heading" className="mb-4 text-xl font-semibold text-ink">
          Verified risk and downtime benchmarks
        </h2>
        <div className="surface-card overflow-hidden rounded-2xl">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[660px] border-collapse text-left text-sm">
              <caption className="sr-only">
                Verified benchmarks for commercial truck wheel fires, roadside repair, downtime, and marginal operating cost
              </caption>
              <thead>
                <tr className="border-b border-ink/10 bg-surface-subtle text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                  <th scope="col" className="px-5 py-4">Metric</th>
                  <th scope="col" className="px-5 py-4">Verified Figure</th>
                  <th scope="col" className="px-5 py-4">Source, Year & Geography</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink/8">
                <tr>
                  <th scope="row" className="px-5 py-4 font-semibold text-ink">
                    Share of truck & trailer fires originating in wheel/brake areas
                  </th>
                  <td className="tabular-nums px-5 py-4 font-semibold text-accent-text">
                    {VERIFIED_STATS.ttClubFireShare.value}
                  </td>
                  <td className="px-5 py-4 text-ink-secondary">{VERIFIED_STATS.ttClubFireShare.sourceEn}</td>
                </tr>
                <tr>
                  <th scope="row" className="px-5 py-4 font-semibold text-ink">
                    Direct roadside hub repair (non-fire scenario)
                  </th>
                  <td className="tabular-nums px-5 py-4 font-semibold text-ink">
                    {VERIFIED_STATS.ukraineBreakdownCost.valueEn}
                  </td>
                  <td className="px-5 py-4 text-ink-secondary">{VERIFIED_STATS.ukraineBreakdownCost.sourceEn}</td>
                </tr>
                <tr>
                  <th scope="row" className="px-5 py-4 font-semibold text-ink">
                    Direct unplanned commercial truck downtime
                  </th>
                  <td className="tabular-nums px-5 py-4 font-semibold text-ink">
                    {VERIFIED_STATS.downtimeDaily.valueEn}
                  </td>
                  <td className="px-5 py-4 text-ink-secondary">{VERIFIED_STATS.downtimeDaily.sourceEn}</td>
                </tr>
                <tr>
                  <th scope="row" className="px-5 py-4 font-semibold text-ink">
                    Average marginal trucking operating cost
                  </th>
                  <td className="tabular-nums px-5 py-4 font-semibold text-ink">
                    {VERIFIED_STATS.atriMarginalCost.valueEn}
                  </td>
                  <td className="px-5 py-4 text-ink-secondary">{VERIFIED_STATS.atriMarginalCost.sourceEn}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section aria-labelledby="fit-heading" className="mt-12 grid gap-4 md:grid-cols-3">
        {[
          {
            title: 'Mixed tractor-to-trailer fleets',
            body: 'Fleets that swap semi-trailers across tractors cannot rely on extra umbilical cables or manual re-learning. WheelGuard connects equipped trailers automatically after coupling.',
          },
          {
            title: 'Cross-border & mountain routes',
            body: 'Long mountain descents trigger nuisance warnings on simple fixed-threshold sensors. WheelGuard’s proprietary detection algorithm filters out normal braking heat while flagging real wheel-end faults.',
          },
          {
            title: 'Lean fleet economics',
            body: 'Zero wheel batteries to replace and a single SIM card in the cab keep both workshop maintenance and recurring connectivity overhead low across tractor-trailer fleets.',
          },
        ].map((card) => (
          <article key={card.title} className="surface-card rounded-2xl p-6">
            <h2 className="text-base font-semibold text-ink">{card.title}</h2>
            <p className="mt-2 text-sm leading-relaxed text-ink-secondary">{card.body}</p>
          </article>
        ))}
      </section>

      <section className="mt-12 surface-card rounded-none p-6 sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-xl font-semibold text-ink">
              Interested in fleet deployment or regional partnership?
            </h2>
            <p className="mt-1 text-sm text-ink-secondary">
              Speak directly with the founding team in Lviv, Ukraine.
            </p>
          </div>
          <Link
            href="/en/how-it-works/"
            className="pressable inline-flex min-h-11 shrink-0 items-center gap-2 rounded-xl bg-white ps-4 pe-3.5 text-sm font-semibold text-ink ring-1 ring-ink/12 hover:bg-surface-subtle"
          >
            <span>How it works</span>
            <ArrowRightIcon size={15} />
          </Link>
        </div>
        <div className="mt-5">
          <ContactActions locale="en" />
        </div>
      </section>
    </div>
  );
}
