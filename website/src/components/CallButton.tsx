'use client';

import { useEffect, useRef, useState } from 'react';
import { CONTACTS, type Locale } from '@/lib/site-config';
import { PhoneIcon } from './Icons';

interface CallButtonProps {
  locale: Locale;
  label: string;
  sublabel?: string;
  className?: string;
  iconSize?: number;
  toastAlign?: 'left' | 'center' | 'right';
}

/**
 * tel: link showing who will answer. On desktops, where tel: often does nothing,
 * the click also copies the number and shows a confirmation with the contact name.
 */
export function CallButton({
  locale,
  label,
  sublabel,
  className = '',
  iconSize = 16,
  toastAlign = 'left',
}: CallButtonProps) {
  const [copied, setCopied] = useState(false);
  const timer = useRef(0);
  const person = locale === 'uk' ? CONTACTS.contactPersonUk : CONTACTS.contactPersonEn;

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const onClick = () => {
    if (!window.matchMedia('(pointer: fine)').matches || !navigator.clipboard) return;
    navigator.clipboard
      .writeText(CONTACTS.phoneDisplay)
      .then(() => {
        setCopied(true);
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => setCopied(false), 2600);
      })
      .catch(() => undefined);
  };

  const title =
    locale === 'uk'
      ? `Подзвонити: ${person} (${CONTACTS.phoneDisplay})`
      : `Call ${person} (${CONTACTS.phoneDisplay})`;

  const toastPosition =
    toastAlign === 'right'
      ? 'right-0'
      : toastAlign === 'center'
        ? 'left-1/2 -translate-x-1/2'
        : 'left-0';

  return (
    <span className="relative inline-flex w-full sm:w-auto">
      <a href={CONTACTS.phoneHref} onClick={onClick} title={title} aria-label={title} className={className}>
        <PhoneIcon size={iconSize} className="shrink-0" />
        {sublabel ? (
          <span className="flex flex-col text-left leading-tight">
            <span className="text-[10px] font-semibold opacity-85">{sublabel}</span>
            <span className="font-mono text-xs font-bold tabular-nums sm:text-[13px]">{label}</span>
          </span>
        ) : (
          <span className="tabular-nums">{label}</span>
        )}
      </a>
      <span
        role="status"
        className={`pointer-events-none absolute top-full z-50 mt-2 whitespace-nowrap bg-ink px-2.5 py-1 text-xs font-semibold text-white transition-opacity duration-200 ${toastPosition} ${
          copied ? 'opacity-100' : 'opacity-0'
        }`}
      >
        {copied
          ? locale === 'uk'
            ? `${person} · ${CONTACTS.phoneDisplay} (скопійовано)`
            : `${person} · ${CONTACTS.phoneDisplay} (copied)`
          : ''}
      </span>
    </span>
  );
}
