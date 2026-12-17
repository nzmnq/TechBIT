import Link from 'next/link';
import { buildMetadata, getBreadcrumbJsonLd } from '@/lib/seo';
import { SITE_CONFIG } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'en',
  path: '/en/market/',
  title: `Problem & Market — ${SITE_CONFIG.productName.en} by TechBIT`,
  description:
    'Why unmonitored trailer wheel ends cause expensive breakdowns and fires, supported by TT Club, TMC/FleetNet America, ATRI, and Ukrainian carrier field data.',
});

const BREADCRUMBS = [
  { name: 'Home', path: '/en/' },
  { name: 'Problem & market', path: '/en/market/' },
];

export default function MarketEnPage() {
  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />

      <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="en" />

        <header className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            Problem &amp; Market
          </p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            The blind spot on commercial semi-trailers
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            Modern tractors monitor engine temperature, oil pressure, and air systems, yet the wheel ends on the semi-trailer behind the driver remain largely unmonitored while moving.
          </p>
        </header>

        <section aria-labelledby="market-problem-heading" className="mt-10 grid gap-5 md:grid-cols-2">
          <div className="surface-card rounded-2xl p-6">
            <h2 id="market-problem-heading" className="text-lg font-semibold text-[#141920]">
              Why drivers miss trailer wheel overheating
            </h2>
            <p className="mt-2.5 text-[15px] leading-relaxed text-[#475261]">
              A heavy-duty tractor easily overcomes the drag of a single sticking brake caliper on a three-axle semi-trailer. Without a cab alert, drivers discover an overheating hub only at a rest stop—or once brake discs crack, grease boils out, and wheel bearings seize.
            </p>
            <p className="mt-3 text-[15px] leading-relaxed text-[#475261]">
              During an anonymized visit to a regional fleet garage, an overheating trailer wheel was caught only after parking, while three cracked brake discs from earlier trips were already sitting on the shop floor.
            </p>
          </div>

          <div className="surface-card rounded-2xl p-6">
            <h2 className="text-lg font-semibold text-[#141920]">
              Why existing methods leave a gap
            </h2>
            <p className="mt-2.5 text-[15px] leading-relaxed text-[#475261]">
              Checking hubs by hand or with a handheld infrared pyrometer works only while parked and depends entirely on driver habits. Standard commercial tire pressure sensors measure internal tire air pressure and air temperature inside the tire chamber rather than direct hub temperature or bearing vibration, so brake heat registers indirectly and with delay.
            </p>
          </div>
        </section>

        <section aria-labelledby="market-numbers-heading" className="mt-10">
          <h2 id="market-numbers-heading" className="text-2xl font-semibold text-[#141920]">
            Verified cost and safety benchmarks
          </h2>
          <p className="mt-2 text-sm text-[#5d6878]">
            Most published trucking downtime benchmarks originate in the United States; Ukrainian repair costs below reflect direct interviews with local fleet owners.
          </p>

          <div className="mt-5 overflow-x-auto rounded-2xl border border-[#e2dfd7] bg-white">
            <table className="w-full min-w-[640px] border-collapse text-left text-[15px]">
              <caption className="border-b border-[#e2dfd7] bg-[#f8f7f4] px-5 py-3 text-left text-sm font-semibold text-[#475261]">
                Key wheel-end fire risk, repair cost, and downtime figures with sources
              </caption>
              <thead>
                <tr className="border-b border-[#e2dfd7] bg-[#f0eee8] text-sm font-semibold text-[#141920]">
                  <th scope="col" className="px-4 py-3">Metric</th>
                  <th scope="col" className="px-4 py-3">Figure</th>
                  <th scope="col" className="px-4 py-3">Source, year &amp; geography</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e2dfd7] text-[#2d3642]">
                <tr>
                  <th scope="row" className="px-4 py-3.5 font-semibold text-[#141920]">
                    Share of truck &amp; trailer fires starting in wheel/brake area
                  </th>
                  <td className="px-4 py-3.5 font-semibold text-[#9a3412]">~60%</td>
                  <td className="px-4 py-3.5">
                    TT Club (<em>TT Talk</em> claims analysis, 2021, international logistics data)
                  </td>
                </tr>
                <tr>
                  <th scope="row" className="px-4 py-3.5 font-semibold text-[#141920]">
                    Single wheel-hub breakdown repair cost
                  </th>
                  <td className="px-4 py-3.5 font-semibold text-[#141920]">
                    From $800 (~$500 hub + from $300 labor)
                  </td>
                  <td className="px-4 py-3.5">
                    TechBIT interviews with commercial fleet owners (2026, Ukraine)
                  </td>
                </tr>
                <tr>
                  <th scope="row" className="px-4 py-3.5 font-semibold text-[#141920]">
                    Direct cost of unplanned truck downtime
                  </th>
                  <td className="px-4 py-3.5 font-semibold text-[#141920]">$448–$760 / day</td>
                  <td className="px-4 py-3.5">
                    TMC / FleetNet America vertical benchmarking program (since 2018, USA)
                  </td>
                </tr>
                <tr>
                  <th scope="row" className="px-4 py-3.5 font-semibold text-[#141920]">
                    Average marginal operating cost of a truck
                  </th>
                  <td className="px-4 py-3.5 font-semibold text-[#141920]">
                    $2.336 / mile ($1.854 non-fuel)
                  </td>
                  <td className="px-4 py-3.5">
                    ATRI <em>Operational Costs of Trucking</em> (2025 data published in 2026, USA)
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section aria-labelledby="market-segment-heading" className="mt-10 surface-card rounded-2xl p-6 sm:p-8">
          <h2 id="market-segment-heading" className="text-xl font-semibold text-[#141920]">
            Target customer segment
          </h2>
          <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#475261]">
            Our primary focus is small and mid-sized freight carriers operating 5–20 heavy trucks with semi-trailers—fleets where the owner is personally involved in maintenance, feels every unscheduled breakdown immediately in cash flow, and needs a cost-effective three-unit architecture (one 4-wheel module per vehicle plus a single USB-powered cab unit with one SIM) that handles frequent trailer swaps on 12/24V vehicles.
          </p>
          <div className="mt-4">
            <Link
              href="/en/team/"
              className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
            >
              <span>Meet the team behind {SITE_CONFIG.productName.en}</span>
              <ArrowRightIcon className="h-4 w-4 shrink-0" />
            </Link>
          </div>
        </section>

        <section className="mt-10 rounded-2xl bg-[#11161d] p-6 text-white sm:p-8">
          <h2 className="text-xl font-semibold text-white">Request a briefing or call</h2>
          <p className="mt-2 text-[15px] text-[#cbd5e1]">
            Contact {SITE_CONFIG.contact.personName.en} directly for product documentation or partnership discussions.
          </p>
          <div className="mt-5">
            <ContactActions locale="en" placement="en_market" tone="dark" />
          </div>
        </section>
      </div>
    </>
  );
}
