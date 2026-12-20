'use client';

import { useEffect, useRef, useState } from 'react';
import { CONTACTS, type Locale } from '@/lib/site-config';
import { PhoneIcon } from './Icons';

interface CallButtonProps {
  locale: Locale;
  label: string;
  className?: string;
  iconSize?: number;
}

/**
 * tel: link. On desktops, where tel: often does nothing, the click also copies the
 * number and says so, so the visitor is never left with a dead click.
 */
export function CallButton({ locale, label, className = '', iconSize = 16 }: CallButtonProps) {
  const [copied, setCopied] = useState(false);
  const timer = useRef(0);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const onClick = () => {
    if (!window.matchMedia('(pointer: fine)').matches || !navigator.clipboard) return;
    navigator.clipboard
      .writeText(CONTACTS.phoneDisplay)
      .then(() => {
        setCopied(true);
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => setCopied(false), 2400);
      })
      .catch(() => undefined);
  };

  return (
    <span className="relative inline-flex">
      <a href={CONTACTS.phoneHref} onClick={onClick} className={className}>
        <PhoneIcon size={iconSize} />
        <span className="tabular-nums">{label}</span>
      </a>
      <span
        role="status"
        className={`pointer-events-none absolute left-1/2 top-full mt-2 -translate-x-1/2 whitespace-nowrap rounded-md bg-ink px-2.5 py-1 text-xs font-semibold text-white transition-opacity duration-200 ${
          copied ? 'opacity-100' : 'opacity-0'
        }`}
      >
        {copied ? (locale === 'uk' ? `Номер ${CONTACTS.phoneDisplay} скопійовано` : `Copied ${CONTACTS.phoneDisplay}`) : ''}
      </span>
    </span>
  );
}
