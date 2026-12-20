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
  title: 'How WheelGuard Works — Fleet Overview & Benefits',
  description:
    'How WheelGuard monitors heavy truck and semi-trailer wheel ends in operation: false-alarm filtering on descents, zero hub batteries, automatic trailer recognition, and 3.5-inch cab display.',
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
          <strong className="font-semibold text-ink">WheelGuard</strong> runs continuously on every trip. Its proprietary detection algorithm filters out normal road and descent braking loads while flagging genuine caliper, hub, or bearing faults early — on the driver’s 3.5-inch cab display and in fleet dispatch alerts.
        </p>
      </header>

      <section aria-labelledby="en-schema-title" className="mt-10">
        <h2 id="en-schema-title" className="mb-4 text-2xl font-semibold tracking-tight text-ink">
          Interactive road scenarios
        </h2>
        <WheelGuardSchematic locale="en" />
      </section>

      <section aria-labelledby="en-module-title" className="mt-14 grid items-center gap-8 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <RenderShowcase
            variant="truckZoom"
            locale="en"
            caption="Sealed chassis-mounted WheelGuard unit powered from standard 24V vehicle power with zero wheel batteries."
          />
        </div>
        <div className="lg:col-span-5">
          <h2 id="en-module-title" className="text-2xl font-semibold tracking-tight text-ink">
            Low-maintenance reliability for fleets and workshops
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-ink-secondary sm:text-base">
            Commercial wheel hubs endure vibration, road salt, water spray, and extreme winter cold. Battery-powered wheel sensors require recurring replacements and frequently get damaged during tire changes.
          </p>
          <p className="mt-3 text-sm leading-relaxed text-ink-secondary sm:text-base">
            WheelGuard runs on standard 24V vehicle power with sealed onboard units, while tractor-to-trailer communication works automatically over wireless so drivers never plug an extra cable or manually re-pair swapped trailers.
          </p>
        </div>
      </section>

      <section aria-labelledby="en-blocks-title" className="mt-14">
        <h2 id="en-blocks-title" className="mb-5 text-2xl font-semibold tracking-tight text-ink">
          Key elements of the solution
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
          Need a configuration tailored to your fleet?
        </h2>
        <p className="mt-2 text-sm text-ink-secondary">
          Review the{' '}
          <Link href="/en/market/" className="font-semibold text-accent-text underline">
            verified industry risk data
          </Link>{' '}
          or reach out directly to our team in Lviv.
        </p>
        <div className="mt-5">
          <ContactActions locale="en" />
        </div>
      </section>
    </div>
  );
}
