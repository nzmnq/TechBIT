import Link from 'next/link';
import { BRAND, CONTACTS, NAV_EN, NAV_UK, type Locale } from '@/lib/site-config';
import { PhoneIcon } from './Icons';
import { Wordmark } from './Wordmark';
import { MobileNav } from './MobileNav';
import { LocaleSwitch } from './LocaleSwitch';
import { DocTabs } from './DocTabs';

interface SiteHeaderProps {
  locale: Locale;
}

/* The datasheet masthead: one heat-orange band, then the section tab bar. */
export function SiteHeader({ locale }: SiteHeaderProps) {
  const navItems = locale === 'uk' ? NAV_UK : NAV_EN;
  const homeHref = locale === 'uk' ? '/' : '/en/';

  return (
    <>
      <header className="sticky top-0 z-40 border-b-2 border-hair bg-accent text-white">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <Link
            href={homeHref}
            aria-label={locale === 'uk' ? 'WheelGuard by TechBIT — на головну' : 'WheelGuard by TechBIT — Home'}
            className="inline-flex items-center py-1 text-white"
          >
            <span className="flex flex-col leading-none">
              <Wordmark className="text-[27px]" hotClassName="text-ink" />
              <span className="mt-1 text-[11px] font-medium tracking-wide text-white">
                by {BRAND.companyName}
              </span>
            </span>
          </Link>

          <div className="hidden items-center gap-3 lg:flex">
            <LocaleSwitch locale={locale} />
            <a
              href={CONTACTS.phoneHref}
              className="pressable inline-flex h-11 items-center gap-2 bg-white ps-3.5 pe-4 text-sm font-bold text-accent-text hover:bg-accent-tint"
            >
              <PhoneIcon size={15} />
              <span className="font-mono tabular-nums">{CONTACTS.phoneDisplay}</span>
            </a>
          </div>

          <div className="flex items-center gap-2 lg:hidden">
            <a
              href={CONTACTS.phoneHref}
              aria-label={locale === 'uk' ? `Подзвонити: ${CONTACTS.phoneDisplay}` : `Call ${CONTACTS.phoneDisplay}`}
              className="pressable inline-flex h-11 w-11 items-center justify-center bg-white text-accent-text hover:bg-accent-tint"
            >
              <PhoneIcon size={18} />
            </a>
            <MobileNav locale={locale} items={navItems} />
          </div>
        </div>
      </header>

      <DocTabs locale={locale} items={navItems} />
    </>
  );
}
