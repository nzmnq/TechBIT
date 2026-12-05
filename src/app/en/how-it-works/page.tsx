import Link from 'next/link';
import { buildMetadata, getBreadcrumbJsonLd, getProductJsonLd } from '@/lib/seo';
import { SITE_CONFIG } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { TruckSchematicSvg } from '@/components/TruckSchematicSvg';
import { ContactActions } from '@/components/ContactActions';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'en',
  path: '/en/how-it-works/',
  title: `How ${SITE_CONFIG.productName.en} works — five-axle wheel & brake monitoring`,
  description:
    'Operating principle of Osovyk by TechBIT: axle-level temperature and vibration measurement, left-vs-right comparison, wireless trailer connection, and in-cab driver alerts.',
});

const BREADCRUMBS = [
  { name: 'Home', path: '/en/' },
  { name: 'How it works', path: '/en/how-it-works/' },
];

export default function HowItWorksEnPage() {
  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />
      <JsonLd data={getProductJsonLd('en')} />

      <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="en" />

        <header className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            Operating principle · 5 Axles
          </p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            How {SITE_CONFIG.productName.en} monitors wheels and brakes on trucks and trailers
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            {SITE_CONFIG.canonicalDescription.en}
          </p>
        </header>

        <div className="mt-8">
          <TruckSchematicSvg locale="en" />
        </div>

        <div className="mt-10 space-y-6">
          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-xl font-semibold text-[#141920]">
              1. Continuous temperature and vibration measurement on every axle
            </h2>
            <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#475261]">
              Each of the five axles (two on the tractor and three on the semi-trailer) carries a sealed sensing unit that tracks both left and right wheel ends while the vehicle is moving. Combining temperature with vibration captures both thermal drag from a sticking brake caliper and mechanical degradation in a wheel hub bearing.
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-xl font-semibold text-[#141920]">
              2. Left-versus-right comparison on the same axle
            </h2>
            <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#475261]">
              Absolute wheel-end temperatures shift with ambient weather, payload, and road grade. Because both sides of an axle experience the same driving conditions, comparing the left wheel to the right wheel is designed so prolonged symmetric braking on long descents should not trigger false alerts, while asymmetric heat or vibration on a single wheel end stands out clearly.
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-xl font-semibold text-[#141920]">
              3. Wireless trailer link and clear in-cab warning
            </h2>
            <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#475261]">
              Data from the three semi-trailer axles travels wirelessly to the cab display without extra jumper cables between tractor and trailer. When an anomaly is detected, the driver sees which exact axle and side requires inspection, and the event is logged for workshop review.
            </p>
          </section>

          <section className="surface-card rounded-2xl border-[#fed7aa] bg-[#fffaf6] p-6 sm:p-8">
            <h2 className="text-xl font-semibold text-[#9a3412]">
              Clear boundaries: what the system does not do
            </h2>
            <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#2d3642]">
              {SITE_CONFIG.productName.en} measures wheel-end temperature and vibration and alerts the driver. It does not replace scheduled brake and hub maintenance, does not measure tire air pressure, and does not intervene in braking controls. Stopping safely to inspect the wheel always remains the driver’s decision.
            </p>
          </section>
        </div>

        <div className="mt-10 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-[#e2dfd7] bg-white p-5">
          <p className="text-sm font-semibold text-[#141920]">
            Review the market problem, breakdown costs, and safety statistics.
          </p>
          <Link
            href="/en/market/"
            className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
          >
            <span>Problem &amp; market</span>
            <ArrowRightIcon className="h-4 w-4 shrink-0" />
          </Link>
        </div>

        <section className="mt-10 rounded-2xl bg-[#11161d] p-6 text-white sm:p-8">
          <h2 className="text-xl font-semibold text-white">Want to discuss technical details?</h2>
          <p className="mt-2 text-[15px] text-[#cbd5e1]">
            Reach {SITE_CONFIG.contact.personName.en} directly. Price on request.
          </p>
          <div className="mt-5">
            <ContactActions locale="en" placement="en_how_it_works" tone="dark" />
          </div>
        </section>
      </div>
    </>
  );
}
