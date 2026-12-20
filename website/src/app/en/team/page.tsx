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
  title: 'TechBIT Engineering Team — Lviv, Ukraine',
  description:
    'Meet the TechBIT engineering team behind WheelGuard in Lviv, Ukraine: Nazarii Doskochynskyi, Taras Nedoviz, and Matvii Ivkov.',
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
        <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#B84309]">
          TechBIT • Lviv, Ukraine
        </p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight text-[#11161C] sm:text-4xl">
          The engineers building WheelGuard
        </h1>
        <p className="mt-4 text-base leading-relaxed text-[#3F4B5B] sm:text-lg">
          <strong className="font-semibold text-[#11161C]">TechBIT</strong> is an engineering team based in Lviv, Ukraine. We design the hardware modules, axle-pair diagnostic logic, wireless tractor–trailer pairing, and cab display interface end to end.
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

      <section className="mt-12 surface-card rounded-[20px] p-6 sm:p-8">
        <h2 className="text-xl font-semibold text-[#11161C]">Direct engineering dialogue</h2>
        <p className="mt-2 text-sm text-[#3F4B5B]">
          Reach out directly to review technical requirements, axle layouts, or fleet rollouts.
        </p>
        <div className="mt-5">
          <ContactActions locale="en" />
        </div>
      </section>
    </div>
  );
}
