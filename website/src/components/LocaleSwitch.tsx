'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { getLocaleSwitchHref, type Locale } from '@/lib/site-config';

/** Links to the counterpart page when one exists, otherwise to the other home. */
export function LocaleSwitch({ locale }: { locale: Locale }) {
  const pathname = usePathname() || (locale === 'uk' ? '/' : '/en/');
  const href = getLocaleSwitchHref(pathname, locale);

  return (
    <Link
      href={href}
      hrefLang={locale === 'uk' ? 'en' : 'uk'}
      aria-label={locale === 'uk' ? 'Перемкнути на англійську версію' : 'Switch to Ukrainian version'}
      className="pressable inline-flex h-11 items-center justify-center px-3 text-xs font-bold uppercase tracking-[0.12em] text-white ring-1 ring-inset ring-white/60 hover:bg-white/10"
    >
      {locale === 'uk' ? 'EN' : 'UA'}
    </Link>
  );
}
