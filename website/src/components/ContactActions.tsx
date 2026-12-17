'use client';

import { SITE_CONFIG, type Locale } from '@/lib/site-config';
import { PhoneIcon, TelegramIcon, ViberIcon } from './Icons';

interface ContactActionsProps {
  locale: Locale;
  placement: string;
  tone?: 'light' | 'dark';
  showPhoneNumber?: boolean;
}

declare global {
  interface Window {
    plausible?: (eventName: string, options?: { props?: Record<string, string> }) => void;
    va?: (event: string, payload?: Record<string, string>) => void;
  }
}

function trackContactClick(channel: 'phone' | 'viber' | 'telegram', placement: string, locale: Locale) {
  if (typeof window === 'undefined') return;
  const detail = { channel, placement, locale };
  window.dispatchEvent(new CustomEvent('techbit:contact_click', { detail }));
  if (typeof window.plausible === 'function') {
    window.plausible('ContactClick', { props: detail });
  }
  if (typeof window.va === 'function') {
    window.va('event', { name: `contact_${channel}`, placement, locale });
  }
}

export function ContactActions({
  locale,
  placement,
  tone = 'light',
  showPhoneNumber = false,
}: ContactActionsProps) {
  const callLabel = locale === 'uk' ? 'Подзвонити' : 'Call';
  const secondaryClass =
    tone === 'dark'
      ? 'bg-[#1b232e] text-[#f8f7f4] border border-[#334155] hover:bg-[#243040] hover:border-[#475569]'
      : 'bg-white text-[#141920] border border-[#c8c3b8] hover:bg-[#f0eee8] hover:border-[#9e988c]';

  return (
    <div className="flex flex-wrap items-center gap-3">
      <a
        href={SITE_CONFIG.contact.phoneHref}
        onClick={() => trackContactClick('phone', placement, locale)}
        data-analytics-event="contact_phone"
        data-analytics-placement={placement}
        className="btn-press inline-flex min-h-[46px] items-center justify-center gap-2 rounded-lg bg-[#c2410c] pl-4 pr-5 py-2.5 text-[15px] font-semibold text-white hover:bg-[#9a3412]"
      >
        <PhoneIcon className="h-[18px] w-[18px] shrink-0" />
        <span>
          {callLabel}
          {showPhoneNumber ? `: ${SITE_CONFIG.contact.phoneDisplay}` : ''}
        </span>
      </a>

      <a
        href={SITE_CONFIG.contact.viberHref}
        onClick={() => trackContactClick('viber', placement, locale)}
        data-analytics-event="contact_viber"
        data-analytics-placement={placement}
        className={`btn-press inline-flex min-h-[46px] items-center justify-center gap-2 rounded-lg pl-4 pr-5 py-2.5 text-[15px] font-semibold ${secondaryClass}`}
      >
        <ViberIcon className="h-[18px] w-[18px] shrink-0 text-[#6d4aff]" />
        <span>Viber</span>
      </a>

      <a
        href={SITE_CONFIG.contact.telegramHref}
        target="_blank"
        rel="noopener noreferrer"
        onClick={() => trackContactClick('telegram', placement, locale)}
        data-analytics-event="contact_telegram"
        data-analytics-placement={placement}
        className={`btn-press inline-flex min-h-[46px] items-center justify-center gap-2 rounded-lg pl-4 pr-5 py-2.5 text-[15px] font-semibold ${secondaryClass}`}
      >
        <TelegramIcon className="h-[18px] w-[18px] shrink-0 text-[#0284c7]" />
        <span>Telegram</span>
      </a>
    </div>
  );
}
