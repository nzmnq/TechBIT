'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { CloseIcon, MenuIcon, PhoneIcon } from './Icons';
import { SITE_CONFIG, type Locale } from '@/lib/site-config';

export interface NavItem {
  label: string;
  href: string;
}

interface MobileNavProps {
  locale: Locale;
  items: NavItem[];
  switchLocaleHref: string;
  switchLocaleLabel: string;
}

export function MobileNav({
  locale,
  items,
  switchLocaleHref,
  switchLocaleLabel,
}: MobileNavProps) {
  const [isOpen, setIsOpen] = useState(false);
  const pathname = usePathname();

  // Закриваємо меню після фактичної зміни маршруту, щоб не розмонтувати <Link> під час кліку.
  useEffect(() => {
    setIsOpen(false);
  }, [pathname]);

  const homeItem: NavItem = {
    label: locale === 'uk' ? 'Головна' : 'Home',
    href: locale === 'uk' ? '/' : '/en/',
  };

  const allItems = [homeItem, ...items];

  function isCurrent(href: string) {
    if (!pathname) return false;
    const normalizedPath = pathname.endsWith('/') ? pathname : `${pathname}/`;
    const normalizedHref = href.endsWith('/') ? href : `${href}/`;
    return normalizedPath === normalizedHref;
  }

  return (
    <div className="lg:hidden">
      <button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        aria-expanded={isOpen}
        aria-controls="mobile-site-nav"
        aria-label={
          isOpen
            ? locale === 'uk'
              ? 'Закрити меню'
              : 'Close menu'
            : locale === 'uk'
              ? 'Відкрити меню'
              : 'Open menu'
        }
        className="btn-press inline-flex h-11 w-11 items-center justify-center rounded-lg border border-[#d6d2c8] bg-white text-[#141920] hover:bg-[#f0eee8]"
      >
        {isOpen ? <CloseIcon className="h-5 w-5" /> : <MenuIcon className="h-5 w-5" />}
      </button>

      {isOpen && (
        <div
          id="mobile-site-nav"
          className="drawer-scroll absolute inset-x-0 top-full z-50 max-h-[calc(100vh-4.5rem)] overflow-y-auto border-b border-[#e2dfd7] bg-[#f8f7f4] px-4 pb-6 pt-4 shadow-lg"
        >
          <ul className="flex flex-col gap-1">
            {allItems.map((item) => {
              const active = isCurrent(item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={active ? 'page' : undefined}
                    onClick={() => {
                      if (active) setIsOpen(false);
                    }}
                    className={`flex min-h-[44px] items-center rounded-lg px-3 py-2 text-base font-semibold transition-colors duration-150 ${
                      active
                        ? 'bg-[#fff2eb] text-[#9a3412]'
                        : 'text-[#141920] hover:bg-[#ece9e1]'
                    }`}
                  >
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ul>

          <div className="mt-4 flex flex-col gap-3 border-t border-[#e2dfd7] pt-4">
            <a
              href={SITE_CONFIG.contact.phoneHref}
              className="btn-press inline-flex min-h-[46px] items-center justify-center gap-2 rounded-lg bg-[#c2410c] px-4 py-2.5 text-[15px] font-semibold text-white hover:bg-[#9a3412]"
            >
              <PhoneIcon className="h-[18px] w-[18px]" />
              <span>
                {locale === 'uk' ? 'Подзвонити' : 'Call'}: {SITE_CONFIG.contact.phoneDisplay}
              </span>
            </a>

            <Link
              href={switchLocaleHref}
              hrefLang={locale === 'uk' ? 'en' : 'uk'}
              className="inline-flex min-h-[44px] items-center justify-center rounded-lg border border-[#c8c3b8] bg-white px-4 py-2 text-sm font-semibold text-[#141920] hover:bg-[#f0eee8]"
            >
              {switchLocaleLabel}
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
