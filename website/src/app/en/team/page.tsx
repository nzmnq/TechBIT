import { buildMetadata, getBreadcrumbJsonLd, getTeamPersonsJsonLd } from '@/lib/seo';
import { SITE_CONFIG, TEAM_MEMBERS } from '@/lib/site-config';
import { JsonLd } from '@/components/JsonLd';
import { Breadcrumbs } from '@/components/Breadcrumbs';
import { TeamCard } from '@/components/TeamCard';
import { ContactActions } from '@/components/ContactActions';
import { MapPinIcon } from '@/components/Icons';

export const metadata = buildMetadata({
  locale: 'en',
  path: '/en/team/',
  title: `Team — ${SITE_CONFIG.teamName} (${SITE_CONFIG.productName.en})`,
  description:
    'The engineering team behind Osovyk by TechBIT in Lviv, Ukraine: Nazarii Doskochynskyi, Taras Nedoviz, and Matvii Ivkov.',
});

const BREADCRUMBS = [
  { name: 'Home', path: '/en/' },
  { name: 'Team', path: '/en/team/' },
];

export default function TeamEnPage() {
  const personsJsonLd = getTeamPersonsJsonLd('en');

  return (
    <>
      <JsonLd data={getBreadcrumbJsonLd(BREADCRUMBS)} />
      {personsJsonLd.map((person) => (
        <JsonLd key={person.name} data={person} />
      ))}

      <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 sm:py-14">
        <Breadcrumbs items={BREADCRUMBS} locale="en" />

        <header className="max-w-3xl">
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#c2410c]">
            <MapPinIcon className="h-4 w-4 shrink-0" />
            <span>{SITE_CONFIG.teamName} · {SITE_CONFIG.city.en}</span>
          </div>
          <h1 className="mt-2 text-3xl font-semibold leading-tight tracking-tight text-[#141920] sm:text-4xl">
            The people building {SITE_CONFIG.productName.en}
          </h1>
          <p className="mt-4 text-lg leading-relaxed text-[#475261]">
            TechBIT is a three-person engineering team in Lviv, Ukraine covering hardware electronics, wireless signal processing, and mechanical enclosures for commercial transport.
          </p>
        </header>

        <section aria-label="Team members" className="mt-10 grid gap-6 md:grid-cols-3">
          {TEAM_MEMBERS.map((member) => (
            <TeamCard key={member.id} member={member} locale="en" />
          ))}
        </section>

        <section className="mt-12 rounded-2xl bg-[#11161d] p-6 text-white sm:p-8">
          <h2 className="text-xl font-semibold text-white">Connect directly with the team</h2>
          <p className="mt-2 max-w-2xl text-[15px] text-[#cbd5e1]">
            Primary contact: {SITE_CONFIG.contact.personName.en} ({SITE_CONFIG.city.en}).
          </p>
          <div className="mt-5">
            <ContactActions locale="en" placement="en_team" tone="dark" />
          </div>
        </section>
      </div>
    </>
  );
}
