import type { Locale, TeamMember } from '@/lib/site-config';
import { MailIcon } from './Icons';

export function TeamCard({ member, locale }: { member: TeamMember; locale: Locale }) {
  const isUk = locale === 'uk';
  const name = isUk ? member.nameUk : member.nameEn;
  const role = isUk ? member.roleUk : member.roleEn;
  const bio = isUk ? member.bioUk : member.bioEn;

  return (
    <article className="surface-card flex flex-col justify-between rounded-2xl p-6">
      <div>
        <div className="flex items-center gap-4">
          <div
            aria-hidden="true"
            className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-[#11161C] text-base font-semibold tracking-wide text-white ring-1 ring-[#11161C]/10"
          >
            {member.initials}
          </div>
          <div>
            <h3 className="text-lg font-semibold tracking-tight text-[#11161C]">{name}</h3>
            <p className="mt-0.5 text-sm font-semibold text-[#B84309]">{role}</p>
          </div>
        </div>
        <p className="mt-4 text-sm leading-relaxed text-[#3F4B5B]">{bio}</p>
      </div>

      <div className="mt-5 border-t border-[#11161C]/8 pt-4">
        <a
          href={`mailto:${member.email}`}
          className="inline-flex items-center gap-2 text-sm font-semibold text-[#11161C] hover:text-[#B84309]"
        >
          <MailIcon size={15} />
          <span>{member.email}</span>
        </a>
      </div>
    </article>
  );
}
