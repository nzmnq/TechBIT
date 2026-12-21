import { CONTACTS, type Locale } from '@/lib/site-config';
import { CallButton } from './CallButton';
import { MailIcon, TelegramIcon, ViberIcon } from './Icons';

interface ContactActionsProps {
  locale: Locale;
  compact?: boolean;
  dark?: boolean;
}

/* One primary action (call), the other channels as quiet outline buttons.
   Phones get a full-width stack instead of a ragged wrap. */
export function ContactActions({ locale, compact = false, dark = false }: ContactActionsProps) {
  const isUk = locale === 'uk';
  const person = isUk ? CONTACTS.contactPersonUk : CONTACTS.contactPersonEn;

  const base =
    'pressable inline-flex min-h-12 w-full items-center justify-center gap-2 border-[1.5px] ps-3.5 pe-4 text-[15px] font-bold sm:w-auto';
  const primaryStyle = dark
    ? 'border-white bg-white text-ink hover:bg-accent-tint'
    : 'border-ink bg-ink text-white hover:bg-ink-hover';
  const secondaryStyle = dark
    ? 'border-white/55 bg-transparent text-white hover:border-white hover:bg-white/8'
    : 'border-ink bg-white text-ink hover:bg-surface-subtle';

  return (
    <div className="grid gap-2.5 sm:flex sm:flex-wrap sm:items-center">
      <CallButton
        locale={locale}
        label={
          compact
            ? `${person} · ${CONTACTS.phoneDisplay}`
            : isUk
              ? `${person}: ${CONTACTS.phoneDisplay}`
              : `Call ${person}: ${CONTACTS.phoneDisplay}`
        }
        className={`${base} ${primaryStyle}`}
      />

      <a
        href={CONTACTS.telegramHref}
        target="_blank"
        rel="noopener noreferrer"
        className={`${base} ${secondaryStyle}`}
      >
        <TelegramIcon size={16} />
        <span>Telegram ({CONTACTS.telegramHandle})</span>
      </a>

      <a
        href={CONTACTS.viberHref}
        title={
          isUk
            ? `Відкриє Viber (${person}: ${CONTACTS.phoneDisplay})`
            : `Opens Viber (${person}: ${CONTACTS.phoneDisplay})`
        }
        className={`${base} ${secondaryStyle}`}
      >
        <ViberIcon size={16} />
        <span>{isUk ? 'Viber, той самий номер' : 'Viber, same number'}</span>
      </a>

      {!compact && (
        <a href={CONTACTS.emailHref} className={`${base} ${secondaryStyle}`}>
          <MailIcon size={16} />
          <span>{CONTACTS.email}</span>
        </a>
      )}
    </div>
  );
}
