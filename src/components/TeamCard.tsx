import Image from 'next/image';
import type { Locale, TeamMember } from '@/lib/site-config';

interface TeamCardProps {
  member: TeamMember;
  locale: Locale;
  compact?: boolean;
}

export function TeamCard({ member, locale, compact = false }: TeamCardProps) {
  return (
    <article className="surface-card flex flex-col rounded-2xl p-5">
      <div className="flex items-center gap-4">
        {member.photoSrc ? (
          <Image
            src={member.photoSrc}
            alt={`${member.name[locale]} — ${member.role[locale]}`}
            width={72}
            height={72}
            className="content-photo h-[72px] w-[72px] shrink-0 rounded-xl object-cover"
          />
        ) : (
          <div
            aria-hidden="true"
            className="flex h-[72px] w-[72px] shrink-0 items-center justify-center rounded-xl border border-[#d6d2c8] bg-[#11161d] text-lg font-semibold tracking-wide text-[#f8f7f4]"
          >
            {member.initials}
          </div>
        )}

        <div className="min-w-0">
          <h3 className="text-lg font-semibold leading-snug text-[#141920]">
            {member.name[locale]}
          </h3>
          <p className="mt-0.5 text-sm font-semibold text-[#c2410c]">
            {member.role[locale]}
          </p>
          <p className="mt-0.5 text-xs text-[#5d6878]">{member.city[locale]}</p>
        </div>
      </div>

      {!compact && (
        <>
          <p className="mt-4 flex-1 text-[15px] leading-relaxed text-[#475261]">
            {member.experience[locale]}
          </p>

          <div className="mt-4 flex flex-wrap items-center gap-4 border-t border-[#ece9e1] pt-3.5 text-sm">
            <a
              href={`mailto:${member.email}`}
              className="font-semibold text-[#1e3a5f] underline decoration-[#cbd5e1] underline-offset-4 hover:text-[#c2410c]"
            >
              {member.email}
            </a>
            {member.linkedinUrl && (
              <a
                href={member.linkedinUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="font-semibold text-[#1e3a5f] underline decoration-[#cbd5e1] underline-offset-4 hover:text-[#c2410c]"
              >
                LinkedIn
              </a>
            )}
          </div>
        </>
      )}
    </article>
  );
}
