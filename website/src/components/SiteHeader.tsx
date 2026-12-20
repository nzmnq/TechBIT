import Link from 'next/link';
import {
  BRAND,
  CONTACTS,
  NAV_EN,
  NAV_UK,
  type Locale,
} from '@/lib/site-config';
import { BrandMark, PhoneIcon } from './Icons';
import { MobileNav } from './MobileNav';

interface SiteHeaderProps {
  locale: Locale;
  currentPath?: string;
}

export function SiteHeader({ locale, currentPath }: SiteHeaderProps) {
  const navItems = locale === 'uk' ? NAV_UK : NAV_EN;
  const homeHref = locale === 'uk' ? '/' : '/en/';
  const switchHref = locale === 'uk' ? '/en/' : '/';

  return (
    <header className="sticky top-0 z-40 border-b border-[#11161C]/10 bg-white/92 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        {/* Brand */}
        <Link
          href={homeHref}
          className="inline-flex items-center gap-2.5 rounded-lg py-1 text-[#11161C]"
        >
          <BrandMark className="h-8 w-8 shrink-0" />
          <span className="flex flex-col leading-none">
            <span className="text-[15px] font-semibold tracking-tight text-[#11161C]">
              {BRAND.productName}
            </span>
            <span className="mt-0.5 text-[11px] font-normal tracking-wide text-[#5A6779]">
              by {BRAND.companyName}
            </span>
          </span>
        </Link>

        {/* Desktop navigation */}
        <nav
          aria-label={locale === 'uk' ? 'Основна навігація' : 'Primary navigation'}
          className="hidden items-center gap-1 lg:flex"
        >
          {navItems.map((item) => {
            const isActive = currentPath === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`rounded-lg px-3 py-2 text-sm font-semibold transition-colors duration-150 ${
                  isActive
                    ? 'bg-[#11161C]/8 text-[#11161C]'
                    : 'text-[#3F4B5B] hover:bg-[#11161C]/5 hover:text-[#11161C]'
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        {/* Desktop actions */}
        <div className="hidden items-center gap-2.5 lg:flex">
          <Link
            href={switchHref}
            hrefLang={locale === 'uk' ? 'en' : 'uk'}
            aria-label={locale === 'uk' ? 'Перемкнути на англійську версію' : 'Switch to Ukrainian version'}
            className="pressable inline-flex h-10 items-center justify-center rounded-xl px-3 text-xs font-semibold uppercase tracking-wide text-[#3F4B5B] ring-1 ring-[#11161C]/12 hover:bg-[#11161C]/5 hover:text-[#11161C]"
          >
            {locale === 'uk' ? 'EN' : 'UA'}
          </Link>
          <a
            href={CONTACTS.phoneHref}
            className="pressable inline-flex h-10 items-center gap-2 rounded-xl bg-[#EA580C] ps-3.5 pe-4 text-sm font-semibold text-white hover:bg-[#C2410C]"
          >
            <PhoneIcon size={15} />
            <span className="tabular-nums">{CONTACTS.phoneDisplay}</span>
          </a>
        </div>

        {/* Mobile menu button + drawer */}
        <MobileNav locale={locale} items={navItems} />
      </div>
    </header>
  );
}
