import Link from 'next/link';
import {
  buildBreadcrumbJsonLd,
  buildPageMetadata,
  buildProductJsonLd,
  buildVideoObjectJsonLd,
} from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { WheelGuardSchematic } from '@/components/WheelGuardSchematic';
import { RenderShowcase } from '@/components/RenderShowcase';
import { KitVisuals } from '@/components/KitVisuals';
import { ComparisonTable } from '@/components/ComparisonTable';
import { ContactActions } from '@/components/ContactActions';

export const metadata = buildPageMetadata({
  locale: 'en',
  path: '/en/how-it-works/',
  title: 'How WheelGuard Works — Architecture & Diagnostics',
  description:
    'Engineering overview of WheelGuard: 1 frame module per 4 wheels, axle-pair temperature and vibration asymmetry detection, automatic wireless trailer recognition, and 3.5-inch cab display.',
});

export default function EnHowItWorksPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={[
          buildBreadcrumbJsonLd([
            { name: 'Home', path: '/en/' },
            { name: 'How it works', path: '/en/how-it-works/' },
          ]),
          buildProductJsonLd('en'),
          buildVideoObjectJsonLd('truckZoom', 'en', '/en/how-it-works/'),
        ]}
      />

      <Breadcrumbs items={[{ name: 'Home', href: '/en/' }, { name: 'How it works' }]} />

      <header className="max-w-3xl">
        <h1 className="ds-display text-[2rem] text-ink sm:text-[2.75rem]">
          How WheelGuard monitors heavy truck and semi-trailer wheel ends
        </h1>
        <p className="mt-4 max-w-[64ch] text-base leading-relaxed text-ink-secondary sm:text-lg">
          <strong className="font-semibold text-ink">WheelGuard</strong> combines chassis-mounted 4-wheel modules, axle-pair temperature and vibration comparison, automatic wireless trailer pairing, and a dedicated 3.5-inch cab display unit with a single SIM + GNSS channel.
        </p>
      </header>

      <section aria-labelledby="en-schema-title" className="mt-10">
        <h2 id="en-schema-title" className="mb-4 text-2xl font-semibold tracking-tight text-ink">
          Interactive rig schematic & alert scenarios
        </h2>
        <WheelGuardSchematic locale="en" />
      </section>

      <section aria-labelledby="en-module-title" className="mt-14 grid items-center gap-8 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <RenderShowcase
            variant="truckZoom"
            locale="en"
            caption="Sealed 4-channel module bolted to the chassis frame, running armored sensor leads to four wheel hubs with zero hub batteries."
          />
        </div>
        <div className="lg:col-span-5">
          <h2 id="en-module-title" className="text-2xl font-semibold tracking-tight text-ink">
            Wired to the frame, wireless to the cab
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-ink-secondary sm:text-base">
            Wheel hubs endure continuous vibration, road salt, water spray, and extreme thermal swings. Putting coin-cell batteries on rotating hubs creates ongoing maintenance liabilities.
          </p>
          <p className="mt-3 text-sm leading-relaxed text-ink-secondary sm:text-base">
            WheelGuard runs armored sensor lines from 4 hubs into a single sealed 24V frame module, while keeping tractor-to-trailer communication completely wireless so trailers can be swapped freely without extra umbilical cables.
          </p>
        </div>
      </section>

      <section aria-labelledby="en-blocks-title" className="mt-14">
        <h2 id="en-blocks-title" className="mb-5 text-2xl font-semibold tracking-tight text-ink">
          Hardware architecture blocks
        </h2>
        <KitVisuals locale="en" />
      </section>

      <section aria-labelledby="en-compare-title" className="mt-14">
        <h2 id="en-compare-title" className="mb-4 text-2xl font-semibold tracking-tight text-ink">
          How WheelGuard compares to manual checks, tire TPMS, and lug caps
        </h2>
        <ComparisonTable locale="en" />
      </section>

      <section className="mt-12 surface-card rounded-none p-6 sm:p-8">
        <h2 className="text-xl font-semibold text-ink">
          Need a layout for your fleet’s axle configuration?
        </h2>
        <p className="mt-2 text-sm text-ink-secondary">
          Review the{' '}
          <Link href="/en/market/" className="font-semibold text-accent-text underline">
            verified industry risk data
          </Link>{' '}
          or talk directly with our engineers in Lviv.
        </p>
        <div className="mt-5">
          <ContactActions locale="en" />
        </div>
      </section>
    </div>
  );
}
