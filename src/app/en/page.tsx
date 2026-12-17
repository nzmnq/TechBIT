import Link from 'next/link';
import { buildMetadata, getProductJsonLd } from '@/lib/seo';
import { SITE_CONFIG, TEAM_MEMBERS } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { ContactActions } from '@/components/ContactActions';
import { TruckSchematicSvg } from '@/components/TruckSchematicSvg';
import { TeamCard } from '@/components/TeamCard';
import { ArrowRightIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'en',
  path: '/en/',
  title: `${SITE_CONFIG.productName.en} — wheel and brake monitoring system by TechBIT`,
  description: SITE_CONFIG.canonicalDescription.en,
});

export default function EnHomePage() {
  return (
    <>
      <JsonLd data={getProductJsonLd('en')} />

      <section className="border-b border-[#e2dfd7] bg-white">
        <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6 sm:py-16 lg:py-20">
          <div className="max-w-3xl">
            <p className="inline-flex items-center gap-2 rounded-full border border-[#fed7aa] bg-[#fff2eb] px-3.5 py-1 text-xs font-semibold uppercase tracking-wide text-[#9a3412]">
              {SITE_CONFIG.tagline.en} · 1 Module = 4 Wheels · 12/24V
            </p>

            <h1 className="mt-5 text-3xl font-semibold leading-[1.16] tracking-tight text-[#141920] sm:text-4xl lg:text-[44px]">
              Wheel and brake overheating alerts for commercial trucks and semi-trailers
            </h1>

            <p className="mt-5 text-lg leading-relaxed text-[#2d3642] sm:text-[19px]">
              {SITE_CONFIG.canonicalDescription.en} Only three units per tractor-trailer rig: one identical 4-wheel frame module on the tractor, one on the semi-trailer, and a compact 3.5-inch dashboard unit with a single SIM for the entire rig.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link
                href="/en/how-it-works/"
                className="btn-press inline-flex min-h-[46px] items-center justify-center gap-2 rounded-lg bg-[#c2410c] px-5 py-2.5 text-[15px] font-semibold text-white hover:bg-[#9a3412]"
              >
                <span>How it works</span>
                <ArrowRightIcon className="h-4 w-4 shrink-0" />
              </Link>
              <Link
                href="/en/market/"
                className="btn-press inline-flex min-h-[46px] items-center justify-center rounded-lg border border-[#c8c3b8] bg-white px-5 py-2.5 text-[15px] font-semibold text-[#141920] hover:bg-[#f0eee8]"
              >
                Problem &amp; market
              </Link>
              <Link
                href="/en/contact/"
                className="btn-press inline-flex min-h-[46px] items-center justify-center rounded-lg border border-[#c8c3b8] bg-white px-5 py-2.5 text-[15px] font-semibold text-[#141920] hover:bg-[#f0eee8]"
              >
                Contact team
              </Link>
            </div>
          </div>

          <div className="mt-10 grid gap-4 border-t border-[#ece9e1] pt-8 sm:grid-cols-3">
            <div className="rounded-xl bg-[#f8f7f4] p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#9a3412]">
                Safety risk
              </p>
              <p className="mt-1 text-2xl font-semibold text-[#141920]">~60% of fires</p>
              <p className="mt-1 text-sm text-[#475261]">
                Start in the wheel and brake area (TT Club, international logistics claims data, 2021).
              </p>
            </div>
            <div className="rounded-xl bg-[#f8f7f4] p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#9a3412]">
                Direct wheel-end repair
              </p>
              <p className="mt-1 text-2xl font-semibold text-[#141920]">From $800 / event</p>
              <p className="mt-1 text-sm text-[#475261]">
                Hub replacement (~$500) plus labor (from $300), before downtime (Ukrainian fleet operator interviews).
              </p>
            </div>
            <div className="rounded-xl bg-[#f8f7f4] p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#9a3412]">
                Consolidated architecture
              </p>
              <p className="mt-1 text-2xl font-semibold text-[#141920]">3 units · 8 wheels</p>
              <p className="mt-1 text-sm text-[#475261]">
                One 4-wheel frame module per vehicle, autonomous onboard logging, direct wireless link to one cab display.
              </p>
            </div>
          </div>
        </div>
      </section>

      <section aria-labelledby="en-overview-heading" className="mx-auto max-w-6xl px-4 py-14 sm:px-6 sm:py-16">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div className="max-w-2xl">
            <h2
              id="en-overview-heading"
              className="text-2xl font-semibold tracking-tight text-[#141920] sm:text-3xl"
            >
              Simpler hardware built for real haulage fleets
            </h2>
            <p className="mt-2.5 text-base text-[#475261]">
              One sealed module mounted on the frame monitors four wheels (two pairs) via ruggedized wheel-end sensors—eliminating inter-axle wiring buses, separate trailer bridges, and multiple SIM cards.
            </p>
          </div>
          <Link
            href="/en/how-it-works/"
            className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
          >
            <span>System principle</span>
            <ArrowRightIcon className="h-4 w-4 shrink-0" />
          </Link>
        </div>

        <div className="mt-8">
          <TruckSchematicSvg
            locale="en"
            caption="Base rig schematic: one 4-wheel frame module on the tractor, one on the semi-trailer, direct wireless link, and one 3.5-inch dashboard unit in the cab."
          />
        </div>
      </section>

      <section aria-labelledby="en-team-heading" className="border-t border-[#e2dfd7] bg-white py-14 sm:py-16">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
            <div className="max-w-2xl">
              <h2
                id="en-team-heading"
                className="text-2xl font-semibold tracking-tight text-[#141920] sm:text-3xl"
              >
                Engineering team based in Lviv, Ukraine
              </h2>
              <p className="mt-2 text-base text-[#475261]">
                {SITE_CONFIG.teamName} designs the four-wheel frame modules, the in-cab display unit, comparison algorithms, and enclosures in-house.
              </p>
            </div>
            <Link
              href="/en/team/"
              className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#c2410c] hover:text-[#9a3412]"
            >
              <span>Meet the team</span>
              <ArrowRightIcon className="h-4 w-4 shrink-0" />
            </Link>
          </div>

          <div className="mt-8 grid gap-5 md:grid-cols-3">
            {TEAM_MEMBERS.map((member) => (
              <TeamCard key={member.id} member={member} locale="en" />
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 pt-14 sm:px-6">
        <div className="rounded-2xl bg-[#11161d] p-7 text-white sm:p-10">
          <h2 className="text-2xl font-semibold text-white">Direct contact</h2>
          <p className="mt-2.5 max-w-2xl text-base text-[#cbd5e1]">
            For fleet inquiries, grant committees, mentors, or investment discussions, reach{' '}
            <strong className="font-semibold text-white">{SITE_CONFIG.contact.personName.en}</strong> directly via phone, email, or messaging. Price on request.
          </p>
          <div className="mt-6">
            <ContactActions locale="en" placement="en_home_bottom" tone="dark" />
          </div>
        </div>
      </section>
    </>
  );
}
