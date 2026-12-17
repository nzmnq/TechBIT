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
  title: `How ${SITE_CONFIG.productName.en} works — 4-wheel frame module & in-cab display`,
  description:
    'Operating principle of Osovyk by TechBIT: one sealed frame module per vehicle monitoring four wheels (two pairs), direct wireless link, and a 3.5-inch dashboard unit with a single SIM.',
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
            Operating principle · 1 Module = 4 Wheels
          </p>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            How {SITE_CONFIG.productName.en} monitors wheels and brakes on trucks and trailers
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            {SITE_CONFIG.canonicalDescription.en} Instead of placing separate electronics boxes on every axle plus a bridge module on the trailer, the entire tractor-trailer combination runs on just three units.
          </p>
        </header>

        <div className="mt-8">
          <TruckSchematicSvg locale="en" />
        </div>

        <div className="mt-10 space-y-6">
          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-xl font-semibold text-[#141920]">
              1. One frame-mounted module handles four wheels (two pairs)
            </h2>
            <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#475261]">
              A single sealed module mounts on the vehicle chassis between two axles on 12/24V power, while ruggedized wheel-end sensors route directly to all four wheel hubs. The exact same module fits both the tractor (4 wheels) and the semi-trailer (4 wheels across two working axles, leaving lift axles unencumbered). Each module evaluates its own wheel pairs and writes continuous logs to an onboard memory card.
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-xl font-semibold text-[#141920]">
              2. Left-versus-right comparison within each wheel pair
            </h2>
            <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#475261]">
              Absolute wheel-end temperatures fluctuate with ambient weather, payload, and road grade. Because both sides of an axle share the same road and braking profile, comparing left against right is designed so prolonged symmetric braking on descents should not cause false alarms—while a single sticking caliper or failing hub bearing stands out clearly in both temperature and vibration.
            </p>
          </section>

          <section className="surface-card rounded-2xl p-6 sm:p-8">
            <h2 className="text-xl font-semibold text-[#141920]">
              3. Direct wireless link to a 3.5-inch dashboard unit (1 SIM per rig)
            </h2>
            <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#475261]">
              Both frame modules transmit wheel status and immediate alerts directly over a long-range wireless link to one compact dashboard unit powered by a standard 5V USB charger—zero extra cables across the hitch. The driver sees all eight wheels on a non-touch 3.5-inch screen, silences audio alerts with a physical push-knob, and selects the attached trailer when swapping trailers. One cellular SIM and location receiver inside the cab unit forward alerts, link-loss events, and coordinates to the fleet owner, queuing events automatically whenever coverage drops.
            </p>
          </section>

          <section className="surface-card rounded-2xl border-[#fed7aa] bg-[#fffaf6] p-6 sm:p-8">
            <h2 className="text-xl font-semibold text-[#9a3412]">
              Clear boundaries: what the system does not do
            </h2>
            <p className="mt-2.5 text-[15.5px] leading-relaxed text-[#2d3642]">
              {SITE_CONFIG.productName.en} measures wheel-end temperature and vibration and alerts the driver and owner. It does not replace scheduled brake and hub maintenance, does not measure tire air pressure, and does not intervene in braking controls. If an equipped trailer is pulled by a tractor without a cab display unit, events are logged locally to the trailer module’s memory card rather than sent online.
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
