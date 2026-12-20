import { TEAM_MEMBERS } from '@/lib/site-config';
import {
  buildBreadcrumbJsonLd,
  buildPageMetadata,
  buildTeamPersonsJsonLd,
} from '@/lib/seo';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { JsonLd } from '@/components/JsonLd';
import { TeamCard } from '@/components/TeamCard';
import { ContactActions } from '@/components/ContactActions';

export const metadata = buildPageMetadata({
  locale: 'en',
  path: '/en/team/',
  title: 'TechBIT Team — WheelGuard in Lviv, Ukraine',
  description:
    'Meet the TechBIT team behind WheelGuard in Lviv, Ukraine: Nazarii Doskochynskyi, Taras Nedoviz, and Matvii Ivkov.',
});

export default function EnTeamPage() {
  return (
    <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <JsonLd
        data={[
          buildBreadcrumbJsonLd([
            { name: 'Home', path: '/en/' },
            { name: 'Team', path: '/en/team/' },
          ]),
          buildTeamPersonsJsonLd('en'),
        ]}
      />

      <Breadcrumbs items={[{ name: 'Home', href: '/en/' }, { name: 'Team' }]} />

      <header className="max-w-3xl">
        <h1 className="ds-display text-[2rem] text-ink sm:text-[2.75rem]">
          The team building WheelGuard
        </h1>
        <p className="mt-4 text-base leading-relaxed text-ink-secondary sm:text-lg">
          <strong className="font-semibold text-ink">TechBIT</strong> is a Ukrainian team based in Lviv. We design commercial-grade wheel-monitoring hardware, proprietary fault-detection algorithms, and driver-ready cab interfaces built for real European and Ukrainian freight corridors.
        </p>
      </header>

      <section aria-labelledby="en-founders-heading" className="mt-10">
        <h2 id="en-founders-heading" className="sr-only">
          TechBIT Founders
        </h2>
        <div className="grid gap-4 md:grid-cols-3">
          {TEAM_MEMBERS.map((member) => (
            <TeamCard key={member.id} member={member} locale="en" />
          ))}
        </div>
      </section>

      <section className="mt-12 surface-card rounded-none p-6 sm:p-8">
        <h2 className="text-xl font-semibold text-ink">Direct conversation with the team</h2>
        <p className="mt-2 text-sm text-ink-secondary">
          Reach out directly to discuss fleet requirements, axle layouts, or rollout timelines.
        </p>
        <div className="mt-5">
          <ContactActions locale="en" />
        </div>
      </section>
    </div>
  );
}
