import type { Locale, TeamMember } from '@/lib/site-config';

export function TeamCard({ member, locale }: { member: TeamMember; locale: Locale }) {
  const isUk = locale === 'uk';
  const name = isUk ? member.nameUk : member.nameEn;
  const role = isUk ? member.roleUk : member.roleEn;
  const bio = isUk ? member.bioUk : member.bioEn;

  return (
    <article className="surface-card flex flex-col rounded-2xl p-6">
      <div>
        <div className="flex items-center gap-4">
          <div
            aria-hidden="true"
            className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-ink text-base font-semibold tracking-wide text-white ring-1 ring-ink/10"
          >
            {member.initials}
          </div>
          <div>
            <h3 className="text-lg font-semibold tracking-tight text-ink">{name}</h3>
            <p className="mt-0.5 text-sm font-semibold text-accent-text">{role}</p>
          </div>
        </div>
        <p className="mt-4 text-sm leading-relaxed text-ink-secondary">{bio}</p>
      </div>
    </article>
  );
}
