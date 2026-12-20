import { CONTACTS, type Locale } from '@/lib/site-config';
import { MailIcon, PhoneIcon, TelegramIcon, ViberIcon } from './Icons';

interface ContactActionsProps {
  locale: Locale;
  compact?: boolean;
  dark?: boolean;
}

export function ContactActions({ locale, compact = false, dark = false }: ContactActionsProps) {
  const isUk = locale === 'uk';

  const secondaryStyle = dark
    ? 'bg-white/10 text-white ring-1 ring-white/18 hover:bg-white/16'
    : 'bg-white text-[#11161C] ring-1 ring-[#11161C]/12 hover:bg-[#F1F4F8]';

  return (
    <div className="flex flex-wrap items-center gap-2.5">
      <a
        href={CONTACTS.phoneHref}
        className="pressable inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-[#EA580C] ps-3.5 pe-4 text-sm font-semibold text-white hover:bg-[#C2410C]"
      >
        <PhoneIcon size={16} />
        <span className="tabular-nums">
          {compact ? CONTACTS.phoneDisplay : isUk ? `Подзвонити: ${CONTACTS.phoneDisplay}` : `Call: ${CONTACTS.phoneDisplay}`}
        </span>
      </a>

      <a
        href={CONTACTS.telegramHref}
        target="_blank"
        rel="noopener noreferrer"
        className={`pressable inline-flex min-h-12 items-center justify-center gap-2 rounded-xl ps-3.5 pe-4 text-sm font-semibold ${secondaryStyle}`}
      >
        <TelegramIcon size={16} />
        <span>Telegram ({CONTACTS.telegramHandle})</span>
      </a>

      <a
        href={CONTACTS.viberHref}
        className={`pressable inline-flex min-h-12 items-center justify-center gap-2 rounded-xl ps-3.5 pe-4 text-sm font-semibold ${secondaryStyle}`}
      >
        <ViberIcon size={16} />
        <span>Viber</span>
      </a>

      {!compact && (
        <a
          href={CONTACTS.emailHref}
          className={`pressable inline-flex min-h-12 items-center justify-center gap-2 rounded-xl ps-3.5 pe-4 text-sm font-semibold ${secondaryStyle}`}
        >
          <MailIcon size={16} />
          <span>{CONTACTS.email}</span>
        </a>
      )}
    </div>
  );
}
