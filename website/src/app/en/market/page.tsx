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
    'Verified industry benchmarks behind WheelGuard: wheel-end fire share (TT Club 2021), hub repair costs in Ukraine, daily truck downtime (TMC/FleetNet America), and marginal operating costs (ATRI).',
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
        <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
          Verified Industry Evidence
        </p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-[#11161C] sm:text-4xl">
          The real cost of wheel, brake, and bearing failures in heavy trucking
        </h1>
        <p className="mt-4 text-base leading-relaxed text-[#3F4B5B] sm:text-lg">
          Wheel-end thermal anomalies remain one of the highest-severity operational blind spots in commercial road freight. Every benchmark below cites its original source, year, and geography.
        </p>
      </header>

      <section aria-labelledby="benchmarks-table-heading" className="mt-10">
        <h2 id="benchmarks-table-heading" className="mb-4 text-xl font-semibold text-[#11161C]">
          Verified risk and downtime benchmarks
        </h2>
        <div className="surface-card overflow-hidden rounded-2xl">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[660px] border-collapse text-left text-sm">
              <caption className="sr-only">
                Verified benchmarks for commercial truck wheel fires, roadside repair, downtime, and marginal operating cost
              </caption>
              <thead>
                <tr className="border-b border-[#11161C]/10 bg-[#F1F4F8] text-xs font-semibold uppercase tracking-wide text-[#3F4B5B]">
                  <th scope="col" className="px-5 py-4">Metric</th>
                  <th scope="col" className="px-5 py-4">Verified Figure</th>
                  <th scope="col" className="px-5 py-4">Source, Year & Geography</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#11161C]/8">
                <tr>
                  <th scope="row" className="px-5 py-4 font-semibold text-[#11161C]">
                    Share of truck & trailer fires originating in wheel/brake areas
                  </th>
                  <td className="tabular-nums px-5 py-4 font-semibold text-[#B84309]">
                    {VERIFIED_STATS.ttClubFireShare.value}
                  </td>
                  <td className="px-5 py-4 text-[#3F4B5B]">{VERIFIED_STATS.ttClubFireShare.sourceEn}</td>
                </tr>
                <tr>
                  <th scope="row" className="px-5 py-4 font-semibold text-[#11161C]">
                    Direct roadside hub repair (non-fire scenario)
                  </th>
                  <td className="tabular-nums px-5 py-4 font-semibold text-[#11161C]">
                    {VERIFIED_STATS.ukraineBreakdownCost.valueEn}
                  </td>
                  <td className="px-5 py-4 text-[#3F4B5B]">{VERIFIED_STATS.ukraineBreakdownCost.sourceEn}</td>
                </tr>
                <tr>
                  <th scope="row" className="px-5 py-4 font-semibold text-[#11161C]">
                    Direct unplanned commercial truck downtime
                  </th>
                  <td className="tabular-nums px-5 py-4 font-semibold text-[#11161C]">
                    {VERIFIED_STATS.downtimeDaily.valueEn}
                  </td>
                  <td className="px-5 py-4 text-[#3F4B5B]">{VERIFIED_STATS.downtimeDaily.sourceEn}</td>
                </tr>
                <tr>
                  <th scope="row" className="px-5 py-4 font-semibold text-[#11161C]">
                    Average marginal trucking operating cost
                  </th>
                  <td className="tabular-nums px-5 py-4 font-semibold text-[#11161C]">
                    {VERIFIED_STATS.atriMarginalCost.valueEn}
                  </td>
                  <td className="px-5 py-4 text-[#3F4B5B]">{VERIFIED_STATS.atriMarginalCost.sourceEn}</td>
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
            body: 'Fleets that swap semi-trailers across tractors cannot rely on extra umbilical cables or manual sensor re-learning. WheelGuard pairs equipped trailers automatically over wireless.',
          },
          {
            title: 'Cross-border & mountain routes',
            body: 'Long mountain descents trigger false alarms on naive fixed-threshold sensors. Axle-pair differential monitoring separates symmetric braking heat from a single-wheel fault.',
          },
          {
            title: 'Lean maintenance economics',
            body: 'One frame module per 4 wheels and a single SIM card in the cab keep both hardware count and recurring cellular overhead low across tractor-trailer fleets.',
          },
        ].map((card) => (
          <article key={card.title} className="surface-card rounded-2xl p-6">
            <h2 className="text-base font-semibold text-[#11161C]">{card.title}</h2>
            <p className="mt-2 text-sm leading-relaxed text-[#3F4B5B]">{card.body}</p>
          </article>
        ))}
      </section>

      <section className="mt-12 surface-card rounded-[20px] p-6 sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-xl font-semibold text-[#11161C]">
              Interested in fleet deployment or regional partnership?
            </h2>
            <p className="mt-1 text-sm text-[#3F4B5B]">
              Speak directly with the engineering founders in Lviv, Ukraine.
            </p>
          </div>
          <Link
            href="/en/how-it-works/"
            className="pressable inline-flex min-h-11 shrink-0 items-center gap-2 rounded-xl bg-white ps-4 pe-3.5 text-sm font-semibold text-[#11161C] ring-1 ring-[#11161C]/12 hover:bg-[#F1F4F8]"
          >
            <span>See architecture</span>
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
